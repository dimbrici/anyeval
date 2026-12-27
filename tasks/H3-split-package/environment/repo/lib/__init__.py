"""timesheet library: parse, model and format time-tracking entries.

Line format (``DEFAULT_DELIMITER`` separated)::

    2024-03-05 | alice | apollo | 1h30m | #review #docs

NOTE: this module has grown to hold everything.  It is overdue for a split.
"""
import datetime as _dt
import re

from .util import clamp, slugify

__version__ = "1.3.0"
__all__ = [
    "LibError", "ParseError", "ValidationError",
    "Entry", "Timesheet", "Summary",
    "parse_duration", "parse_date", "parse_tags", "parse_entry", "parse_timesheet",
    "format_duration", "format_entry", "format_timesheet", "format_report",
    "DEFAULT_DELIMITER", "MAX_MINUTES_PER_ENTRY",
]

DEFAULT_DELIMITER = "|"
MAX_MINUTES_PER_ENTRY = 24 * 60
_DURATION_RE = re.compile(r"^(?:(\d+)h)?(?:(\d+)m)?$")
_TAG_RE = re.compile(r"^#[a-z][a-z0-9_-]*$")


# ---------------------------------------------------------------- errors
class LibError(Exception):
    """Base class for all errors raised by this library."""


class ParseError(LibError):
    def __init__(self, reason, line_no=None, text=None):
        self.reason = reason
        self.line_no = line_no
        self.text = text
        where = f" (line {line_no})" if line_no is not None else ""
        super().__init__(f"{reason}{where}")


class ValidationError(LibError):
    def __init__(self, field, reason):
        self.field = field
        self.reason = reason
        super().__init__(f"{field}: {reason}")


# ---------------------------------------------------------------- parsing
def _split_fields(line, delimiter=DEFAULT_DELIMITER):
    return [part.strip() for part in line.split(delimiter)]


def parse_duration(text):
    """'1h30m' -> 90, '45m' -> 45, '2h' -> 120.  Raises ParseError."""
    text = text.strip().lower().replace(" ", "")
    if not text:
        raise ParseError("empty duration")
    m = _DURATION_RE.match(text)
    if not m or not any(m.groups()):
        raise ParseError(f"bad duration {text!r}")
    hours = int(m.group(1) or 0)
    minutes = int(m.group(2) or 0)
    if m.group(2) is not None and minutes >= 60 and m.group(1) is not None:
        raise ParseError(f"minutes out of range in {text!r}")
    return hours * 60 + minutes


def parse_date(text):
    try:
        return _dt.date.fromisoformat(text.strip())
    except ValueError:
        raise ParseError(f"bad date {text!r}") from None


def parse_tags(text):
    tags = []
    for word in text.split():
        if not _TAG_RE.match(word):
            raise ParseError(f"bad tag {word!r}")
        if word not in tags:
            tags.append(word)
    return tuple(tags)


def parse_entry(line, delimiter=DEFAULT_DELIMITER):
    fields = _split_fields(line, delimiter)
    if len(fields) not in (4, 5):
        raise ParseError(f"expected 4 or 5 fields, got {len(fields)}", text=line)
    date = parse_date(fields[0])
    minutes = parse_duration(fields[3])
    tags = parse_tags(fields[4]) if len(fields) == 5 else ()
    entry = Entry(date=date, person=fields[1], project=fields[2], minutes=minutes, tags=tags)
    entry.validate()
    return entry


def parse_timesheet(text, delimiter=DEFAULT_DELIMITER, skip_invalid=False):
    sheet = Timesheet()
    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            sheet.add(parse_entry(line, delimiter))
        except LibError as exc:
            if skip_invalid:
                sheet.skipped.append((line_no, str(exc)))
                continue
            if isinstance(exc, ParseError):
                exc.line_no = line_no
                exc.text = raw
                raise ParseError(exc.reason, line_no, raw) from None
            raise
    return sheet


# ---------------------------------------------------------------- models
class Entry:
    """One line of work by one person on one project."""

    __slots__ = ("date", "person", "project", "minutes", "tags")

    def __init__(self, date, person, project, minutes, tags=()):
        self.date = date
        self.person = person
        self.project = project
        self.minutes = minutes
        self.tags = tuple(tags)

    def validate(self):
        if not self.person:
            raise ValidationError("person", "must not be empty")
        if not self.project:
            raise ValidationError("project", "must not be empty")
        if not isinstance(self.minutes, int) or self.minutes <= 0:
            raise ValidationError("minutes", "must be a positive integer")
        if self.minutes > MAX_MINUTES_PER_ENTRY:
            raise ValidationError("minutes", f"must be at most {MAX_MINUTES_PER_ENTRY}")
        return self

    @classmethod
    def from_line(cls, line, delimiter=DEFAULT_DELIMITER):
        return parse_entry(line, delimiter)

    @property
    def project_slug(self):
        return slugify(self.project)

    def _key(self):
        return (self.date, self.person, self.project, self.minutes, self.tags)

    def __eq__(self, other):
        return isinstance(other, Entry) and self._key() == other._key()

    def __hash__(self):
        return hash(self._key())

    def __repr__(self):
        return f"Entry({self.date.isoformat()}, {self.person!r}, {self.project!r}, {self.minutes})"

    def __str__(self):
        return format_entry(self)


class Summary:
    """Aggregated minutes per key."""

    def __init__(self, totals):
        self.totals = dict(totals)

    @property
    def grand_total(self):
        return sum(self.totals.values())

    def top(self, n=3):
        items = sorted(self.totals.items(), key=lambda kv: (-kv[1], kv[0]))
        return items[:n]

    def share(self, key):
        total = self.grand_total
        return self.totals.get(key, 0) / total if total else 0.0


class Timesheet:
    def __init__(self, entries=()):
        self.entries = []
        self.skipped = []
        for e in entries:
            self.add(e)

    def add(self, entry):
        if not isinstance(entry, Entry):
            raise ValidationError("entry", "must be an Entry")
        entry.validate()
        self.entries.append(entry)
        return self

    def __len__(self):
        return len(self.entries)

    def __iter__(self):
        return iter(sorted(self.entries, key=lambda e: (e.date, e.person, e.project)))

    def filter(self, person=None, project=None, tag=None, since=None, until=None):
        out = []
        for e in self.entries:
            if person is not None and e.person != person:
                continue
            if project is not None and e.project != project:
                continue
            if tag is not None and tag not in e.tags:
                continue
            if since is not None and e.date < since:
                continue
            if until is not None and e.date > until:
                continue
            out.append(e)
        return Timesheet(out)

    def total_minutes(self):
        return sum(e.minutes for e in self.entries)

    def summarize(self, by="person"):
        if by not in ("person", "project", "date"):
            raise ValidationError("by", f"unknown grouping {by!r}")
        totals = {}
        for e in self.entries:
            key = getattr(e, by)
            key = key.isoformat() if by == "date" else key
            totals[key] = totals.get(key, 0) + e.minutes
        return Summary(totals)

    def overbooked_days(self, limit=10 * 60):
        per_day = {}
        for e in self.entries:
            k = (e.person, e.date)
            per_day[k] = per_day.get(k, 0) + e.minutes
        return sorted(k for k, v in per_day.items() if v > clamp(limit, 1, MAX_MINUTES_PER_ENTRY))

    def render(self, group_by=None):
        return format_timesheet(self, group_by=group_by)


# ---------------------------------------------------------------- formatting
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
