"""Domain objects."""
from ._constants import DEFAULT_DELIMITER, MAX_MINUTES_PER_ENTRY
from .errors import ValidationError
from .util import clamp, slugify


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
        from .parsing import parse_entry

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
        from .formatting import format_entry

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
        from .formatting import format_timesheet

        return format_timesheet(self, group_by=group_by)
