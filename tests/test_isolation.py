"""Kestrel is a separate project from Pigeon/Loft. These pin that it never reads a Pigeon install's settings or data on the same machine."""
import tomllib
from pathlib import Path

from kestrel.compat import default_dir, env, server_db_file

ROOT = Path(__file__).resolve().parent.parent


def test_env_reads_only_kestrel_variables(monkeypatch):
    for k in ("KESTREL_X", "LOFT_X", "PIGEON_X"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("LOFT_X", "loft")
    monkeypatch.setenv("PIGEON_X", "pigeon")
    assert env("X", "dflt") == "dflt"
    monkeypatch.setenv("KESTREL_X", "kestrel")
    assert env("X", "dflt") == "kestrel"


def test_default_dir_never_falls_back_to_an_old_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".loft").mkdir()
    (tmp_path / ".loft" / "config.json").write_text("{}")
    assert default_dir(".kestrel-app", ".loft", ("config.json",)) == tmp_path / ".kestrel-app"


def test_server_uses_its_own_db_file(tmp_path):
    (tmp_path / "loft.db").write_text("")
    (tmp_path / "pigeon.db").write_text("")
    assert server_db_file(tmp_path) == tmp_path / "kestrel.db"


def test_only_the_kestrel_command_is_installed():
    scripts = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["scripts"]
    assert scripts == {"kestrel": "kestrel.cli:entry"}
