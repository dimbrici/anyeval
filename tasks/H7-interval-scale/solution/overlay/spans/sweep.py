"""Concurrency."""
from .validate import check


def max_concurrent(intervals):
    """Largest number of intervals sharing a common point (closed intervals,
    so ``(1, 2)`` and ``(2, 3)`` are both active at 2).  0 for no intervals."""
    ivs = [check(iv) for iv in intervals]
    starts = sorted(s for s, _ in ivs)
    ends = sorted(e for _, e in ivs)
    best = cur = 0
    j = 0
    for s in starts:
        # intervals that ended strictly before s are no longer active
        while ends[j] < s:
            j += 1
            cur -= 1
        cur += 1
        best = max(best, cur)
    return best
