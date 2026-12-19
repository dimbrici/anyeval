from pathlib import Path

import pytest

from appconf.errors import ConfigError
from appconf.loader import load_config

TOML = """
[server]
host = "0.0.0.0"
port = 9000
debug = true

[server.tls]
cert = "x.pem"

[db]
pool_size = 12
timeout = 3

[log]
level = "WARNING"
mystery = 1

[extra]
whatever = "ignored"
"""


def write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text)
    return p


def test_toml_values_typed(tmp_path):
    cfg = load_config(write(tmp_path, "app.toml", TOML), environ={})
    assert cfg["server"] == {"host": "0.0.0.0", "port": 9000, "debug": True}
    assert cfg["db"] == {"url": "sqlite:///app.db", "pool_size": 12, "timeout": 3.0}
    assert isinstance(cfg["db"]["timeout"], float)
    assert cfg["log"] == {"level": "WARNING"}
    assert set(cfg) == {"server", "db", "log"}


def test_extension_case_insensitive_and_str_path(tmp_path):
    p = write(tmp_path, "APP.TOML", "[server]\nport = 1234\n")
    assert load_config(str(p), environ={})["server"]["port"] == 1234


def test_toml_string_value_for_int_key_is_error(tmp_path):
    p = write(tmp_path, "a.toml", '[server]\nport = "9000"\n')
    with pytest.raises(ConfigError, match=r"^server\.port: expected int, got str"):
        load_config(p, environ={})


@pytest.mark.parametrize("body,key,exp,got", [
    ("[server]\nport = true\n", "server.port", "int", "bool"),
    ("[server]\ndebug = 1\n", "server.debug", "bool", "int"),
    ("[db]\ntimeout = \"fast\"\n", "db.timeout", "float", "str"),
    ("[log]\nlevel = 5\n", "log.level", "str", "int"),
])
def test_toml_type_mismatches(tmp_path, body, key, exp, got):
    with pytest.raises(ConfigError) as ei:
        load_config(write(tmp_path, "a.toml", body), environ={})
    msg = str(ei.value)
    assert msg.startswith(key) and f"expected {exp}" in msg and f"got {got}" in msg


def test_invalid_toml_and_missing_file(tmp_path):
    p = write(tmp_path, "bad.toml", "[server\nport = \n")
    with pytest.raises(ConfigError) as ei:
        load_config(p, environ={})
    assert str(p) in str(ei.value)
    missing = tmp_path / "gone.toml"
    with pytest.raises(ConfigError, match="config file not found"):
        load_config(missing, environ={})


def test_env_beats_toml_and_coerces(tmp_path):
    p = write(tmp_path, "a.toml", TOML)
    cfg = load_config(p, environ={"APP_SERVER__PORT": "7001", "APP_SERVER__DEBUG": "off",
                                  "APP_DB__TIMEOUT": "0.5"})
    assert cfg["server"]["port"] == 7001 and cfg["server"]["debug"] is False
    assert cfg["db"]["timeout"] == 0.5 and cfg["db"]["pool_size"] == 12
    with pytest.raises(ConfigError, match="env server.port"):
        load_config(p, environ={"APP_SERVER__PORT": "abc"})


def test_env_error_wins_over_nothing_and_file_still_validated(tmp_path):
    # a bad TOML type is reported even when env would override that key
    p = write(tmp_path, "a.toml", '[server]\nport = "x"\n')
    with pytest.raises(ConfigError, match=r"server\.port"):
        load_config(p, environ={"APP_SERVER__PORT": "1"})


def test_ini_still_works_including_unusual_extensions(tmp_path):
    for name in ("app.ini", "app.cfg", "app.conf", "app"):
        p = write(tmp_path, name, "[server]\nport = 4321\ndebug = on\n[db]\ntimeout = 9\n")
        cfg = load_config(p, environ={})
        assert cfg["server"]["port"] == 4321 and cfg["server"]["debug"] is True
        assert cfg["db"]["timeout"] == 9.0
    # INI containing something that is invalid as TOML is still fine under .ini
    p = write(tmp_path, "weird.ini", "[log]\nlevel = it's [fine]\n")
    assert load_config(p, environ={})["log"]["level"] == "it's [fine]"
    assert isinstance(Path(p), Path)
