"""Fixed exchange rates, expressed as units of USD per one unit of currency."""

BASE = "USD"

RATES = {
    "USD": 1.0,
    "EUR": 1.08,
    "GBP": 1.27,
    "CHF": 1.12,
    "JPY": 0.0067,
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
