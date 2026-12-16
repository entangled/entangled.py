"""
Containment of file writes and deletes.

Entangled writes to whatever path a document names. To make tangling an
untrusted document safe, every write and delete is checked against a set of
allowed roots: by default only the project directory (the current working
directory). More roots can be allowed with `allowed_roots` in `entangled.toml`,
or the check can be disabled for a single run with `--unsafe`.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path


def resolve_target(path: Path) -> Path:
    """The canonical absolute path that a write to, or delete of, `path`
    acts on. Symlinked directories are followed. A symlink as the final
    component is not: writes replace the link and deletes unlink it, so they
    act on the link itself, not on what it points to."""
    path = Path.cwd() / path
    if path.name in ("", ".", ".."):
        return path.resolve()
    return path.parent.resolve() / path.name


def _project_root() -> Path:
    return Path.cwd().resolve()


@dataclass(frozen=True)
class PathGuard:
    """Decides which paths a transaction may write to or delete.

    Attributes:
        project: the canonical project directory.
        allowed_roots: additional canonical directories outside the project
            that may be written to.
        unsafe: if `True`, any path may be written to.
    """
    project: Path = field(default_factory=_project_root)
    allowed_roots: tuple[Path, ...] = ()
    unsafe: bool = False

    @staticmethod
    def create(allowed_roots: Iterable[Path] = (), unsafe: bool = False) -> PathGuard:
        return PathGuard(
            _project_root(),
            tuple(Path(r).expanduser().resolve() for r in allowed_roots),
            unsafe)

    def inside_project(self, path: Path) -> bool:
        """Whether `path` lies inside the project directory, after resolving
        symlinks."""
        return resolve_target(path).is_relative_to(self.project)

    def allows(self, path: Path) -> bool:
        """Whether `path` may be written to or deleted."""
        if self.unsafe:
            return True
        resolved = resolve_target(path)
        return any(resolved.is_relative_to(root)
                   for root in (self.project, *self.allowed_roots))
