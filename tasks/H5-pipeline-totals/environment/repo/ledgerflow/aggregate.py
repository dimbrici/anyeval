"""Stage 3: totals."""
import itertools


def totals_by(txns, key):
    """Sum amounts grouped by ``key(txn)``; returns {key: total} sorted by key."""
    out = {}
    for k, group in itertools.groupby(txns, key=key):
        out[k] = sum(t.amount for t in group)
    return dict(sorted(out.items()))


def grand_total(txns):
    return sum(t.amount for t in txns)
