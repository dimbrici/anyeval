import pytest

from httpwrap.client import Client
from httpwrap.errors import HTTPStatusError
from httpwrap.headers import get_header
from httpwrap.transport import ConnectionFailed, FakeTransport, Response


def test_get_json():
    t = FakeTransport([Response(200, body=b'{"a": 1}')])
    c = Client(t, "http://x/", {"X-Id": "1"})
    assert c.get_json("/p") == {"a": 1}
    assert t.requests[0][:2] == ("GET", "http://x/p")
    assert t.requests[0][2] == {"X-Id": "1"}


def test_status_error():
    c = Client(FakeTransport([Response(404)]))
    with pytest.raises(HTTPStatusError) as ei:
        c.get("/nope")
    assert ei.value.response.status == 404


def test_connection_failed_propagates():
    c = Client(FakeTransport([ConnectionFailed("boom")]))
    with pytest.raises(ConnectionFailed):
        c.get("/")


def test_header_lookup():
    assert get_header({"retry-after": "3"}, "Retry-After") == "3"
