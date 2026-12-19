import io

import pytest

from shipdesk import cli
from shipdesk.client import ApiClient
from shipdesk.errors import ShipDeskError
from shipdesk.queue import JobQueue
from shipdesk.ratelimit import RateLimited, RateLimiter
from shipdesk.transport import FakeTransport
from shipdesk.worker import Worker


class Clock:
    def __init__(self, t=100.0):
        self.t = t

    def __call__(self):
        return self.t


def mk():
    return FakeTransport([{"id": 1001, "status": "open", "customer": "ann"}])


def test_bucket_basics():
    clk = Clock()
    rl = RateLimiter(capacity=2, refill_rate=1.0, clock=clk)
    assert rl.tokens("a") == 2
    assert rl.acquire("a") is None
    assert rl.acquire("a") is None
    with pytest.raises(RateLimited) as e:
        rl.acquire("a")
    assert e.value.retry_after == pytest.approx(1.0)
    assert isinstance(e.value, ShipDeskError)
    assert rl.tokens("a") == pytest.approx(0.0)  # failed acquire deducts nothing
    clk.t += 0.5
    with pytest.raises(RateLimited) as e:
        rl.acquire("a")
    assert e.value.retry_after == pytest.approx(0.5)
    clk.t += 0.5
    assert rl.acquire("a") is None


def test_refill_cap_cost_and_keys():
    clk = Clock()
    rl = RateLimiter(5, 2.0, clock=clk)
    rl.acquire("x", cost=5)
    with pytest.raises(RateLimited) as e:
        rl.acquire("x", cost=3)
    assert e.value.retry_after == pytest.approx(1.5)
    assert rl.acquire("y", cost=5) is None  # independent key
    clk.t += 1000
    assert rl.tokens("x") == 5  # capped
    clk.t -= 2000  # clock goes backwards: no token loss
    assert rl.tokens("x") == 5
    for bad in (0, -1):
        with pytest.raises(ValueError):
            rl.acquire("x", cost=bad)
    with pytest.raises(ValueError):
        rl.acquire("x", cost=6)


def test_validation():
    with pytest.raises(ValueError):
        RateLimiter(0, 1)
    with pytest.raises(ValueError):
        RateLimiter(1, 0)
    with pytest.raises(ValueError):
        RateLimiter(-1, 1)


def test_client_limits_all_methods_before_transport():
    clk = Clock()
    tr = mk()
    c = ApiClient(tr, account="acme", limiter=RateLimiter(2, 1.0, clk))
    c.get_order(1001)
    c.list_orders()
    n = len(tr.calls)
    for fn in (lambda: c.get_order(1001), lambda: c.list_orders("open"),
               lambda: c.create_order("z", []), lambda: c.ship_order(1001)):
        with pytest.raises(RateLimited):
            fn()
    assert len(tr.calls) == n
    clk.t += 1
    assert c.ship_order(1001)["status"] == "shipped"


def test_client_key_per_account_and_default_unlimited():
    clk = Clock()
    rl = RateLimiter(1, 1.0, clk)
    a = ApiClient(mk(), account="a", limiter=rl)
    b = ApiClient(mk(), account="b", limiter=rl)
    a.get_order(1001)
    b.get_order(1001)  # different key
    with pytest.raises(RateLimited):
        a.get_order(1001)
    assert rl.tokens("api:a") == pytest.approx(0)
    c = ApiClient(mk())
    for _ in range(50):
        c.get_order(1001)


def test_cli_limited():
    clk = Clock()
    tr = mk()
    client = ApiClient(tr)
    rl = RateLimiter(1, 0.5, clk)
    out, err = io.StringIO(), io.StringIO()
    assert cli.main(["fetch", "1001"], client=client, out=out, err=err, limiter=rl) == 0
    n = len(tr.calls)
    out2, err2 = io.StringIO(), io.StringIO()
    rc = cli.main(["fetch", "1001"], client=client, out=out2, err=err2, limiter=rl)
    assert rc == 75
    assert out2.getvalue() == ""
    assert err2.getvalue().strip() == "rate limited: retry after 2.0s"
    assert len(tr.calls) == n
    # other command has its own bucket
    assert cli.main(["list"], client=client, out=io.StringIO(), err=io.StringIO(), limiter=rl) == 0
    clk.t += 2
    assert cli.main(["fetch", "1001"], client=client, out=io.StringIO(), err=io.StringIO(), limiter=rl) == 0


def test_cli_without_limiter_unchanged():
    out = io.StringIO()
    assert cli.main(["list"], client=ApiClient(mk()), out=out, err=io.StringIO()) == 0


def test_worker_defers_and_keeps_order():
    clk = Clock()
    tr = mk()
    q = JobQueue([{"kind": "fetch", "order_id": 1001}, {"kind": "fetch", "order_id": 1001},
                  {"kind": "ship", "order_id": 1001}])
    w = Worker(ApiClient(tr), q, limiter=RateLimiter(1, 1.0, clk))
    assert w.run_once() == "done"
    assert w.run_once() == "deferred"
    assert w.retry_after == pytest.approx(1.0)
    assert len(q) == 2 and len(w.results) == 1 and w.failures == []
    # ship has its own bucket and was behind the deferred fetch: order preserved
    assert q.pop() == {"kind": "fetch", "order_id": 1001}
    q.push_front({"kind": "fetch", "order_id": 1001})
    n = w.run_until_idle()
    assert n == 0 and len(q) == 2  # stops immediately on deferral
    clk.t += 1
    assert w.run_until_idle() == 2 and len(w.results) == 3


def test_worker_run_until_idle_stops_midway():
    clk = Clock()
    q = JobQueue([{"kind": "fetch", "order_id": 1001} for _ in range(4)])
    w = Worker(ApiClient(mk()), q, limiter=RateLimiter(2, 1.0, clk))
    assert w.run_until_idle() == 2
    assert len(q) == 2


def test_worker_client_limiter_defers_without_refund():
    clk = Clock()
    wl = RateLimiter(5, 1.0, clk)
    cl = RateLimiter(1, 1.0, clk)
    client = ApiClient(mk(), limiter=cl)
    q = JobQueue([{"kind": "fetch", "order_id": 1001}, {"kind": "fetch", "order_id": 1001}])
    w = Worker(client, q, limiter=wl)
    assert w.run_once() == "done"
    assert w.run_once() == "deferred"
    assert len(q) == 1 and w.failures == [] and w.retry_after == pytest.approx(1.0)
    assert wl.tokens("worker:fetch") == pytest.approx(3.0)  # both attempts spent a token
