"""Overlap queries."""
from .validate import check


class IntervalIndex:
    def __init__(self, intervals):
        self._items = [check(iv) for iv in intervals]

    def __len__(self):
        return len(self._items)

    def overlapping(self, lo, hi):
        """All stored intervals intersecting the closed range [lo, hi],
        sorted by (start, end); duplicates are kept."""
        if lo > hi:
            raise ValueError("lo > hi")
        return sorted(iv for iv in self._items if iv[0] <= hi and iv[1] >= lo)

    def count(self, lo, hi):
        return len(self.overlapping(lo, hi))

    def stab(self, x):
        """Intervals containing the point ``x``."""
        return self.overlapping(x, x)
