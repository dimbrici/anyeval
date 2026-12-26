import json

from geo.backend import DictBackend
from geo.batch import countries, resolve_many
from geo.cli import main
from geo.lookup import Resolver

DATA = {"a.com": {"city": "Oslo", "country": "NO"}, "b.com": {"city": "Bergen", "country": "NO"}}


def test_resolve_many_dedupes():
    b = DictBackend(DATA)
    res = resolve_many(Resolver(b), ["A.com", "a.com ", "x.org", "b.com", ""])
    assert list(res.found) == ["a.com", "b.com"] and res.missing == ["x.org"]
    assert b.calls == ["a.com", "x.org", "b.com"]
    assert countries(res) == {"NO": 2}
    assert round(res.hit_rate, 2) == 0.67


def test_cli(tmp_path, capsys):
    path = tmp_path / "d.json"
    path.write_text(json.dumps(DATA))
    assert main(["--data", str(path), "a.com", "q.net"]) == 0
    assert capsys.readouterr().out.splitlines() == ["a.com: Oslo, NO", "q.net: unknown"]
    assert main(["--data", str(path), "--summary", "a.com", "q.net"]) == 1
