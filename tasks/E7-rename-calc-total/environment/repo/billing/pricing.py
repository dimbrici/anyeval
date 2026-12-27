"""Pricing rules."""

TAX_RATE = 0.2


def calc_total(items) -> float:
    """Return the subtotal of items, each a dict with "price" and "qty"."""
    return round(sum(item["price"] * item["qty"] for item in items), 2)
