from threading import Event
from pathlib import Path

from ..config import Config, read_config
from ..io import FileCache
from ..logging import logger

from .sync import run_sync
from .main import main
from ..errors.user import UserError

import watchfiles


log = logger()


def watch_filter(change: watchfiles.Change, path: str) -> bool:
    if Path(path).is_relative_to(Path.cwd() / ".entangled"):
        return False
    return True


def watch_dirs() -> list[Path]:
    """The working directory, plus the tangle root if it lies outside of it."""
    cwd = Path.cwd()
    tangle_root = (Config() | read_config(FileCache())).tangle_root
    if tangle_root.is_relative_to(cwd):
        return [cwd]
    tangle_root.mkdir(parents=True, exist_ok=True)
    return [cwd, tangle_root]


def _watch(_stop_event: Event | None = None, _start_event: Event | None = None):
    """Keep a loop running, watching for changes. This interface is separated
    from the CLI one, so that it can be tested using threading instead of
    subprocess."""

    def stop() -> bool:
        return _stop_event is not None and _stop_event.is_set()

    log.debug("Running daemon")
    run_sync()

    if _start_event is not None:
        log.debug("Setting start event")
        _start_event.set()

    dirs = watch_dirs()

    for changes in watchfiles.watch(*dirs, stop_event=_stop_event, watch_filter=watch_filter):
        log.debug(changes)
        try:
            run_sync()
        except UserError as e:
            logger().error(e, exc_info=False)


@main.command()
def watch():
    """Keep a loop running, watching for changes."""
    _watch()
