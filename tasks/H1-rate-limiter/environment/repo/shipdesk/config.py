"""Configuration loading."""
import os

from .errors import ConfigError

DEFAULTS = {
    "account": "default",
    "page_size": 50,
}


def load(env=None):
    env = os.environ if env is None else env
    cfg = dict(DEFAULTS)
    if "SHIPDESK_ACCOUNT" in env:
        cfg["account"] = env["SHIPDESK_ACCOUNT"]
    if "SHIPDESK_PAGE_SIZE" in env:
        try:
            cfg["page_size"] = int(env["SHIPDESK_PAGE_SIZE"])
        except ValueError:
            raise ConfigError("SHIPDESK_PAGE_SIZE must be an integer")
        if cfg["page_size"] <= 0:
            raise ConfigError("SHIPDESK_PAGE_SIZE must be positive")
    return cfg
