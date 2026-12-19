"""Overlap queries: sorted array + max-end segment tree."""
from bisect import bisect_left, bisect_right

from .validate import check


class IntervalIndex:
    def __init__(self, intervals):
        self._items = sorted(check(iv) for iv in intervals)
        n = len(self._items)
        self._starts = [s for s, _ in self._items]
        self._ends_sorted = sorted(e for _, e in self._items)
        size = 1
        while size < n:
            size *= 2
        self._size = size
        tree = [float("-inf")] * (2 * size)
        for i, (_, e) in enumerate(self._items):
            tree[size + i] = e
        for i in range(size - 1, 0, -1):
            a, b = tree[2 * i], tree[2 * i + 1]
            tree[i] = a if a > b else b
        self._tree = tree

    def __len__(self):
        return len(self._items)

    def overlapping(self, lo, hi):
        """All stored intervals intersecting the closed range [lo, hi],
        sorted by (start, end); duplicates are kept."""
        if lo > hi:
            raise ValueError("lo > hi")
        limit = bisect_right(self._starts, hi)   # items[:limit] start <= hi
        out = []
        if limit == 0:
            return out
        tree, size, items = self._tree, self._size, self._items
        stack = [(1, 0, size)]
        while stack:
            node, left, right = stack.pop()
            if left >= limit or tree[node] < lo:
                continue
            if right - left == 1:
                out.append(items[left])
                continue
            mid = (left + right) // 2
            stack.append((2 * node + 1, mid, right))
            stack.append((2 * node, left, mid))
        return out

    def count(self, lo, hi):
        if lo > hi:
            raise ValueError("lo > hi")
        return bisect_right(self._starts, hi) - bisect_left(self._ends_sorted, lo)

    def stab(self, x):
        """Intervals containing the point ``x``."""
        return self.overlapping(x, x)
