"""Tiny CLI: `python -m billing.cli 2.5:2 1:1` prints the subtotal."""
import sys

from billing.pricing import compute_total


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    items = []
    for arg in args:
        price, qty = arg.split(":")
        items.append({"price": float(price), "qty": int(qty)})
    print(f"{compute_total(items):.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
