`Cart` in the `shop` package (`from shop import Cart`) tracks what a customer intends to buy.

`Cart.add_item(sku, unit_price, quantity=1)` currently accepts any quantity, so a zero or negative amount silently corrupts the cart.

Required change:
- `add_item` must raise `ValueError` when `quantity` is zero or negative.
- The error message must contain the word `quantity`.
- When it raises, the cart must be left exactly as it was: nothing is added, and no existing line changes.
- Positive quantities work as before, including the default `quantity=1` and adding to an existing SKU.

Make the change so the behaviour above holds. The tests in `tests/` must pass with `pytest`.
