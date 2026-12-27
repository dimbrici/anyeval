import pytest

from appconf.errors import ConfigError
from appconf.loader import load_config


def test_defaults_only():
    cfg = load_config(environ={})
    assert cfg["server"]["port"] == 8080 and cfg["db"]["timeout"] == 2.5


def test_ini_file(tmp_path):
    p = tmp_path / "app.ini"
    p.write_text("[server]\nport = 9000\ndebug = yes\n[log]\nlevel = DEBUG\n[nope]\nx = 1\n")
    cfg = load_config(p, environ={})
    assert cfg["server"] == {"host": "127.0.0.1", "port": 9000, "debug": True}
    assert cfg["log"]["level"] == "DEBUG" and "nope" not in cfg


def test_env_beats_file(tmp_path):
    p = tmp_path / "app.ini"
    p.write_text("[server]\nport = 9000\n")
    assert load_config(p, environ={"APP_SERVER__PORT": "7000"})["server"]["port"] == 7000


def test_errors(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "missing.ini", environ={})
    with pytest.raises(ConfigError, match="server.port"):
        load_config(environ={"APP_SERVER__PORT": "abc"})
