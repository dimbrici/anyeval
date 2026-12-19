import time
from typing import Optional

from .config import DEFAULT_MAX_SIZE, DEFAULT_TTL


def normalize_key(key: str) -> str:
    return key.strip().lower()


class Resolver:
    """Resolve a key to a record dict via a backend (`backend.fetch(key)`), with a TTL cache."""

    def __init__(self, backend, ttl=DEFAULT_TTL, max_size=DEFAULT_MAX_SIZE, clock=time.monotonic):
        if ttl is not None and ttl <= 0:
            raise ValueError("ttl must be positive or None")
        if max_size < 1:
            raise ValueError("max_size must be >= 1")
        self.backend = backend
        self.ttl = ttl
        self.max_size = max_size
        self.clock = clock
        self._cache = {}  # key -> (stored_at, record); dict order == storing order

    def _fresh(self, stored_at: float, now: float) -> bool:
        return self.ttl is None or now - stored_at < self.ttl

    def _purge(self) -> None:
        now = self.clock()
        for k in [k for k, (t, _) in self._cache.items() if not self._fresh(t, now)]:
            del self._cache[k]

    def resolve(self, key: str) -> Optional[dict]:
        key = normalize_key(key)
        entry = self._cache.get(key)
        if entry is not None:
            if self._fresh(entry[0], self.clock()):
                return entry[1]
            del self._cache[key]
        record = self.backend.fetch(key)
        if record is None:
            return None
        if len(self._cache) >= self.max_size:
            del self._cache[next(iter(self._cache))]
        self._cache[key] = (self.clock(), record)
        return record

    def invalidate(self, key: str) -> bool:
        return self._cache.pop(normalize_key(key), None) is not None

    def __len__(self) -> int:
        self._purge()
        return len(self._cache)
