from geo.backend import DictBackend
from geo.lookup import Resolver, normalize_key
from geo.service import describe, describe_many

DATA = {"example.com": {"city": "Oslo", "country": "NO"}}


def test_normalize():
    assert normalize_key("  ExAmple.COM ") == "example.com"


def test_resolve_hits_backend():
    b = DictBackend(DATA)
    r = Resolver(b)
    assert r.resolve("Example.com")["city"] == "Oslo"
    assert b.calls == ["example.com"]


def test_describe():
    r = Resolver(DictBackend(DATA))
    assert describe(r, " example.com ") == "example.com: Oslo, NO"
    assert describe(r, "nope.org") == "nope.org: unknown"
    assert describe_many(r, ["example.com"]) == ["example.com: Oslo, NO"]
