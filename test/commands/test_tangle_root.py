from contextlib import chdir
from pathlib import Path
import json
import logging

import pytest
from watchfiles import Change

from entangled.commands.sync import run_sync
from entangled.commands.watch import watch_set
from entangled.config import Config, ConfigUpdate
from entangled.utility import localize_path

DOC_MD = """
```python
#| file: src/hello.py
print("hello")
```
""".lstrip()


def config(tangle_root: str, allowed_root: str | None = None) -> str:
    # TOML literal strings, so that Windows backslashes are not escapes.
    result = f"version = \"2.4\"\nstyle = \"basic\"\ntangle_root = '{tangle_root}'\n"
    if allowed_root is not None:
        result += f"allowed_roots = ['{allowed_root}']\n"
    return result


def edit(path: Path, old: str, new: str):
    path.write_text(path.read_text().replace(old, new))


def test_relative_tangle_root(tmp_path: Path):
    (tmp_path / "entangled.toml").write_text(config("build"))
    (tmp_path / "doc.md").write_text(DOC_MD)
    with chdir(tmp_path):
        run_sync()
        target = tmp_path / "build" / "src" / "hello.py"
        assert target.exists()
        assert not (tmp_path / "src").exists()

        # Inside the working directory, the file DB keeps relative paths.
        db = json.loads((tmp_path / ".entangled" / "filedb.json").read_text())
        assert "build/src/hello.py" in db["targets"]

        edit(target, 'print("hello")', 'print("goodbye")')
        run_sync()
        assert 'print("goodbye")' in (tmp_path / "doc.md").read_text()


def test_tangle_root_outside_cwd(tmp_path: Path):
    # Resolved, as the tangle root is; on Windows `tmp_path` may contain 8.3
    # short names.
    tmp_path = tmp_path.resolve()
    project = tmp_path / "project"
    out = tmp_path / "out"
    project.mkdir()
    (project / "entangled.toml").write_text(config(str(out), str(out)))
    (project / "doc.md").write_text(DOC_MD)
    with chdir(project):
        run_sync()
        target = out / "src" / "hello.py"
        assert target.exists()

        db = json.loads((project / ".entangled" / "filedb.json").read_text())
        assert target.as_posix() in db["targets"]

        edit(target, 'print("hello")', 'print("goodbye")')
        run_sync()
        assert 'print("goodbye")' in (project / "doc.md").read_text()

        ws = watch_set()
        assert ws.dirs == (project, out / "src")
        assert ws.filter(Change.modified, str(target))
        assert not ws.filter(Change.modified, str(out / "src" / "other.py"))
        assert ws.filter(Change.modified, str(project / "doc.md"))
        assert not ws.filter(Change.modified, str(project / ".entangled" / "filedb.json"))

        # Removing the target from the markdown makes it an orphan. Outside
        # the project it is no longer managed, but not deleted (issue #120).
        (project / "doc.md").write_text("nothing here\n")
        run_sync()
        assert target.exists()
        db = json.loads((project / ".entangled" / "filedb.json").read_text())
        assert target.as_posix() not in db["targets"]
        assert watch_set().dirs == (project,)


def test_watch_set_collapses_nested_dirs(tmp_path: Path):
    # Resolved, as the tangle root is; on Windows `tmp_path` may contain 8.3
    # short names.
    tmp_path = tmp_path.resolve()
    project = tmp_path / "project"
    out = tmp_path / "out"
    project.mkdir()
    (project / "entangled.toml").write_text(config(str(out), str(out)))
    (project / "doc.md").write_text(DOC_MD + """
```python
#| file: top.py
pass
```

```python
#| file: src/deeper/x.py
pass
```
""")
    with chdir(project):
        run_sync()
        assert watch_set().dirs == (project, out)


def test_relative_tangle_root_is_canonical(tmp_path: Path, caplog: pytest.LogCaptureFixture):
    (tmp_path / "real").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "real")
    with chdir(tmp_path), caplog.at_level(logging.INFO):
        cfg = Config() | ConfigUpdate(version="2.4", tangle_root="link/../link/sub")
    assert cfg.tangle_root == (tmp_path / "real" / "sub").resolve()
    assert cfg.tangle_root.is_absolute()
    assert "Relative tangle root" in caplog.text


def test_absolute_tangle_root_not_logged(tmp_path: Path, caplog: pytest.LogCaptureFixture):
    with caplog.at_level(logging.INFO):
        _ = Config() | ConfigUpdate(version="2.4", tangle_root=str(tmp_path))
    assert "Relative tangle root" not in caplog.text


def test_localize_path_with_unresolved_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """The working directory may be reported in a form other than the resolved
    one (symlinks, Windows 8.3 short names); targets inside it under the
    canonical tangle root must still be stored relative."""
    real = tmp_path.resolve() / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    monkeypatch.setattr(Path, "cwd", classmethod(lambda cls: link))
    assert localize_path(real / "src" / "x.py") == Path("src/x.py")
    assert localize_path(link / "src" / "x.py") == Path("src/x.py")
    assert localize_path(tmp_path.resolve() / "other.py").is_absolute()
