from typing import Optional


class BackendError(Exception):
    pass


class DictBackend:
    """In-memory backend; counts calls so tests can see how often it is hit."""

    def __init__(self, data: Optional[dict] = None):
        self.data = dict(data or {})
        self.calls = []
        self.fail_next = False

    def fetch(self, key: str) -> Optional[dict]:
        self.calls.append(key)
        if self.fail_next:
            self.fail_next = False
            raise BackendError("backend down")
        return self.data.get(key)
