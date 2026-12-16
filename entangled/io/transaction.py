from abc import ABCMeta, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from contextlib import contextmanager
from enum import Enum

import logging
from typing import override

from ..utility import cat_maybes
from ..errors.internal import InternalError
from ..errors.user import OutsideProjectError
from ..text_location import TextLocation

from .guard import PathGuard, resolve_target

from .stat import Stat, hexdigest
from .virtual import AbstractFileCache, FileCache, VirtualFS
from .filedb import FileDB, filedb


@dataclass(frozen=True)
class Conflict:
    target: Path
    description: str

    @override
    def __str__(self):
        return f"`{self.target}` {self.description}"


@dataclass(frozen=True)
class Action(metaclass=ABCMeta):
    target: Path

    @abstractmethod
    def conflict(self, fs: AbstractFileCache, db: FileDB) -> Conflict | None:
        """Indicate wether the action might have conflicts. This could be
        inconsistency in the modification times of files, or overwriting
        a file that is not managed by Entangled."""
        ...

    @abstractmethod
    def add_to_db(self, fs: AbstractFileCache, db: FileDB):
        """Only perform the corresponding database action."""
        ...

    @abstractmethod
    def run(self, fs: AbstractFileCache):
        """Run the action, if `interact` is `True` then confirmation is
        asked in case of a conflict."""
        ...

    def target_stat(self, fs: AbstractFileCache) -> Stat | None:
        if self.target not in fs:
            return None
        return fs[self.target].stat


@dataclass(frozen=True)
class WriterBase(Action, metaclass=ABCMeta):
    content: str
    mode: int | None
    sources: list[Path]

    @cached_property
    def content_digest(self) -> str:
        return hexdigest(self.content)

    @override
    def run(self, fs: AbstractFileCache):
        fs.write(self.target, self.content, self.mode)


class Create(WriterBase):
    @override
    def conflict(self, fs: AbstractFileCache, db: FileDB) -> Conflict | None:
        if self.target in fs:
            if (self.content_digest == fs[self.target].stat.hexdigest):
                return None
            return Conflict(self.target, "not managed by Entangled")
        return None

    @override
    def add_to_db(self, fs: AbstractFileCache, db: FileDB):
        return db.create_target(fs, self.target)

    @override
    def __str__(self):
        return f"create `{self.target}`"


class Write(WriterBase):
    @override
    def conflict(self, fs: AbstractFileCache, db: FileDB) -> Conflict | None:
        if self.target not in fs:
            return None
        # If the file on disk matches the filedb record, it is exactly what
        # Entangled wrote last time and was not edited outside of Entangled, so
        # it is safe to overwrite. Comparing against the filedb is more reliable
        # than comparing modification times against the current set of sources:
        # the latter gives false positives when the dependency graph changes,
        # e.g. when a target no longer depends on one of its former sources
        # (see issue #96).
        if fs[self.target].stat != db[self.target]:
            return Conflict(self.target, "changed outside the control of Entangled")
        return None

    @override
    def add_to_db(self, fs: AbstractFileCache, db: FileDB):
        db.update(fs, self.target)

    @override
    def __str__(self):
        return f"write `{self.target}`"


class Delete(Action):
    @override
    def conflict(self, fs: AbstractFileCache, db: FileDB) -> Conflict | None:
        if fs[self.target].stat != db[self.target]:
            return Conflict(self.target, "changed outside the control of Entangled")
        return None

    @override
    def add_to_db(self, fs: AbstractFileCache, db: FileDB):
        del db[self.target]

    @override
    def run(self, fs: AbstractFileCache):
        del fs[self.target]

    @override
    def __str__(self):
        return f"delete `{self.target}`"


class Forget(Action):
    """Stop managing a file without deleting it. Used for orphans outside the
    project directory: those are never deleted automatically."""
    @override
    def conflict(self, fs: AbstractFileCache, db: FileDB) -> Conflict | None:
        return None

    @override
    def add_to_db(self, fs: AbstractFileCache, db: FileDB):
        del db[self.target]

    @override
    def run(self, fs: AbstractFileCache):
        pass

    @override
    def __str__(self):
        return f"forget `{self.target}` (outside the project, not deleted)"


@dataclass(frozen=True)
class Violation:
    """A write to a path outside the allowed roots."""
    target: Path
    origin: TextLocation | None
    sources: list[Path]

    @override
    def __str__(self):
        resolved = resolve_target(self.target)
        if self.origin is not None:
            source = f" (from `{self.origin}`)"
        elif self.sources:
            source = f" (from {', '.join(f'`{s}`' for s in self.sources)})"
        else:
            source = ""
        return f"refusing to write `{resolved}`{source}: outside the project directory"


@dataclass
class Transaction:
    """
    Collects a set of file mutations, checking for consistency. All file IO outside of
    the `entangled.io` module should pass through this class, used with the context
    manager function `transaction`.
    """
    db: FileDB
    fs: AbstractFileCache = field(default_factory=FileCache)
    guard: PathGuard = field(default_factory=PathGuard)
    updates: list[Path] = field(default_factory=list)
    actions: list[Action] = field(default_factory=list)
    passed: set[Path] = field(default_factory=set)
    violations: list[Violation] = field(default_factory=list)

    def update(self, path: Path):
        self.updates.append(path)

    def write(self, path: Path, content: str, sources: Iterable[Path], mode: int | None = None,
              origin: TextLocation | None = None):
        """Plan writing `content` to `path`. A path outside the allowed roots
        is recorded as a violation, which makes the transaction fail."""
        if path in self.passed:
            raise InternalError("Path is being written to twice", [path])
        self.passed.add(path)
        if not self.guard.allows(path):
            self.violations.append(Violation(path, origin, list(sources)))
            return
        if path not in self.db:
            logging.debug("creating target `%s`", path)
            self.actions.append(Create(path, content, mode, list(sources)))
        elif not self.db.check(path, content):
            logging.debug("target `%s` changed", path)
            self.actions.append(Write(path, content, mode, list(sources)))
        else:
            logging.debug("target `%s` unchanged", path)

    def read(self, path: Path) -> str:
        return self.fs[path].content

    def clear_orphans(self):
        orphans = self.db.managed_files - self.passed
        if not orphans:
            return

        logging.info("orphans found: `%s`", ", ".join(map(str, orphans)))
        for p in sorted(orphans):
            if self.guard.inside_project(p):
                self.actions.append(Delete(p))
            else:
                logging.warning(
                    "orphan `%s` lies outside the project; it is no longer managed "
                    "by Entangled, but not deleted: remove it by hand if unwanted",
                    resolve_target(p))
                self.actions.append(Forget(p))

    def check_conflicts(self) -> list[Conflict]:
        return list(cat_maybes(a.conflict(self.fs, self.db) for a in self.actions))

    def all_ok(self) -> bool:
        return all(a.conflict(self.fs, self.db) is None for a in self.actions)

    def print_plan(self):
        if not self.actions:
            logging.info("Nothing to be done.")
        for a in self.actions:
            logging.info(str(a))
        for c in self.check_conflicts():
            logging.warning(str(c))
        for v in self.violations:
            logging.error(str(v))

    def run(self):
        for a in self.actions:
            a.run(self.fs)
            a.add_to_db(self.fs, self.db)
        for f in self.updates:
            self.db.update(self.fs, f)

    def updatedb(self):
        for a in self.actions:
            a.add_to_db(self.fs, self.db)
        for f in self.updates:
            self.db.update(self.fs, f)


class TransactionMode(Enum):
    """
    Selects the mode of transaction:

    - `SHOW` only show what would be done
    - `FAIL` fail with an error message if any conflicts are found
    - `CONFIRM` in the evennt of conflicts, ask the user for confirmation
    - `FORCE` print a warning on conflicts but execute anyway
    - `RESETDB` recreate the filedb in case it got corrupted
    """
    SHOW = 1
    FAIL = 2
    CONFIRM = 3
    FORCE = 4
    RESETDB = 5


@contextmanager
def transaction(mode: TransactionMode = TransactionMode.FAIL, fs: AbstractFileCache | None = None,
                guard: PathGuard | None = None):
    """Open a transaction. Writes outside the roots allowed by `guard` (by
    default only the project directory) make the transaction fail, in any mode
    other than `SHOW` and `RESETDB`, which do not write files."""
    if fs is None:
        fs = FileCache()
    if guard is None:
        guard = PathGuard()

    with filedb(
            writeonly = (mode == TransactionMode.RESETDB),
            fs = fs) as db:
        if mode == TransactionMode.RESETDB:
            db.clear()

        tr = Transaction(db, fs, guard)

        logging.debug("Open transaction")
        yield tr

        tr.print_plan()

        match mode:
            case TransactionMode.SHOW:
                logging.info("nothing is done")
                return

            case TransactionMode.RESETDB:
                logging.info("rebuilding database")
                tr.updatedb()
                return

            case _:
                pass

        if tr.violations:
            raise OutsideProjectError([v.target for v in tr.violations])

        match mode:
            case TransactionMode.FAIL:
                if not tr.all_ok():
                    logging.error(
                        "conflicts found, breaking off (use `--force` to run anyway)"
                    )
                    return

            case TransactionMode.CONFIRM:
                if not tr.all_ok():
                    reply = input("Ok to continue? (y/n) ")
                    if not (reply == "y" or reply == "yes"):
                        return

            case TransactionMode.FORCE:
                logging.warning("conflicts found, but continuing anyway")

        logging.debug("Executing transaction")
        tr.run()
