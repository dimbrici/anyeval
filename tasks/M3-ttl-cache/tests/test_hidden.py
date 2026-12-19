import pytest

from geo.backend import BackendError, DictBackend
from geo.lookup import Resolver
from geo.service import describe

DATA = {
    "a.com": {"city": "Oslo", "country": "NO"},
    "b.com": {"city": "Rome", "country": "IT"},
    "c.com": {"city": "Lima", "country": "PE"},
    "d.com": {"city": "Nuuk", "country": "GL"},
}


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def env():
    b, c = DictBackend(DATA), Clock()
    return b, c, Resolver(b, ttl=10, max_size=3, clock=c)


def test_cache_hit_and_key_normalisation(env):
    b, c, r = env
    assert r.resolve("a.com")["city"] == "Oslo"
    assert r.resolve("  A.COM ")["city"] == "Oslo"
    assert b.calls == ["a.com"]


def test_expiry_boundary(env):
    b, c, r = env
    r.resolve("a.com")
    c.now += 9.99
    r.resolve("a.com")
    assert len(b.calls) == 1
    c.now += 0.01  # exactly ttl old
    r.resolve("a.com")
    assert len(b.calls) == 2
    c.now += 9.0  # timestamp was refreshed on re-fetch
    r.resolve("a.com")
    assert len(b.calls) == 2


def test_ttl_none_never_expires():
    b, c = DictBackend(DATA), Clock()
    r = Resolver(b, ttl=None, clock=c)
    r.resolve("a.com")
    c.now += 1e9
    r.resolve("a.com")
    assert b.calls == ["a.com"]


def test_evicts_oldest_stored_not_least_recently_used(env):
    b, c, r = env
    for k in ("a.com", "b.com", "c.com"):
        r.resolve(k)
        c.now += 1
    r.resolve("a.com")  # hit: must NOT protect a.com
    r.resolve("d.com")  # evicts a.com
    assert len(r) == 3
    b.calls.clear()
    r.resolve("b.com"); r.resolve("c.com"); r.resolve("d.com")
    assert b.calls == []
    r.resolve("a.com")
    assert b.calls == ["a.com"]


def test_refetched_expired_key_counts_as_newest(env):
    b, c, r = env
    r.resolve("a.com"); c.now += 4
    r.resolve("b.com"); c.now += 4
    r.resolve("c.com"); c.now += 3  # a.com expired (age 11), b age 7, c age 3
    r.resolve("a.com")  # re-fetched; now newest. cache full? a replaced in place
    r.resolve("d.com")  # evicts oldest stored: b.com
    b.calls.clear()
    r.resolve("a.com"); r.resolve("c.com"); r.resolve("d.com")
    assert b.calls == []
    r.resolve("b.com")
    assert b.calls == ["b.com"]


def test_negative_and_error_not_cached(env):
    b, c, r = env
    assert r.resolve("zzz.com") is None
    assert r.resolve("zzz.com") is None
    assert b.calls == ["zzz.com", "zzz.com"]
    assert len(r) == 0
    b.fail_next = True
    with pytest.raises(BackendError):
        r.resolve("a.com")
    assert len(r) == 0
    assert r.resolve("a.com")["city"] == "Oslo"


def test_invalidate(env):
    b, c, r = env
    r.resolve("a.com")
    assert r.invalidate("  A.com") is True
    assert r.invalidate("a.com") is False
    assert r.invalidate("never.com") is False
    r.resolve("a.com")
    assert b.calls == ["a.com", "a.com"]


def test_len_ignores_expired(env):
    b, c, r = env
    r.resolve("a.com"); c.now += 6
    r.resolve("b.com"); c.now += 5
    assert len(r) == 1


def test_invalid_config_and_defaults():
    with pytest.raises(ValueError):
        Resolver(DictBackend(), ttl=0)
    with pytest.raises(ValueError):
        Resolver(DictBackend(), ttl=-1)
    with pytest.raises(ValueError):
        Resolver(DictBackend(), max_size=0)
    r = Resolver(DictBackend(DATA))  # old one-argument form
    assert describe(r, "a.com") == "a.com: Oslo, NO"
    assert len(r) == 1
