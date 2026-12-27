"""Write table rows as CSV text."""


def to_csv(rows) -> str:
    """Render rows (an iterable of iterables) as CSV text.

    Every field is converted with str(). Each record is followed by a line feed.
    """
    lines = []
    for row in rows:
        lines.append(",".join(str(field) for field in row) + "\n")
    return "".join(lines)
