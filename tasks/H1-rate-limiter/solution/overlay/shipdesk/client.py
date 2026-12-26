"""High level API client."""
from .config import DEFAULTS


class ApiClient:
    def __init__(self, transport, account=None, limiter=None):
        self.limiter = limiter
        self.transport = transport
        self.account = account or DEFAULTS["account"]

    def _call(self, method, path, params=None, body=None):
        if self.limiter is not None:
            self.limiter.acquire(f"api:{self.account}")
        return self.transport.request(method, path, params=params, body=body)

    def get_order(self, order_id):
        return self._call("GET", f"/orders/{int(order_id)}")

    def list_orders(self, status=None):
        params = {"status": status} if status else None
        return self._call("GET", "/orders", params=params)["items"]

    def create_order(self, customer, items):
        return self._call("POST", "/orders", body={"customer": customer, "items": list(items)})

    def ship_order(self, order_id):
        return self._call("POST", f"/orders/{int(order_id)}/ship")
