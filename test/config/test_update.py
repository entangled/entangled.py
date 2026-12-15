from pathlib import Path
from entangled.config import Config, ConfigUpdate


def test_null():
    cfg = Config()
    assert cfg | None is cfg


def test_tangle_root_default():
    assert Config().tangle_root == Path.cwd()
    cfg = Config() | ConfigUpdate(version="2.0")
    assert cfg.tangle_root == Path.cwd()


def test_tangle_root_override(tmp_path: Path):
    cfg = Config() | ConfigUpdate(version="2.0", tangle_root=str(tmp_path))
    assert cfg.tangle_root == tmp_path
    assert isinstance(cfg.tangle_root, Path)


def test_tangle_root_expands_home():
    cfg = Config() | ConfigUpdate(version="2.0", tangle_root="~/project")
    assert cfg.tangle_root == Path.home() / "project"
