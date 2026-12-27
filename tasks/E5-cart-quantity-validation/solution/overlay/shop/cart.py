"""A minimal shopping cart."""


class Cart:
    def __init__(self):
        self._lines = {}  # sku -> (unit_price, quantity)

    def add_item(self, sku: str, unit_price: float, quantity: int = 1) -> None:
        """Add `quantity` units of `sku` priced at `unit_price`.

        Raises ValueError (mentioning quantity) if quantity is not positive;
        the cart is left unchanged in that case.
        """
        if quantity <= 0:
            raise ValueError(f"quantity must be a positive integer, got {quantity}")
        price, qty = self._lines.get(sku, (unit_price, 0))
        self._lines[sku] = (price, qty + quantity)

    def quantity_of(self, sku: str) -> int:
        return self._lines.get(sku, (0, 0))[1]

    def total(self) -> float:
        return sum(price * qty for price, qty in self._lines.values())
