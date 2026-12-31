from typing import final, override

from ..logging import logger
from ..model import CodeBlock
from ..model.properties import get_attribute
from .base import HookBase


@final
class Hook(HookBase):
    @override
    @staticmethod
    def priority():
        # After `quarto_attributes`, which may set the `header` attribute, and
        # before `shebang` and `spdx_license`, which also take leading lines.
        return 20

    @override
    def on_read(self, code: CodeBlock):
        header = get_attribute(code.properties, "header")
        if header is None:
            return

        try:
            n = int(header)

        except (ValueError, TypeError):
            logger().warning("header hook expects integer argument, got %s", header)
            return

        if n < 0:
            logger().warning("header hook expects non-negative argument, got %s", header)
            return

        lines = code.source.splitlines(keepends=True)
        code.header = (code.header or "") + "".join(lines[:n])
        code.source = "".join(lines[n:])
