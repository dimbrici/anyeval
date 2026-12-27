"""Concurrency."""
from .validate import check


def max_concurrent(intervals):
    """Largest number of intervals sharing a common point (closed intervals,
    so ``(1, 2)`` and ``(2, 3)`` are both active at 2).  0 for no intervals."""
    ivs = [check(iv) for iv in intervals]
    best = 0
    for s, _ in ivs:
        active = sum(1 for a, b in ivs if a <= s <= b)
        best = max(best, active)
    return best
