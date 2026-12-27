"""Token-bucket rate limiter with per-key buckets and an injectable clock."""
import time

from .errors import ShipDeskError


class RateLimited(ShipDeskError):
    def __init__(self, retry_after):
        super().__init__(f"rate limited; retry after {retry_after:.3f}s")
        self.retry_after = retry_after


class RateLimiter:
    def __init__(self, capacity, refill_rate, clock=time.monotonic):
        if capacity <= 0 or refill_rate <= 0:
            raise ValueError("capacity and refill_rate must be positive")
        self.capacity = capacity
        self.refill_rate = refill_rate
        self.clock = clock
        self._buckets = {}

    def _refill(self, key):
        now = self.clock()
        b = self._buckets.get(key)
        if b is None:
            b = self._buckets[key] = [float(self.capacity), now]
            return b
        elapsed = max(0.0, now - b[1])
        b[0] = min(float(self.capacity), b[0] + elapsed * self.refill_rate)
        b[1] = max(b[1], now)
        return b

    def tokens(self, key):
        return self._refill(key)[0]

    def acquire(self, key, cost=1):
        if cost <= 0 or cost > self.capacity:
            raise ValueError("cost must be in (0, capacity]")
        b = self._refill(key)
        if b[0] >= cost:
            b[0] -= cost
            return None
        raise RateLimited((cost - b[0]) / self.refill_rate)
