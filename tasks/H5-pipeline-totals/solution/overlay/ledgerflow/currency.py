"""Fixed exchange rates, expressed as units of USD per one unit of currency."""
from decimal import Decimal

BASE = "USD"

RATES = {
    "USD": Decimal("1"),
    "EUR": Decimal("1.08"),
    "GBP": Decimal("1.27"),
    "CHF": Decimal("1.12"),
    "JPY": Decimal("0.0067"),
}


class UnknownCurrency(KeyError):
    pass


def rate(currency):
    try:
        return RATES[currency.upper()]
    except KeyError:
        raise UnknownCurrency(currency) from None


def convert(amount, currency, base=BASE):
    """Convert ``amount`` of ``currency`` into ``base``."""
    if currency.upper() == base.upper():
        return amount
    return amount * rate(currency) / rate(base)
