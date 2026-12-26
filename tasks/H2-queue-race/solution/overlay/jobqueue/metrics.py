"""Named counters shared between worker threads."""
import threading


class Metrics:
    def __init__(self):
        self.counts = {}
        self._lock = threading.Lock()
        # Test hook: called with a point name at interesting places.
        self._yield = lambda point: None

    def incr(self, name, by=1):
        with self._lock:
            current = self.counts.get(name, 0)
            self._yield("metrics:incr")
            self.counts[name] = current + by
            return self.counts[name]

    def get(self, name):
        with self._lock:
            return self.counts.get(name, 0)

    def snapshot(self):
        with self._lock:
            return dict(self.counts)
