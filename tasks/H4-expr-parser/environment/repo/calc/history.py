class History:
    def __init__(self, limit=100):
        self.limit = limit
        self._items = []

    def add(self, text, result):
        self._items.append((text, result))
        del self._items[:-self.limit]

    def last(self):
        return self._items[-1][1] if self._items else None

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)
