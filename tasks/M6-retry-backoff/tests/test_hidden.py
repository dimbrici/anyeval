import pytest

from httpwrap.client import Client
from httpwrap.errors import HTTPStatusError
from httpwrap.retry import RetryPolicy
from httpwrap.transport import ConnectionFailed, FakeTransport, Response


def make(script, **policy):
    sleeps = []
    t = FakeTransport(script)
    c = Client(t, "http://h", {"A": "1"}, retry=RetryPolicy(**policy), sleep=sleeps.append)
    return c, t, sleeps


def test_5xx_then_success_backoff_delays():
    c, t, sleeps = make([Response(500), Response(503), Response(200, body=b"ok")], max_attempts=4, base=0.5, factor=3)
    assert c.get("/x").body == b"ok"
    assert len(t.requests) == 3
    assert sleeps == [0.5, 1.5]


def test_exhaustion_raises_last_response_without_trailing_sleep():
    c, t, sleeps = make([Response(500), Response(502), Response(504)], max_attempts=3, base=1, factor=2)
    with pytest.raises(HTTPStatusError) as ei:
        c.get("/x")
    assert ei.value.response.status == 504
    assert len(t.requests) == 3 and sleeps == [1, 2]


@pytest.mark.parametrize("status", [400, 401, 404, 408, 429])
def test_4xx_not_retried(status):
    c, t, sleeps = make([Response(status), Response(200)], max_attempts=5)
    with pytest.raises(HTTPStatusError):
        c.get("/x")
    assert len(t.requests) == 1 and sleeps == []


def test_connection_errors_retried_and_last_instance_raised():
    errs = [ConnectionFailed("a"), ConnectionFailed("b"), ConnectionFailed("c")]
    c, t, sleeps = make(errs, max_attempts=3, base=0.1, factor=2)
    with pytest.raises(ConnectionFailed) as ei:
        c.post("/x", body=b"data")
    assert ei.value is errs[2]
    assert sleeps == [0.1, 0.2]
    assert all(r[0] == "POST" and r[3] == b"data" and r[2] == {"A": "1"} for r in t.requests)
    assert [r[1] for r in t.requests] == ["http://h/x"] * 3


def test_connection_error_then_success():
    c, t, sleeps = make([ConnectionFailed("x"), Response(200, body=b"{}")], max_attempts=2)
    assert c.get_json("/x") == {}
    assert sleeps == [0.5]


def test_other_exceptions_not_retried():
    c, t, sleeps = make([ValueError("bad"), Response(200)], max_attempts=5)
    with pytest.raises(ValueError):
        c.get("/x")
    assert len(t.requests) == 1 and sleeps == []


def test_max_delay_caps_computed_backoff_only():
    c, t, sleeps = make([Response(500)] * 3 + [Response(200)], max_attempts=4, base=1, factor=10, max_delay=5)
    c.get("/x")
    assert sleeps == [1, 5, 5]
    c, t, sleeps = make([Response(500, {"retry-after": "60"}), Response(200)], max_attempts=2, base=1, max_delay=5)
    c.get("/x")
    assert sleeps == [60]


def test_retry_after_header_used_case_insensitive():
    script = [Response(503, {"RETRY-AFTER": " 7 "}), Response(500, {"Retry-After": "0"}), Response(200)]
    c, t, sleeps = make(script, max_attempts=3, base=0.5, factor=2)
    c.get("/x")
    assert sleeps == [7, 0]


@pytest.mark.parametrize("value", ["Wed, 21 Oct 2026 07:28:00 GMT", "soon", "-3", "1.5", ""])
def test_unusable_retry_after_falls_back(value):
    c, t, sleeps = make([Response(500, {"Retry-After": value}), Response(200)], max_attempts=2, base=0.25)
    c.get("/x")
    assert sleeps == [0.25]


def test_no_retry_policy_and_validation():
    sleeps = []
    t = FakeTransport([Response(500), Response(200)])
    c = Client(t, sleep=sleeps.append)
    with pytest.raises(HTTPStatusError):
        c.get("/x")
    assert len(t.requests) == 1 and sleeps == []
    c = Client(FakeTransport([Response(500)]), retry=RetryPolicy(max_attempts=1), sleep=sleeps.append)
    with pytest.raises(HTTPStatusError):
        c.get("/x")
    assert sleeps == []
    for bad in ({"max_attempts": 0}, {"base": -1}, {"factor": 0.5}, {"max_delay": -1}):
        with pytest.raises(ValueError):
            RetryPolicy(**bad)
