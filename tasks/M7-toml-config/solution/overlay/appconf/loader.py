import os

from .coerce import coerce
from .defaults import fresh_defaults
from .env import env_overrides
from .ini_loader import read_ini
from .toml_loader import read_toml


def _apply(cfg: dict, layer: dict, label: str) -> None:
    """Merge raw string values from `layer`; unknown sections/keys are ignored."""
    for section, values in layer.items():
        if section not in cfg:
            continue
        for key, raw in values.items():
            if key not in cfg[section]:
                continue
            cfg[section][key] = coerce(f"{label}{section}.{key}", raw, cfg[section][key])


def _apply_typed(cfg: dict, layer: dict) -> None:
    """Merge already-typed (and validated) values; unknown keys are ignored."""
    for section, values in layer.items():
        if section in cfg:
            cfg[section].update({k: v for k, v in values.items() if k in cfg[section]})


def load_config(path=None, environ=None) -> dict:
    """Defaults, then the file at `path` (TOML if *.toml, else INI), then environment."""
    cfg = fresh_defaults()
    if path is not None:
        path = os.fspath(path)
        if path.lower().endswith(".toml"):
            _apply_typed(cfg, read_toml(path))
        else:
            _apply(cfg, read_ini(path), "")
    if environ is None:
        environ = os.environ
    _apply(cfg, env_overrides(environ), "env ")
    return cfg
