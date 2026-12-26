"""In-memory stand-in for the fulfilment backend's HTTP layer."""
import copy

from .errors import ApiError, NotFound


class FakeTransport:
    """Records every request so tests can inspect traffic."""

    def __init__(self, orders=None):
        self.orders = {o["id"]: dict(o) for o in (orders or [])}
        self.calls = []

    def request(self, method, path, params=None, body=None):
        self.calls.append((method, path, dict(params or {}), copy.deepcopy(body)))
        if method == "GET" and path == "/orders":
            status = (params or {}).get("status")
            rows = [o for o in self.orders.values() if status in (None, o["status"])]
            return {"items": copy.deepcopy(sorted(rows, key=lambda o: o["id"]))}
        if method == "GET" and path.startswith("/orders/"):
            oid = int(path.rsplit("/", 1)[1])
            if oid not in self.orders:
                raise NotFound(f"order {oid}")
            return copy.deepcopy(self.orders[oid])
        if method == "POST" and path == "/orders":
            oid = max(self.orders, default=1000) + 1
            self.orders[oid] = {"id": oid, "status": "open", **(body or {})}
            return copy.deepcopy(self.orders[oid])
        if method == "POST" and path.endswith("/ship"):
            oid = int(path.split("/")[2])
            if oid not in self.orders:
                raise NotFound(f"order {oid}")
            self.orders[oid]["status"] = "shipped"
            return copy.deepcopy(self.orders[oid])
        raise ApiError(400, f"unsupported {method} {path}")
