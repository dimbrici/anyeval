"""Plain-text rendering helpers (not used by the JSON CLI output yet)."""


def render_table(rows, columns):
    """Render a list of dicts as a fixed-width text table."""
    widths = {c: len(c) for c in columns}
    cells = []
    for row in rows:
        line = {c: str(row.get(c, "")) for c in columns}
        for c, v in line.items():
            widths[c] = max(widths[c], len(v))
        cells.append(line)
    header = "  ".join(c.ljust(widths[c]) for c in columns)
    rule = "  ".join("-" * widths[c] for c in columns)
    body = ["  ".join(r[c].ljust(widths[c]) for c in columns) for r in cells]
    return "\n".join([header, rule, *body])


def humanize_seconds(s):
    s = float(s)
    if s < 1:
        return f"{int(round(s * 1000))}ms"
    if s < 60:
        return f"{s:.1f}s"
    m, sec = divmod(int(s), 60)
    return f"{m}m{sec:02d}s"
