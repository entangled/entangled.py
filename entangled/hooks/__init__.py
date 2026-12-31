import logging
from importlib.metadata import entry_points

from .base import HookBase, PrerequisitesFailed
from . import build, docs, task, quarto_attributes, shebang, spdx_license, repl, header
from ..config import Config
from typing import TypeVar
import msgspec

AbstractHook = TypeVar("AbstractHook", bound=HookBase)

discovered_hooks = entry_points(group="entangled.hooks")

external_hooks = {
    name: discovered_hooks[name].load().Hook for name in discovered_hooks.names  # pyright: ignore[reportAny]
}

hooks: dict[str, type[HookBase]] = {
    "build": build.Hook,
    "docs": docs.Hook,
    "brei": task.Hook,
    "header": header.Hook,
    "repl": repl.Hook,
    "shebang": shebang.Hook,
    "spdx_license": spdx_license.Hook,
    "quarto_attributes": quarto_attributes.Hook,
} | external_hooks


def create_hook(cfg: Config, h: str, state: HookBase.State) -> HookBase | None:
    if h not in hooks:
        logging.error("hook `%s` not found", h)
        return None

    try:
        hook_cls = hooks[h]
        hook_cfg = msgspec.convert(cfg.hook.get(h, {}), type=hook_cls.Config)
        hook_instance = hook_cls(hook_cfg, state)
        hook_instance.check_prerequisites()
        return hook_instance
    except PrerequisitesFailed as e:
        logging.error("hook `%s`: %s", h, str(e))
    except msgspec.ValidationError as e:
        logging.error("hook `%s`: %s", h, str(e))

    return None


__all__ = ["hooks", "PrerequisitesFailed", "create_hook", "HookBase"]
