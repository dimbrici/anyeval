"""Pretty-printing of errors for the terminal."""
from .errors import ParseError


def caret_line(text, position):
    """Return the source line with a caret under ``position``."""
    position = max(0, min(position, len(text)))
    return f"{text}\n{' ' * position}^"


def format_error(text, exc):
    if isinstance(exc, ParseError):
        return f"error: {exc.message}\n{caret_line(text, exc.position)}"
    return f"error: {exc}"


def format_number(value, precision=12):
    if isinstance(value, int):
        return str(value)
    text = f"{value:.{precision}g}"
    return text
