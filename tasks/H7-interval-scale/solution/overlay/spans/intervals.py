"""Merging and gap finding."""
from .validate import check


def merge_intervals(intervals):
    """Merge overlapping or touching closed intervals.

    Returns a new list of (start, end) tuples sorted by start; the input is
    not modified.  ``[(1, 2), (2, 3)]`` merges to ``[(1, 3)]``.
    """
    items = sorted(check(iv) for iv in intervals)
    result = []
    for start, end in items:
        if result and start <= result[-1][1]:
            if end > result[-1][1]:
                result[-1] = (result[-1][0], end)
        else:
            result.append((start, end))
    return result


def total_length(intervals):
    """Total length of the union of the intervals."""
    return sum(e - s for s, e in merge_intervals(intervals))


def find_gaps(intervals, lo, hi):
    """Uncovered parts of [lo, hi] as (start, end) tuples with start < end."""
    if lo > hi:
        raise ValueError("lo > hi")
    gaps = []
    cursor = lo
    for s, e in merge_intervals(intervals):
        if e < lo or s > hi:
            continue
        if s > cursor:
            gaps.append((cursor, s))
        cursor = max(cursor, e)
    if cursor < hi:
        gaps.append((cursor, hi))
    return gaps
