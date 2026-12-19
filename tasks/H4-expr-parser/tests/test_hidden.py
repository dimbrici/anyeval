import pytest

from calc import ParseError, evaluate


def err(text, variables=None):
    with pytest.raises(ParseError) as ei:
        evaluate(text, variables)
    return ei.value.position, ei.value.message


@pytest.mark.parametrize("text,expected", [
    ("1 + 2 * 3", 7),
    ("(1 + 2) * 3", 9),
    ("10 - 4 - 3", 3),
    ("100 / 10 / 5", 2.0),
    ("2 * 3 % 4", 2),
    ("-7 % 3", 2),
    ("7 % -3", -2),
    ("7 / 2", 3.5),
    ("  1\t+\n2 ", 3),
    (".5 + .25", 0.75),
    ("1.5 * 2", 3.0),
])
def test_arithmetic(text, expected):
    r = evaluate(text)
    assert r == expected
    assert type(r) is type(expected)


@pytest.mark.parametrize("text,expected", [
    ("-2 ** 2", -4),
    ("2 ** 3 ** 2", 512),
    ("(-2) ** 2", 4),
    ("2 ** -1", 0.5),
    ("2 ** -2 ** 2", 0.0625),
    ("-2 ** -2", -0.25),
    ("--3", 3),
    ("+-+3", -3),
    ("- - 2 ** 2", 4),
    ("2 * -3", -6),
    ("2 ** 3 * 2", 16),
    ("10 - -2", 12),
    ("3 ** 2 ** 0", 3),
])
def test_unary_and_power(text, expected):
    r = evaluate(text)
    assert r == expected
    assert type(r) is type(expected)
    assert isinstance(evaluate("2 ** 100"), int) and evaluate("2 ** 100") == 1267650600228229401496703205376


def test_functions_and_variables():
    v = {"x": 3, "y": 4.5, "max": 10}
    assert evaluate("max(1, x, 2)", v) == 3
    assert evaluate("min(y, x) + max", v) == 13
    assert evaluate("abs(-x) * abs(2.5 - y)", v) == 6.0
    assert evaluate("max(min(5, 3), 2) ** 2") == 9
    assert evaluate("min(7)") == 7
    assert evaluate("round(2.5)") == 2 and type(evaluate("round(2.5)")) is int
    assert evaluate("round(3.5)") == 4
    assert evaluate("round(1.2345, 2)") == 1.23
    assert evaluate("round(1250, -2)") == 1200
    assert evaluate("round(-x / 2)", v) == -2
    assert evaluate("abs(-3)") == 3 and evaluate("MAX_ok_1 + 1", {"MAX_ok_1": 1}) == 2
    assert evaluate("x", {"x": 5}) == 5


@pytest.mark.parametrize("text,pos,msg", [
    ("1 + $", 4, "unexpected character '$'"),
    ("2 & 3", 2, "unexpected character '&'"),
    ("2.", 1, "unexpected character '.'"),
    ("* $", 2, "unexpected character '$'"),
    ("", 0, "unexpected end of input"),
    ("   ", 3, "unexpected end of input"),
    ("1+", 2, "unexpected end of input"),
    ("2 *  ", 5, "unexpected end of input"),
    ("-", 1, "unexpected end of input"),
    ("*3", 0, "unexpected '*'"),
    ("1 2", 2, "unexpected '2'"),
    ("1.2.3", 3, "unexpected '.3'"),
    ("1+)", 2, "unexpected ')'"),
    ("1+2)", 3, "unexpected ')'"),
    ("1 ** * 2", 5, "unexpected '*'"),
    ("x y", 2, "unexpected 'y'"),
    ("()", 1, "unexpected ')'"),
    ("max(1,)", 6, "unexpected ')'"),
    ("max(,1)", 4, "unexpected ','"),
    ("(1+2", 4, "expected ')'"),
    ("(1+2 3", 5, "expected ')'"),
    ("((1)", 4, "expected ')'"),
    ("max(1 2)", 6, "expected ',' or ')'"),
    ("max(1,2", 7, "expected ',' or ')'"),
    ("max(1;2)", 5, "unexpected character ';'"),
    ("min(1, (2)", 10, "expected ',' or ')'"),
])
def test_syntax_errors(text, pos, msg):
    assert err(text, {"x": 1, "y": 2}) == (pos, msg)


@pytest.mark.parametrize("text,pos,msg", [
    ("foo(1)", 0, "unknown function 'foo'"),
    ("1 + sqrt(4)", 4, "unknown function 'sqrt'"),
    ("1 + x", 4, "undefined variable 'x'"),
    ("  y * 2", 2, "undefined variable 'y'"),
    ("abs()", 0, "abs() takes exactly 1 argument"),
    ("1 + abs(1, 2)", 4, "abs() takes exactly 1 argument"),
    ("min()", 0, "min() takes at least 1 argument"),
    ("max()", 0, "max() takes at least 1 argument"),
    ("round()", 0, "round() takes 1 or 2 arguments"),
    ("2 * round(1, 2, 3)", 4, "round() takes 1 or 2 arguments"),
    ("round(1.5, 0.5)", 11, "round() digits must be an integer"),
    ("round(1.5,  1 + 1.0)", 12, "round() digits must be an integer"),
    ("1 / 0", 2, "division by zero"),
    ("5 % 0", 2, "division by zero"),
    ("1 + 2 / (3 - 3)", 6, "division by zero"),
    ("0 ** -1", 2, "division by zero"),
    ("10.0 ** 1000", 5, "numeric overflow"),
    ("1 + 2.0 ** 5000", 8, "numeric overflow"),
    ("(-8) ** 0.5", 5, "result is not a real number"),
])
def test_eval_errors(text, pos, msg):
    assert err(text) == (pos, msg)


def test_error_priority():
    assert err("1/0 +") == (5, "unexpected end of input")
    assert err("foo(1) +") == (8, "unexpected end of input")
    assert err("1 / 0 + foo(2)") == (2, "division by zero")
    assert err("foo(1/0)") == (0, "unknown function 'foo'")
    assert err("abs(1/0, 2)") == (0, "abs() takes exactly 1 argument")
    assert err("max(1/0, y)") == (5, "division by zero")
    assert err("y + 1/0") == (0, "undefined variable 'y'")
    assert err("1/0 $") == (4, "unexpected character '$'")


def test_error_object_and_no_eval():
    with pytest.raises(ParseError) as ei:
        evaluate("1 +")
    e = ei.value
    assert (e.position, e.message) == (3, "unexpected end of input")
    assert str(e) == "unexpected end of input at position 3"
    # must not be implemented via eval: names/attributes/strings are not part of the language
    assert err("__import__('os')", {}) == (11, "unexpected character \"'\"")
    assert err("1 if 2 else 3") == (2, "unexpected 'if'")
    assert err("a.b", {"a": 1}) == (1, "unexpected character '.'")
    assert err("'x'") == (0, "unexpected character \"'\"")
    assert err("2 ^ 3") == (2, "unexpected character '^'")
    assert err("7 // 2") == (3, "unexpected '/'")
    assert err("1e3") == (1, "unexpected 'e3'")
