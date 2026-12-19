from pathlib import Path

from entangled.config import Config, ConfigUpdate
from entangled.config.language import Comment, Language
from entangled.interface import Document
from entangled.io import VirtualFS, transaction
from entangled.model import CodeBlock
from entangled.readers import run_reader
from entangled.readers.markdown import code_block


untyped = """
``` {#hello}
-- no language given
```
""".strip()

typed = """
``` {.python #hello}
# language given
```
""".strip()


def read_one(config: Config, text: str) -> CodeBlock:
    ol, rv = run_reader(code_block(config), text)
    assert rv and len(ol) == 1
    assert isinstance(ol[0], CodeBlock)
    return ol[0]


def lean_default(version: str = "2.0") -> ConfigUpdate:
    return ConfigUpdate(version=version, default_language="lean")


def test_default_language_is_none():
    assert Config().default_language is None
    assert (Config() | ConfigUpdate(version="2.0")).default_language is None
    assert read_one(Config(), untyped).language is None


def test_default_language_applies():
    config = Config() | lean_default()
    assert config.default_language == "lean"
    cb = read_one(config, untyped)
    assert cb.language is not None and cb.language.name == "Lean"


def test_explicit_language_wins():
    config = Config() | lean_default()
    cb = read_one(config, typed)
    assert cb.language is not None and cb.language.name == "Python"


def test_default_language_kept_by_later_update():
    config = Config() | lean_default()
    config |= ConfigUpdate(version="2.0")
    assert config.default_language == "lean"


def test_unknown_default_language():
    config = Config() | ConfigUpdate(version="2.0", default_language="nonexistent")
    assert read_one(config, untyped).language is None


INTERCAL = Language("INTERCAL", ["intercal", "ick"], Comment("PLEASE NOTE"))


def test_user_defined_default_language():
    config = Config() | ConfigUpdate(
        version="2.0", languages=[INTERCAL], default_language="ick")
    cb = read_one(config, untyped)
    assert cb.language == INTERCAL


fs = VirtualFS.from_dict({
    "a.md": """
``` {file=a.lean}
def x := 1
```
""".strip()})


def test_tangle_with_default_language():
    doc = Document()
    with transaction(fs=fs) as t:
        doc.config |= lean_default("2.4")
        doc.load_source(t, Path("a.md"))
        source, _ = doc.target_text(Path("a.lean"))
        assert source.splitlines() == [
            "-- ~/~ begin <<a.md#a.lean>>[init]",
            "def x := 1",
            "-- ~/~ end",
        ]
