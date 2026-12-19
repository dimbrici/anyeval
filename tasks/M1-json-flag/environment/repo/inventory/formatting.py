from typing import Iterable

from .models import Item


def money(value: float) -> str:
    return f"{value:.2f}"


def format_item(item: Item) -> str:
    lines = [
        f"SKU:    {item.sku}",
        f"Name:   {item.name}",
        f"Qty:    {item.qty}",
        f"Price:  {money(item.price)}",
        f"Value:  {money(item.value)}",
        f"Tags:   {', '.join(item.tags) if item.tags else '-'}",
    ]
    return "\n".join(lines)


def format_table(items: Iterable[Item]) -> str:
    items = list(items)
    if not items:
        return "No items."
    width = max(len(i.name) for i in items)
    width = max(width, 4)
    rows = [f"{'SKU':<8} {'NAME':<{width}} {'QTY':>5} {'PRICE':>9}"]
    for i in items:
        rows.append(f"{i.sku:<8} {i.name:<{width}} {i.qty:>5} {money(i.price):>9}")
    total = round(sum(i.value for i in items), 2)
    rows.append(f"Total value: {money(total)}")
    return "\n".join(rows)
