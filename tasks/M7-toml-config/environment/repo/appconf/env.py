PREFIX = "APP_"


def env_overrides(environ, prefix: str = PREFIX) -> dict:
    """APP_SERVER__PORT=9000 -> {'server': {'port': '9000'}} (raw strings)."""
    out = {}
    for name, value in environ.items():
        if not name.startswith(prefix):
            continue
        parts = name[len(prefix):].lower().split("__")
        if len(parts) != 2 or not all(parts):
            continue
        out.setdefault(parts[0], {})[parts[1]] = value
    return out
