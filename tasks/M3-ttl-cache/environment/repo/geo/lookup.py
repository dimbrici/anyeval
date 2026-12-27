from typing import Optional


def normalize_key(key: str) -> str:
    return key.strip().lower()


class Resolver:
    """Resolve a key to a record dict via a backend (`backend.fetch(key)`)."""

    def __init__(self, backend):
        self.backend = backend

    def resolve(self, key: str) -> Optional[dict]:
        return self.backend.fetch(normalize_key(key))
