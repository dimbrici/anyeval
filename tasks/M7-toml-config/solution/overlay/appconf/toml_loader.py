import os
import tomllib

from .errors import ConfigError
from .defaults import fresh_defaults


def read_toml(path) -> dict:
    """Parse a TOML file into {section: {key: typed value}} for known keys, type-checked."""
    if not os.path.exists(path):
        raise ConfigError(f"config file not found: {path}")
    try:
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{path}: invalid TOML: {exc}") from None
    defaults = fresh_defaults()
    out = {}
    for section, values in data.items():
        if section not in defaults or not isinstance(values, dict):
            continue
        for key, value in values.items():
            if key not in defaults[section]:
                continue
            out.setdefault(section, {})[key] = _check(f"{section}.{key}", value, defaults[section][key])
    return out


def _check(where: str, value, default):
    expected = type(default)
    if expected is float and isinstance(value, int) and not isinstance(value, bool):
        return float(value)
    if type(value) is not expected:
        raise ConfigError(f"{where}: expected {expected.__name__}, got {type(value).__name__}")
    return value
