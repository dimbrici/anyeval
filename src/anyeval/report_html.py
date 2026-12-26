"""The comparison as one HTML page that needs nothing else: two SVG charts, then the tables.

The scatter shows each arm's pass rate against what all its trials cost. The grid
shows passes/graded for every task and arm; darker (brighter in the dark theme)
means a higher share passed, and grey means nothing was graded.
"""

from __future__ import annotations

from html import escape

from anyeval.compare import ArmSummary, Comparison, Table, tables

WIDTH, HEIGHT = 640, 340
LEFT, RIGHT, TOP, BOTTOM = 56, 24, 16, 44
CELL_WIDTH, CELL_HEIGHT, CHAR_WIDTH = 132, 30, 7.2

STYLE = """
:root { --surface:#fcfcfb; --ink:#0b0b0b; --muted:#52514e; --line:#e1e0d9; --mark:#2a78d6;
  --none:#ecebe6;
  --s0:#cce3fd; --s1:#9dc8f7; --s2:#6aabf1; --s3:#2370cd; --s4:#0f4a96;
  --on0:#0b0b0b; --on1:#0b0b0b; --on2:#0b0b0b; --on3:#fff; --on4:#fff; }
@media (prefers-color-scheme: dark) {
  :root { --surface:#1a1a19; --ink:#fff; --muted:#c3c2b7; --line:#383835; --mark:#3987e5;
    --none:#2c2c2a;
    --s0:#0f4a96; --s1:#1757ac; --s2:#2370cd; --s3:#519ced; --s4:#9dc8f7;
    --on0:#fff; --on1:#fff; --on2:#fff; --on3:#0b0b0b; --on4:#0b0b0b; } }
body { background:var(--surface); color:var(--ink); margin:2rem auto; max-width:60rem; padding:0 1rem;
  font:14px/1.45 system-ui, sans-serif; }
h1 { font-size:1.4rem; } h2 { font-size:1.05rem; margin-top:2rem; }
.wide { overflow-x:auto; }
svg { display:block; font:12px system-ui, sans-serif; fill:var(--ink); }
svg .tick { fill:var(--muted); }
svg .axis { stroke:var(--line); }
svg circle { fill:var(--mark); stroke:var(--surface); stroke-width:2; }
.cell { stroke:var(--surface); stroke-width:2; }
.none { fill:var(--none); }
.s0 { fill:var(--s0); } .s1 { fill:var(--s1); } .s2 { fill:var(--s2); } .s3 { fill:var(--s3); } .s4 { fill:var(--s4); }
svg .t0 { fill:var(--on0); } svg .t1 { fill:var(--on1); } svg .t2 { fill:var(--on2); }
svg .t3 { fill:var(--on3); } svg .t4 { fill:var(--on4); }
table { border-collapse:collapse; font-variant-numeric:tabular-nums; }
th, td { border-bottom:1px solid var(--line); padding:.3rem .6rem; text-align:left; }
.note { color:var(--muted); }
"""


def render_html(comparison: Comparison) -> str:
    body = [
        "<h1>Arm comparison</h1>",
        "<h2>Pass rate against cost</h2>",
        _scatter(comparison.arms),
        "<h2>Passes / graded trials, by task and arm</h2>",
        _grid(comparison),
        "<h2>Tables</h2>",
        *(_table(table) for table in tables(comparison)),
    ]
    return (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>Arm comparison</title>\n<style>{STYLE}</style>\n</head>\n<body>\n"
        + "\n".join(body)
        + "\n</body>\n</html>\n"
    )


def _text(x: float, y: float, text: str, anchor: str = "start", css: str = "") -> str:
    kind = f' class="{css}"' if css else ""
    return f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}"{kind}>{escape(text)}</text>'


def _svg(chart: str, width: float, height: float, label: str, parts: list[str]) -> str:
    return (
        f'<div class="wide"><svg id="{chart}" width="{width:.0f}" height="{height:.0f}" '
        f'viewBox="0 0 {width:.0f} {height:.0f}" role="img" aria-label="{label}">' + "".join(parts) + "</svg></div>"
    )


def _scatter(arms: list[ArmSummary]) -> str:
    shown = [a for a in arms if a.pass_rate is not None and a.cost_usd is not None]
    missing = [a.name for a in arms if a not in shown]
    top_cost = max((a.cost_usd for a in shown), default=0) * 1.1 or 1.0
    wide, high = WIDTH - LEFT - RIGHT, HEIGHT - TOP - BOTTOM

    def x(cost: float) -> float:
        return LEFT + wide * cost / top_cost

    def y(rate: float) -> float:
        return TOP + high * (1 - rate)

    parts = []
    for step in range(5):
        share = step / 4
        parts.append(f'<line class="axis" x1="{LEFT}" x2="{WIDTH - RIGHT}" y1="{y(share):.1f}" y2="{y(share):.1f}"/>')
        parts.append(_text(LEFT - 8, y(share) + 4, f"{share:.0%}", "end", "tick"))
        parts.append(_text(x(top_cost * share), HEIGHT - BOTTOM + 18, f"${top_cost * share:.3f}", "middle", "tick"))
    parts.append(_text(LEFT + wide / 2, HEIGHT - 6, "cost per arm, USD (all its trials)", "middle", "tick"))
    points = [(x(a.cost_usd), y(a.pass_rate)) for a in shown]
    taken = [(cx - 6, cy - 6, cx + 6, cy + 6) for cx, cy in points]
    for arm, (cx, cy) in zip(shown, points):
        tip = escape(f"{arm.name}: {arm.pass_rate:.0%} pass rate, ${arm.cost_usd:.4f}")
        parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="6"><title>{tip}</title></circle>')
        label_x, label_y, anchor, box = _place(arm.name, cx, cy, taken)
        taken.append(box)
        parts.append(_text(label_x, label_y, arm.name, anchor))
    chart = _svg("scatter", WIDTH, HEIGHT, "Pass rate against cost per arm", parts)
    if missing:
        chart += f'<p class="note">Not plotted (no pass rate or no cost): {escape(", ".join(missing))}</p>'
    return chart


Box = tuple[float, float, float, float]


def _place(name: str, cx: float, cy: float, taken: list[Box]) -> tuple[float, float, str, Box]:
    """Where a point's label goes: the first spot beside it that covers no point or earlier label."""
    width = CHAR_WIDTH * len(name)
    spots = [(cx + 10, cy + 4, "start"), (cx - 10, cy + 4, "end")]
    for away in range(1, 8):
        spots += [(cx, cy + 4 + 16 * away, "middle"), (cx, cy + 4 - 16 * away, "middle")]
    placed = []
    for x, y, anchor in spots:
        left = x - {"start": 0, "middle": width / 2, "end": width}[anchor]
        box = (left, y - 10, left + width, y + 2)
        placed.append((x, y, anchor, box))
        inside = left >= 0 and box[2] <= WIDTH and box[1] >= 0 and box[3] <= HEIGHT - BOTTOM
        if inside and not any(_overlap(box, other) for other in taken):
            return placed[-1]
    return placed[0]  # crowded beyond reason: the tooltip still names the point


def _overlap(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _grid(comparison: Comparison) -> str:
    names = [arm.name for arm in comparison.arms]
    left = 16 + CHAR_WIDTH * max((len(t) for t in comparison.by_task), default=4)
    column = max(CELL_WIDTH, 16 + CHAR_WIDTH * max((len(n) for n in names), default=0))
    parts = [_text(left + column * (i + 0.5), 14, name, "middle") for i, name in enumerate(names)]
    for row, (task, cells) in enumerate(comparison.by_task.items()):
        top = 22 + CELL_HEIGHT * row
        parts.append(_text(left - 8, top + CELL_HEIGHT / 2 + 4, task, "end"))
        for i, name in enumerate(names):
            step = _step(cells[name])
            css, ink = ("cell none", "tick") if step is None else (f"cell s{step}", f"t{step}")
            tip = escape(f"{task}, {name}: {cells[name]}")
            parts.append(
                f'<rect class="{css}" x="{left + column * i:.1f}" y="{top}" width="{column:.1f}" '
                f'height="{CELL_HEIGHT}" rx="4"><title>{tip}</title></rect>'
            )
            parts.append(_text(left + column * (i + 0.5), top + CELL_HEIGHT / 2 + 4, cells[name], "middle", ink))
    height = 26 + CELL_HEIGHT * len(comparison.by_task)
    return _svg("grid", left + column * len(names), height, "Passes per task and arm", parts)


def _step(cell: str) -> int | None:
    """Colour step 0 to 4 for a "passes/graded" cell, or None when nothing was graded."""
    passed, _, graded = cell.partition("/")
    return None if graded in ("", "0") else 4 * int(passed) // int(graded)


def _table(table: Table) -> str:
    def row(cells: list[str], tag: str) -> str:
        return "<tr>" + "".join(f"<{tag}>{escape(c)}</{tag}>" for c in cells) + "</tr>"

    title = f"<p>{escape(table.title)}</p>" if table.title else ""
    note = f'<p class="note">{escape(table.note)}</p>' if table.note else ""
    body = "".join(row(cells, "td") for cells in table.rows)
    return f'{title}<div class="wide"><table>{row(table.header, "th")}{body}</table></div>{note}'
