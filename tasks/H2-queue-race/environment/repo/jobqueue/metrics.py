"""Named counters shared between worker threads."""


class Metrics:
    def __init__(self):
        self.counts = {}
        # Test hook: called with a point name at interesting places.
        self._yield = lambda point: None

    def incr(self, name, by=1):
        current = self.counts.get(name, 0)
        self._yield("metrics:incr")
        self.counts[name] = current + by
        return self.counts[name]

    def get(self, name):
        return self.counts.get(name, 0)

    def snapshot(self):
        return dict(self.counts)
