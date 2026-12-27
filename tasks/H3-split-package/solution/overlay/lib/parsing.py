"""Text -> model parsing."""
import datetime as _dt
import re

from ._constants import DEFAULT_DELIMITER
from .errors import LibError, ParseError
from .models import Entry, Timesheet

_DURATION_RE = re.compile(r"^(?:(\d+)h)?(?:(\d+)m)?$")
_TAG_RE = re.compile(r"^#[a-z][a-z0-9_-]*$")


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
