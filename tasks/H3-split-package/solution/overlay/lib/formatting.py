"""Model -> text formatting."""
from ._constants import DEFAULT_DELIMITER


def _pad(text, width, right=False):
    return text.rjust(width) if right else text.ljust(width)


def format_duration(minutes):
    if minutes < 0:
        raise ValueError("negative duration")
    h, m = divmod(minutes, 60)
    if h and m:
        return f"{h}h{m:02d}m"
    if h:
        return f"{h}h"
    return f"{m}m"


def format_entry(entry, delimiter=DEFAULT_DELIMITER):
    parts = [entry.date.isoformat(), entry.person, entry.project, format_duration(entry.minutes)]
    if entry.tags:
        parts.append(" ".join(entry.tags))
    return f" {delimiter} ".join(parts)


def format_timesheet(sheet, group_by=None):
    if group_by is None:
        return "\n".join(format_entry(e) for e in sheet)
    summary = sheet.summarize(group_by)
    width = max((len(k) for k in summary.totals), default=0)
    lines = []
    for key in sorted(summary.totals):
        lines.append(f"{_pad(key, width)}  {_pad(format_duration(summary.totals[key]), 7, right=True)}")
    return "\n".join(lines)


def format_report(sheet, title="Timesheet"):
    lines = [title, "=" * len(title)]
    if not len(sheet):
        lines.append("(no entries)")
        return "\n".join(lines)
    lines.append(format_timesheet(sheet))
    lines.append("")
    summary = sheet.summarize("person")
    for person, minutes in summary.top(3):
        pct = summary.share(person) * 100
        lines.append(f"{person}: {format_duration(minutes)} ({pct:.0f}%)")
    lines.append(f"total: {format_duration(sheet.total_minutes())}")
    return "\n".join(lines)
