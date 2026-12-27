"""Stage 3: totals."""
from decimal import Decimal


def totals_by(txns, key):
    """Sum amounts grouped by ``key(txn)``; returns {key: total} sorted by key."""
    out = {}
    for t in txns:
        k = key(t)
        out[k] = out.get(k, Decimal("0.00")) + t.amount
    return dict(sorted(out.items()))


def grand_total(txns):
    return sum((t.amount for t in txns), Decimal("0.00"))
