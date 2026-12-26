"""Reports over several orders."""
from billing.pricing import calc_total


def daily_report(orders) -> float:
    """Grand total over a list of orders, each a list of items."""
    return round(sum(calc_total(order) for order in orders), 2)
