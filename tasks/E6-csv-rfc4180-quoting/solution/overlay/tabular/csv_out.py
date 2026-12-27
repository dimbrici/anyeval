"""Write table rows as CSV text (RFC 4180 quoting)."""

_NEEDS_QUOTES = frozenset(',"\r\n')


def _field(value) -> str:
    text = str(value)
    if any(ch in _NEEDS_QUOTES for ch in text):
        return '"' + text.replace('"', '""') + '"'
    return text


def to_csv(rows) -> str:
    """Render rows (an iterable of iterables) as CSV text.

    Every field is converted with str() and quoted only when needed.
    Each record is followed by a line feed.
    """
    return "".join(",".join(_field(f) for f in row) + "\n" for row in rows)
