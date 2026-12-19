"""Line-oriented REPL logic (I/O-free so it can be tested)."""
import re

from . import evaluator
from .errors import ParseError
from .history import History
from .render import format_error, format_number

_ASSIGN = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=(?!=)\s*(.*)$")


class Session:
    def __init__(self):
        self.variables = {}
        self.history = History()

    def run_line(self, line):
        """Evaluate one input line; return the text to print."""
        if not line.strip():
            return ""
        m = _ASSIGN.match(line)
        target, expr = (m.group(1), m.group(2)) if m else (None, line)
        try:
            value = evaluator.evaluate(expr, dict(self.variables))
        except ParseError as exc:
            offset = len(line) - len(expr)
            shifted = ParseError(exc.position + offset, exc.message)
            return format_error(line, shifted)
        if target:
            self.variables[target] = value
        self.history.add(line, value)
        return format_number(value)
