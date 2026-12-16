from dataclasses import dataclass
from threading import Event
from pathlib import Path

from ..io import filedb
from ..logging import logger

from .sync import run_sync
from .main import main
from ..errors.user import UserError

import rich_click as click
import watchfiles


log = logger()


@dataclass(frozen=True)
class WatchSet:
    """What to watch: the working directory, plus the directories of managed
    files that lie outside of it, as recorded in the file DB."""
    dirs: tuple[Path, ...]
    outside: frozenset[Path]

    def filter(self, change: watchfiles.Change, path: str) -> bool:  # pyright: ignore[reportUnusedParameter]
        p = Path(path)
        cwd = self.dirs[0]
        if p.is_relative_to(cwd):
            return not p.is_relative_to(cwd / ".entangled")
        # Outside the working directory, only managed files are of interest.
        return p in self.outside


def watch_set() -> WatchSet:
    cwd = Path.cwd()
    with filedb(readonly=True) as db:
        # Managed paths inside the working directory are stored relative.
        outside = frozenset(p for p in db.managed_files if p.is_absolute())
    parents = {p.parent for p in outside if p.parent.is_dir()}
    # Watching is recursive, so nested directories are covered by their parent.
    dirs = sorted(d for d in parents
                  if not any(d != o and d.is_relative_to(o) for o in parents))
    return WatchSet((cwd, *dirs), outside)


def _watch(_stop_event: Event | None = None, _start_event: Event | None = None,
           unsafe: bool = False):
    """Keep a loop running, watching for changes. This interface is separated
    from the CLI one, so that it can be tested using threading instead of
    subprocess."""
    log.debug("Running daemon")
    run_sync(unsafe)
    ws = watch_set()

    if _start_event is not None:
        log.debug("Setting start event")
        _start_event.set()

    # Syncing may add or remove targets outside the working directory; when it
    # does, restart watching with the updated set of directories.
    while True:
        log.debug("Watching %s", ", ".join(map(str, ws.dirs)))
        for changes in watchfiles.watch(*ws.dirs, stop_event=_stop_event, watch_filter=ws.filter):
            log.debug(changes)
            try:
                run_sync(unsafe)
            except UserError as e:
                logger().error(e, exc_info=False)
            if (new_ws := watch_set()) != ws:
                ws = new_ws
                break
        else:
            return


@main.command()
@click.option("--unsafe", is_flag=True,
              help="allow writing outside the project directory for this run")
def watch(*, unsafe: bool = False):
    """Keep a loop running, watching for changes."""
    _watch(unsafe=unsafe)
