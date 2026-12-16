from dataclasses import dataclass
from typing import Any, override, Callable
from pathlib import Path

import logging
import sys

from ..text_location import TextLocation


class UserError(Exception):
    def __str__(self) -> str:
        return "Unknown user error."

    def handle(self):
        pass

@dataclass
class ConfigError(UserError):
    expected: str
    got: Any

    def __str__(self):
        return f"Expected {self.expected}, got: {self.got}"


@dataclass
class HelpfulUserError(UserError):
    """Raise a user error with a message."""
    msg: str
    action: Callable[[], None] = lambda: None

    def __str__(self):
        return f"error: {self.msg}"

    @override
    def handle(self):
        self.action()
        logging.error(str(self))
        sys.exit(-1)
        

@dataclass
class FileError(UserError):
    filename: Path

    def __str__(self):
        return f"file not found `{self.filename}`"


@dataclass
class IndentationError(UserError):
    location: TextLocation

    def __str__(self):
        return f"indentation error at `{self.location}`"


@dataclass
class ParseError(UserError):
    location: TextLocation
    msg: str

    def __str__(self):
        return f"parse error at {self.location}: {self.msg}"


@dataclass
class CodeAttributeError(UserError):
    origin: TextLocation
    msg: str

    @override
    def __str__(self) -> str:
        return f"{self.origin}: Attribute error: {self.msg}"


@dataclass
class StitchConflict(UserError):
    reference: str
    files: tuple[Path, Path]

    @override
    def __str__(self) -> str:
        a, b = self.files
        return (f"code block `{self.reference}` was changed differently in "
                f"`{a}` and `{b}`; resolve this by hand")


class OutsideProjectError(HelpfulUserError):
    """A transaction would write outside the project directory and the
    allowed roots. Exits with a non-zero status."""
    def __init__(self, targets: list[Path]):
        super().__init__(
            f"refusing to write {len(targets)} file(s) outside the project "
            "directory, nothing was done; use `--unsafe` to allow this once, or add "
            "the directories to `allowed_roots` in `entangled.toml`")
        self.targets: list[Path] = targets
