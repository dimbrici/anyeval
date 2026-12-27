import json

from .errors import HTTPStatusError
from .transport import Response


class Client:
    def __init__(self, transport, base_url: str = "", default_headers=None):
        self.transport = transport
        self.base_url = base_url.rstrip("/")
        self.default_headers = dict(default_headers or {})

    def request(self, method: str, path: str, headers=None, body: bytes = b"") -> Response:
        url = self.base_url + path
        merged = {**self.default_headers, **(headers or {})}
        response = self.transport.send(method, url, merged, body)
        if response.status >= 400:
            raise HTTPStatusError(response)
        return response

    def get(self, path: str, **kw) -> Response:
        return self.request("GET", path, **kw)

    def post(self, path: str, **kw) -> Response:
        return self.request("POST", path, **kw)

    def get_json(self, path: str, **kw):
        return json.loads(self.get(path, **kw).body.decode("utf-8"))
