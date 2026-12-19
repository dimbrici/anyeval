import datetime as dt

import pytest

import lib
from lib import Entry, ParseError, Timesheet, parse_duration, parse_entry, format_entry


def test_durations():
    assert parse_duration("1h30m") == 90
    assert parse_duration("45m") == 45
    with pytest.raises(ParseError):
        parse_duration("abc")


def test_roundtrip():
    line = "2024-03-05 | alice | apollo | 1h30m | #review #docs"
    e = parse_entry(line)
    assert e.minutes == 90 and e.tags == ("#review", "#docs")
    assert format_entry(e) == line
    assert str(Entry.from_line(line)) == line


def test_sheet():
    s = lib.parse_timesheet("2024-03-05|a|p|1h\n2024-03-06|b|p|30m\n")
    assert s.total_minutes() == 90
    assert s.summarize("person").top(1) == [("a", 60)]
    assert "total: 1h30m" in lib.format_report(s)
