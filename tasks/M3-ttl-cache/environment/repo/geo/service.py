from .config import UNKNOWN


def describe(resolver, key: str) -> str:
    rec = resolver.resolve(key)
    if rec is None:
        return f"{key.strip()}: {UNKNOWN}"
    return f"{key.strip()}: {rec['city']}, {rec['country']}"


def describe_many(resolver, keys) -> list:
    return [describe(resolver, k) for k in keys]
