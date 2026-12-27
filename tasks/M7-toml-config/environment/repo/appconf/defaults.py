DEFAULTS = {
    "server": {"host": "127.0.0.1", "port": 8080, "debug": False},
    "db": {"url": "sqlite:///app.db", "pool_size": 5, "timeout": 2.5},
    "log": {"level": "INFO"},
}


def fresh_defaults() -> dict:
    return {section: dict(values) for section, values in DEFAULTS.items()}
