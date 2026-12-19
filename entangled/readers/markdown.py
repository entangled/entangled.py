from collections.abc import Generator, Iterator
from functools import partial

from ..config.namespace_default import NamespaceDefault

from ..model import CodeBlock, Content, RawContent, PlainText, ReferenceId, ReferenceMap, ReferenceName
from ..model.properties import get_attribute_string, get_attribute, read_properties, get_classes, get_id
from ..config import Config
from ..errors.user import CodeAttributeError, IndentationError, ParseError
from ..utility import first
from ..iterators.lines import lines
from ..text_location import TextLocation
from ..hooks import HookBase

from .types import InputStream, Reader, RawMarkdownStream
from .delimiters import delimited_token_getter
from .yaml_header import read_yaml_header, get_config

import re
from ..logging import logger

log = logger()


def ignore_block(config: Config) -> Reader[RawContent, bool]:
    get_raw_token = delimited_token_getter(
        config.markers.begin_ignore, config.markers.end_ignore
    )

    def ignore_block_reader(input: InputStream) -> RawMarkdownStream[bool]:
        block = get_raw_token(input)
        if block is None:
            return False
        yield PlainText(block.string)
        return True

    return ignore_block_reader


def code_block_guard(origin: TextLocation, open_match: re.Match[str], close_match: re.Match[str]) -> bool:
    open_indent = open_match["indent"]
    close_indent = close_match["indent"]
    if len(close_indent) < len(open_indent):
        raise IndentationError(origin)
    if open_indent != close_indent:
        return False
    return True


def dedent_line(location: TextLocation, indent: str, line: str):
    # Blank lines lose all their white space, as they do when reading code
    # back from a tangled file.
    if line.strip() == "":
        return line.lstrip(" \t")
    if line.startswith(indent):
        return line.removeprefix(indent)
    raise IndentationError(location)


def dedent(location: TextLocation, source: str, indent: str) -> str:
    return "".join(dedent_line(location, indent, line) for line in lines(source))


def code_block(config: Config) -> Reader[RawContent, bool]:
    get_raw_token = delimited_token_getter(
        config.markers.open, config.markers.close, code_block_guard)

    def code_block_reader(input: InputStream) -> RawMarkdownStream[bool]:
        if not input:
            return False

        block = get_raw_token(input)
        if block is None:
            return False

        namespace = _namespace(config, block.origin)
        indent = block.open_match["indent"]
        properties = read_properties(block.open_match["properties"])
        language_class = first(get_classes(properties)) or config.default_language
        language = config.get_language(language_class) if language_class else None
        if language_class and not language:
            log.warning(f"`{block.origin}`: language `{language_class}` unknown.")
        source = dedent(block.origin, block.content, indent)

        yield CodeBlock(
            properties,
            indent,
            block.open_line.removeprefix(indent),
            block.close_line.removeprefix(indent),
            source,
            block.origin,
            language,
            namespace = namespace
        )

        return True

    return code_block_reader


_DIV_OPEN_PATTERN = re.compile(r"^(?P<indent>\s*):{3,}\s*{(?P<properties>[^{}]*)}\s*:*\s*$")
_DIV_ANY_OPEN_PATTERN = re.compile(r"^\s*:{3,}\s*\S")
_DIV_CLOSE_PATTERN = re.compile(r"^(?P<indent>\s*):{3,}\s*$")
_FENCE_PATTERN = re.compile(r"^\s*(?P<fence>`{3,}|~{3,})")


def fenced_div(config: Config, div_class: str) -> Reader[RawContent, bool]:
    """Reads a Pandoc fenced div (`::: {.cls ...}`) that has class
    `div_class` into a `CodeBlock`. Nested divs and fenced code blocks
    inside the div are kept as verbatim content, so they are not read as
    code blocks of their own."""
    markdown_language = config.get_language("markdown")

    def fenced_div_reader(input: InputStream) -> RawMarkdownStream[bool]:
        if not input:
            return False

        origin, open_line = input.peek()
        open_match = _DIV_OPEN_PATTERN.match(open_line.rstrip())
        if not open_match:
            return False
        properties = read_properties(open_match["properties"])
        if div_class not in get_classes(properties):
            return False
        _ = next(input)

        indent = open_match["indent"]
        depth = 0
        fence: str | None = None
        content: list[str] = []

        for _, line in input.iterator:
            if fence is not None:
                if line.strip().startswith(fence[0] * len(fence)) and \
                        line.strip().strip(fence[0]) == "":
                    fence = None
                content.append(line)
                continue

            if m := _FENCE_PATTERN.match(line):
                fence = m["fence"]
                content.append(line)
                continue

            if m := _DIV_CLOSE_PATTERN.match(line.rstrip()):
                if depth == 0:
                    if len(m["indent"]) < len(indent):
                        raise IndentationError(origin)
                    yield CodeBlock(
                        properties,
                        indent,
                        open_line.removeprefix(indent),
                        line.removeprefix(indent),
                        dedent(origin, "".join(content), indent),
                        origin,
                        markdown_language,
                        namespace=_namespace(config, origin),
                    )
                    return True
                depth -= 1
            elif _DIV_ANY_OPEN_PATTERN.match(line):
                depth += 1

            content.append(line)

        raise ParseError(origin, "unexpected end of file")

    return fenced_div_reader


def _namespace(config: Config, origin: TextLocation) -> tuple[str, ...]:
    if config.namespace is not None:
        return config.namespace
    match config.namespace_default:
        case NamespaceDefault.GLOBAL:
            return ()
        case NamespaceDefault.PRIVATE:
            return (origin.filename.as_posix(),)


def raw_markdown(config: Config, input: InputStream) -> RawMarkdownStream[None]:
    if not input:
        return

    ignore_block_reader = ignore_block(config)
    code_block_reader = code_block(config)
    # Fenced divs are only read as blocks when the `docs` hook is enabled;
    # otherwise they are plain Markdown and code inside them is tangled.
    docs_div_reader = fenced_div(config, "docs") if "docs" in config.hooks else None

    while input:
        if (yield from ignore_block_reader(input)):
            continue
        if docs_div_reader and (yield from docs_div_reader(input)):
            continue
        if (yield from code_block_reader(input)):
            continue

        _, line = next(input)
        yield PlainText(line)


def process_code_block(hooks: list[HookBase], refs: ReferenceMap, code_block: CodeBlock) -> ReferenceId:
    for h in hooks:
        h.on_read(code_block)

    block_id = get_id(code_block.properties)

    try:
        target_file = get_attribute_string(code_block.properties, "file")
    except TypeError:
        raise CodeAttributeError(code_block.origin, "`file` attribute should have string type")

    if mode := get_attribute(code_block.properties, "mode"):
        if type(mode) is int:   # bool is a subtype of int, and we really want an int
            code_block.mode = mode
        elif isinstance(mode, str):
            code_block.mode = int(mode, 8)
        else:
            raise CodeAttributeError(code_block.origin, "`mode` attribute should have string or integer type")

    if block_id is not None:
        # A qualified id (`#ns::name`) adds to a block in another namespace;
        # references inside the block are then resolved in that namespace too.
        name = ReferenceName.from_str(block_id, code_block.namespace)
        code_block.namespace = name.namespace
    elif target_file is not None:
        name = ReferenceName(code_block.namespace, target_file)
    else:
        origin = code_block.origin
        name = ReferenceName(code_block.namespace, f"unnamed-{origin.filename.as_posix()}:{origin.line_number}")
    ref = refs.new_id(code_block.origin.filename, name)

    log.debug(f"Read codeblock `{ref}`")
    if target_file:
        log.debug(f"   - target file: `{target_file}`")
    refs[ref] = code_block

    return ref


def process_token(hooks: list[HookBase], refs: ReferenceMap, token: RawContent) -> Content:
    match token:
        case CodeBlock():
            return process_code_block(hooks, refs, token)
        case _:
            return token


def collect_plain_text[T](inp: Iterator[PlainText | T]) -> Generator[PlainText | T, None, None]:
    plain_content: list[str] = []

    def flush():
        nonlocal plain_content
        if plain_content:
            yield(PlainText("".join(plain_content)))
            plain_content = []

    for token in inp:
        match token:
            case PlainText(t):
                plain_content.append(t)
            case _:
                yield from flush()
                yield token

    yield from flush()
