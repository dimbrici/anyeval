import json

from httpwrap.auth import basic, bearer
from httpwrap.client import Client
from httpwrap.paging import collect, iter_pages
from httpwrap.transport import FakeTransport, Response


def page(**kw):
    return Response(200, body=json.dumps(kw).encode())


def test_auth_headers():
    assert bearer("t") == {"Authorization": "Bearer t"}
    assert basic("a", "b") == {"Authorization": "Basic YTpi"}


def test_collect_follows_next():
    t = FakeTransport([page(items=[1, 2], next="/p2"), page(items=[3], next=None)])
    c = Client(t, "http://x", bearer("tok"))
    assert collect(c, "/p1") == [1, 2, 3]
    assert [r[1] for r in t.requests] == ["http://x/p1", "http://x/p2"]
    assert t.requests[0][2] == {"Authorization": "Bearer tok"}


def test_max_pages():
    t = FakeTransport([page(items=[], next="/again")])
    assert len(list(iter_pages(Client(t), "/start", max_pages=3))) == 3
