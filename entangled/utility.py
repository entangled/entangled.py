from collections.abc import Iterable
from typing import TypeVar, TypeGuard
from pathlib import Path


T = TypeVar("T")


def first(it: Iterable[T]) -> T | None:
    try:
        return next(iter(it))
    except StopIteration:
        return None


def ensure_parent(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def localize_path(path: Path) -> Path:
    """Express an absolute `path` relative to the current working directory if
    it lies inside it. Paths outside the working directory stay absolute, and
    relative paths are returned unchanged."""
    if path.is_absolute() and path.is_relative_to(cwd := Path.cwd()):
        return path.relative_to(cwd)
    return path


def cat_maybes(it: Iterable[T | None]) -> Iterable[T]:
    def pred(x: T | None) -> TypeGuard[T]:
        return x is not None

    return filter(pred, it)
