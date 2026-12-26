import json
import time

from .errors import HTTPStatusError
from .headers import get_header
from .retry import parse_retry_after
from .transport import ConnectionFailed, Response


class Client:
    def __init__(self, transport, base_url: str = "", default_headers=None,
                 retry=None, sleep=time.sleep):
        self.transport = transport
        self.base_url = base_url.rstrip("/")
        self.default_headers = dict(default_headers or {})
        self.retry = retry
        self.sleep = sleep

    def request(self, method: str, path: str, headers=None, body: bytes = b"") -> Response:
        url = self.base_url + path
        merged = {**self.default_headers, **(headers or {})}
        attempts = self.retry.max_attempts if self.retry else 1
        for attempt in range(1, attempts + 1):
            last = attempt == attempts
            try:
                response = self.transport.send(method, url, merged, body)
            except ConnectionFailed:
                if last:
                    raise
                self.sleep(self.retry.delay(attempt))
                continue
            if 500 <= response.status <= 599 and not last:
                override = parse_retry_after(get_header(response.headers, "Retry-After"))
                self.sleep(override if override is not None else self.retry.delay(attempt))
                continue
            if response.status >= 400:
                raise HTTPStatusError(response)
            return response

    def get(self, path: str, **kw) -> Response:
        return self.request("GET", path, **kw)

    def post(self, path: str, **kw) -> Response:
        return self.request("POST", path, **kw)

    def get_json(self, path: str, **kw):
        return json.loads(self.get(path, **kw).body.decode("utf-8"))
