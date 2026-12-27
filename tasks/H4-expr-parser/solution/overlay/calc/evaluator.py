"""Tokenizer, recursive-descent parser and evaluator for arithmetic expressions."""
import re

from .errors import ParseError

_TOKEN = re.compile(r"\s*(?:(\d+\.\d+|\.\d+|\d+)|([A-Za-z_][A-Za-z0-9_]*)|(\*\*|[-+*/%(),]))")
_WS = re.compile(r"\s*")


def _tokenize(text):
    toks, pos = [], 0
    while True:
        pos = _WS.match(text, pos).end()
        if pos >= len(text):
            break
        m = _TOKEN.match(text, pos)
        if not m:
            raise ParseError(pos, f"unexpected character {text[pos]!r}")
        if m.group(1) is not None:
            kind, val, start = "num", m.group(1), m.start(1)
        elif m.group(2) is not None:
            kind, val, start = "name", m.group(2), m.start(2)
        else:
            kind, val, start = "op", m.group(3), m.start(3)
        toks.append((kind, val, start))
        pos = m.end()
    toks.append(("end", "", len(text)))
    return toks


class _Parser:
    def __init__(self, text):
        self.toks = _tokenize(text)
        self.i = 0

    def peek(self):
        return self.toks[self.i]

    def next(self):
        t = self.toks[self.i]
        self.i += 1
        return t

    def unexpected(self, tok):
        if tok[0] == "end":
            return ParseError(tok[2], "unexpected end of input")
        return ParseError(tok[2], f"unexpected {tok[1]!r}")

    def is_op(self, *ops):
        t = self.peek()
        return t[0] == "op" and t[1] in ops

    def parse(self):
        node = self.expr()
        t = self.peek()
        if t[0] != "end":
            raise self.unexpected(t)
        return node

    def expr(self):
        node = self.term()
        while self.is_op("+", "-"):
            op = self.next()
            node = ("bin", op[1], op[2], node, self.term())
        return node

    def term(self):
        node = self.unary()
        while self.is_op("*", "/", "%"):
            op = self.next()
            node = ("bin", op[1], op[2], node, self.unary())
        return node

    def unary(self):
        if self.is_op("+", "-"):
            op = self.next()
            return ("un", op[1], op[2], self.unary())
        return self.power()

    def power(self):
        base = self.atom()
        if self.is_op("**"):
            op = self.next()
            return ("bin", "**", op[2], base, self.unary())
        return base

    def atom(self):
        t = self.next()
        kind, val, pos = t
        if kind == "num":
            return ("num", float(val) if "." in val else int(val))
        if kind == "name":
            if self.is_op("("):
                self.next()
                args = []
                if self.is_op(")"):
                    self.next()
                    return ("call", val, pos, args)
                while True:
                    args.append((self.peek()[2], self.expr()))
                    if self.is_op(","):
                        self.next()
                        continue
                    if self.is_op(")"):
                        self.next()
                        return ("call", val, pos, args)
                    raise ParseError(self.peek()[2], "expected ',' or ')'")
            return ("var", val, pos)
        if kind == "op" and val == "(":
            node = self.expr()
            if not self.is_op(")"):
                raise ParseError(self.peek()[2], "expected ')'")
            self.next()
            return node
        raise self.unexpected(t)


_ARITY = {
    "abs": (1, 1, "abs() takes exactly 1 argument"),
    "min": (1, None, "min() takes at least 1 argument"),
    "max": (1, None, "max() takes at least 1 argument"),
    "round": (1, 2, "round() takes 1 or 2 arguments"),
}
_FUNCS = {"abs": abs, "min": min, "max": max, "round": round}


def _binop(op, pos, a, b):
    try:
        if op == "+":
            return a + b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        if op == "/":
            return a / b
        if op == "%":
            return a % b
        r = a ** b
    except ZeroDivisionError:
        raise ParseError(pos, "division by zero") from None
    except OverflowError:
        raise ParseError(pos, "numeric overflow") from None
    if isinstance(r, complex):
        raise ParseError(pos, "result is not a real number")
    return r


def _eval(node, variables):
    kind = node[0]
    if kind == "num":
        return node[1]
    if kind == "var":
        if node[1] not in variables:
            raise ParseError(node[2], f"undefined variable {node[1]!r}")
        return variables[node[1]]
    if kind == "un":
        v = _eval(node[3], variables)
        return -v if node[1] == "-" else +v
    if kind == "bin":
        a = _eval(node[3], variables)
        b = _eval(node[4], variables)
        return _binop(node[1], node[2], a, b)
    name, pos, args = node[1], node[2], node[3]
    if name not in _FUNCS:
        raise ParseError(pos, f"unknown function {name!r}")
    lo, hi, msg = _ARITY[name]
    if len(args) < lo or (hi is not None and len(args) > hi):
        raise ParseError(pos, msg)
    vals = [_eval(a, variables) for _, a in args]
    if name == "round" and len(vals) == 2 and type(vals[1]) is not int:
        raise ParseError(args[1][0], "round() digits must be an integer")
    if name in ("min", "max"):
        return _FUNCS[name](vals)
    return _FUNCS[name](*vals)


def evaluate(text, variables=None):
    """Evaluate ``text`` and return an int or float."""
    tree = _Parser(text).parse()
    return _eval(tree, variables or {})
