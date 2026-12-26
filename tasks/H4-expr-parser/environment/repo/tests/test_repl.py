import io

from calc import evaluator, repl
from calc.errors import ParseError


def fake(text, variables=None):
    if text.strip() == "bad":
        raise ParseError(0, "unexpected 'bad'")
    return 42


def test_assignment_and_error_offset(monkeypatch):
    monkeypatch.setattr(evaluator, "evaluate", fake)
    s = repl.Session()
    assert s.run_line("x = 7") == "42"
    assert s.variables == {"x": 42}
    out = s.run_line("y = bad")
    assert out.splitlines()[1:] == ["y = bad", "    ^"]
    assert s.run_line("") == ""
    assert len(s.history) == 1
