from dataclasses import dataclass, field


class ConnectionFailed(Exception):
    """The transport could not reach the server."""


@dataclass
class Response:
    status: int
    headers: dict = field(default_factory=dict)
    body: bytes = b""


class FakeTransport:
    """Replays a script of Response objects / exceptions, recording every request.

    The last scripted item repeats forever once the script is exhausted.
    """

    def __init__(self, script):
        self.script = list(script)
        self.requests = []

    def send(self, method: str, url: str, headers: dict, body: bytes) -> Response:
        self.requests.append((method, url, dict(headers), body))
        idx = min(len(self.requests), len(self.script)) - 1
        item = self.script[idx]
        if isinstance(item, BaseException):
            raise item
        return item
