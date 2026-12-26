from typing import Iterable

from .handles import product_handle


def build_catalog(rows: Iterable[dict]) -> dict:
    """Map handle -> row for every raw product row; later rows win on collisions."""
    catalog = {}
    for row in rows:
        handle = product_handle(row["name"])
        catalog[handle] = {**row, "handle": handle}
    return catalog


def find(catalog: dict, name: str):
    return catalog.get(product_handle(name))
