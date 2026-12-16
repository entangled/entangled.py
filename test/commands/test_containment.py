"""Writes and deletes outside the project directory, see issue #120."""

from contextlib import chdir
from pathlib import Path
import json

import pytest
from rich.console import Console

from entangled.commands.status import tree_from_files
from entangled.commands.sync import run_sync
from entangled.commands.tangle import do_tangle
from entangled.errors.user import HelpfulUserError, OutsideProjectError
from entangled.io import TransactionMode
from entangled.readers.yaml_header import get_config


def block(target: str, text: str = "pass") -> str:
    return f"``` {{.python file={target}}}\n{text}\n```\n\n"


@pytest.fixture
def setup(tmp_path: Path) -> tuple[Path, Path]:
    tmp_path = tmp_path.resolve()
    project = tmp_path / "project"
    outside = tmp_path / "outside"
    project.mkdir()
    outside.mkdir()
    return project, outside


def test_refuse_relative_escape(setup: tuple[Path, Path]):
    project, outside = setup
    (project / "doc.md").write_text(block("inside.py") + block("../outside/evil.py"))
    with chdir(project):
        with pytest.raises(OutsideProjectError):
            do_tangle()
        # The whole transaction fails, not only the offending write.
        assert not (outside / "evil.py").exists()
        assert not (project / "inside.py").exists()


def test_refuse_absolute(setup: tuple[Path, Path]):
    project, outside = setup
    (project / "doc.md").write_text(block((outside / "evil.py").as_posix()))
    with chdir(project):
        with pytest.raises(OutsideProjectError):
            run_sync()
        assert not (outside / "evil.py").exists()


def test_show_does_not_raise(setup: tuple[Path, Path], caplog: pytest.LogCaptureFixture):
    project, outside = setup
    (project / "doc.md").write_text(block("../outside/evil.py"))
    with chdir(project):
        do_tangle(mode=TransactionMode.SHOW)
    assert not (outside / "evil.py").exists()
    # The resolved path and the source location are reported.
    assert str(outside / "evil.py") in caplog.text
    assert "doc.md:1" in caplog.text


def test_refuse_through_symlink(setup: tuple[Path, Path]):
    project, outside = setup
    (project / "link").symlink_to(outside, target_is_directory=True)
    (project / "doc.md").write_text(block("link/evil.py"))
    with chdir(project):
        with pytest.raises(OutsideProjectError):
            do_tangle()
    assert not (outside / "evil.py").exists()


def test_unsafe(setup: tuple[Path, Path]):
    project, outside = setup
    (project / "doc.md").write_text(block("../outside/ok.py"))
    with chdir(project):
        do_tangle(unsafe=True)
    assert (outside / "ok.py").exists()


def test_allowed_roots(setup: tuple[Path, Path]):
    project, outside = setup
    (project / "entangled.toml").write_text(
        f"version = \"2.4\"\nallowed_roots = ['{outside}']\n")
    (project / "doc.md").write_text(block((outside / "ok.py").as_posix()))
    with chdir(project):
        do_tangle()
    assert (outside / "ok.py").exists()


def test_allowed_roots_not_in_header():
    header = {"entangled": {"version": "2.4", "allowed_roots": ["/"]}}
    with pytest.raises(HelpfulUserError):
        _ = get_config(header)


def test_outside_orphan_not_deleted(setup: tuple[Path, Path]):
    project, outside = setup
    target = outside / "ok.py"
    (project / "doc.md").write_text(block(target.as_posix()) + block("inside.py"))
    with chdir(project):
        do_tangle(unsafe=True)
        assert target.exists()

        (project / "doc.md").write_text("nothing here\n")
        do_tangle(unsafe=True)
        assert target.exists()
        assert not (project / "inside.py").exists()
        db = json.loads((project / ".entangled" / "filedb.json").read_text())
        assert db["targets"] == []


def test_status_tree_with_absolute_paths(setup: tuple[Path, Path]):
    project, outside = setup
    with chdir(project):
        tree = tree_from_files([Path("src/a.py"), outside / "b.py"])
    console = Console(record=True, width=200)
    console.print(tree)
    text = console.export_text()
    assert "a.py" in text
    assert "b.py" in text
