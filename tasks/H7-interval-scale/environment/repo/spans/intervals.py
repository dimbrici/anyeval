"""Merging and gap finding."""
from .validate import check


def merge_intervals(intervals):
    """Merge overlapping or touching closed intervals.

    Returns a new list of (start, end) tuples sorted by start; the input is
    not modified.  ``[(1, 2), (2, 3)]`` merges to ``[(1, 3)]``.
    """
    result = []
    for iv in intervals:
        start, end = check(iv)
        i = 0
        while i < len(result):
            s, e = result[i]
            if s <= end and start <= e:       # overlaps or touches
                start, end = min(start, s), max(end, e)
                del result[i]
                i = 0                         # restart: the grown interval may hit others
            else:
                i += 1
        result.append((start, end))
    result.sort()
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
