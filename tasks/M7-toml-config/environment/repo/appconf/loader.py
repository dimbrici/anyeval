import os

from .coerce import coerce
from .defaults import fresh_defaults
from .env import env_overrides
from .ini_loader import read_ini


def _apply(cfg: dict, layer: dict, label: str) -> None:
    """Merge raw string values from `layer`; unknown sections/keys are ignored."""
    for section, values in layer.items():
        if section not in cfg:
            continue
        for key, raw in values.items():
            if key not in cfg[section]:
                continue
            cfg[section][key] = coerce(f"{label}{section}.{key}", raw, cfg[section][key])


def load_config(path=None, environ=None) -> dict:
    """Defaults, then the file at `path` (INI), then environment overrides."""
    cfg = fresh_defaults()
    if path is not None:
        _apply(cfg, read_ini(os.fspath(path)), "")
    if environ is None:
        environ = os.environ
    _apply(cfg, env_overrides(environ), "env ")
    return cfg
