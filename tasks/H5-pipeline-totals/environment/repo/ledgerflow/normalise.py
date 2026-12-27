"""Stage 2: clean up and convert to the base currency."""
from dataclasses import replace

from .currency import BASE, convert


def normalise_category(name):
    return " ".join(name.split()).lower() or "uncategorised"


def normalise(txns, base=BASE):
    """Return new Txns in ``base`` currency, rounded to cents, de-duplicated by id."""
    seen = set()
    out = []
    for t in txns:
        if t.id in seen:
            continue
        seen.add(t.id)
        out.append(replace(
            t,
            category=normalise_category(t.category),
            amount=round(convert(t.amount, t.currency, base), 2),
            currency=base,
        ))
    return out
