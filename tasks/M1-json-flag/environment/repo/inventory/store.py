import json
import os
from typing import Iterable, Optional

from .models import Item


class Store:
    """JSON-file backed item store."""

    def __init__(self, path: str):
        self.path = path
        self._items = {}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                for rec in json.load(fh):
                    item = Item.from_record(rec)
                    self._items[item.sku] = item

    def all(self, tag: Optional[str] = None) -> list:
        items = sorted(self._items.values(), key=lambda i: i.sku)
        if tag is not None:
            items = [i for i in items if tag in i.tags]
        return items

    def get(self, sku: str) -> Optional[Item]:
        return self._items.get(sku)

    def add(self, item: Item) -> None:
        self._items[item.sku] = item

    def save(self) -> None:
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump([i.to_record() for i in self.all()], fh, indent=2)
