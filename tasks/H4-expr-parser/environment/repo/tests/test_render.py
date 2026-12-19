from calc.errors import ParseError
from calc.render import caret_line, format_error, format_number


def test_caret():
    assert caret_line("1 + $", 4) == "1 + $\n    ^"
    assert caret_line("1+", 99) == "1+\n  ^"


def test_format_error():
    out = format_error("1 +", ParseError(3, "unexpected end of input"))
    assert out.splitlines() == ["error: unexpected end of input", "1 +", "   ^"]


def test_format_number():
    assert format_number(3) == "3"
    assert format_number(0.1 + 0.2) == "0.3"
