from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from sched.planner import runs_between, upcoming
from sched.rules import DailyRule, parse_rule

UTC = timezone.utc
NY = ZoneInfo("America/New_York")
SYD = ZoneInfo("Australia/Sydney")


def utc(*a):
    return datetime(*a, tzinfo=UTC)


def test_spring_forward_gap_shifted():
    rule = parse_rule("daily 02:30 America/New_York")
    run = rule.next_run(utc(2024, 3, 10, 6, 0))
    assert run.astimezone(UTC) == utc(2024, 3, 10, 7, 30)
    assert (run.hour, run.minute) == (3, 30)
    assert run.utcoffset() == timedelta(hours=-4)


def test_after_the_shifted_run_goes_to_next_day():
    rule = parse_rule("daily 02:30 America/New_York")
    run = rule.next_run(utc(2024, 3, 10, 7, 30))
    assert run.astimezone(UTC) == utc(2024, 3, 11, 6, 30)
    assert (run.hour, run.minute) == (2, 30)
    day_before = rule.next_run(utc(2024, 3, 9, 12, 0))
    assert day_before.astimezone(UTC) == utc(2024, 3, 10, 7, 30)


def test_fall_back_first_occurrence_only():
    rule = parse_rule("daily 01:30 America/New_York")
    run = rule.next_run(utc(2024, 11, 3, 4, 0))
    assert run.astimezone(UTC) == utc(2024, 11, 3, 5, 30)
    assert run.utcoffset() == timedelta(hours=-4)
    after_first = rule.next_run(utc(2024, 11, 3, 5, 30))
    assert after_first.astimezone(UTC) == utc(2024, 11, 4, 6, 30)


def test_after_inside_repeated_hour_never_goes_backwards():
    rule = parse_rule("daily 01:30 America/New_York")
    after = datetime(2024, 11, 3, 1, 10, fold=1, tzinfo=NY)  # 06:10 UTC
    assert after.astimezone(UTC) == utc(2024, 11, 3, 6, 10)
    run = rule.next_run(after)
    assert run.astimezone(UTC) == utc(2024, 11, 4, 6, 30)
    assert run.astimezone(UTC) > after.astimezone(UTC)
    # after given in the rule's own zone, during the first pass of the hour
    run = rule.next_run(datetime(2024, 11, 3, 1, 10, tzinfo=NY))
    assert run.astimezone(UTC) == utc(2024, 11, 3, 5, 30)


def test_sydney_both_transitions():
    rule = DailyRule(time(2, 30), "Australia/Sydney")
    gap = rule.next_run(utc(2024, 10, 5, 10, 0))  # AEDT starts 2024-10-06 02:00
    assert gap.astimezone(UTC) == utc(2024, 10, 5, 16, 30)
    assert (gap.hour, gap.minute, gap.utcoffset()) == (3, 30, timedelta(hours=11))
    first = rule.next_run(utc(2024, 4, 6, 12, 0))  # AEDT ends 2024-04-07 03:00
    assert first.astimezone(UTC) == utc(2024, 4, 6, 15, 30)
    nxt = rule.next_run(utc(2024, 4, 6, 15, 45))
    assert nxt.astimezone(UTC) == utc(2024, 4, 7, 16, 30)  # Apr 8 02:30 AEST


def test_upcoming_across_spring_forward():
    rule = parse_rule("daily 02:30 America/New_York")
    runs = upcoming(rule, utc(2024, 3, 8, 12, 0), 4)
    assert [r.astimezone(UTC) for r in runs] == [
        utc(2024, 3, 9, 7, 30), utc(2024, 3, 10, 7, 30),
        utc(2024, 3, 11, 6, 30), utc(2024, 3, 12, 6, 30)]


def test_runs_between_with_end_in_rule_zone_during_repeated_hour():
    rule = parse_rule("daily 01:30 America/New_York")
    start = datetime(2024, 11, 3, 0, 0, tzinfo=NY)  # 04:00 UTC
    end = datetime(2024, 11, 3, 1, 20, fold=1, tzinfo=NY)  # 06:20 UTC
    runs = runs_between(rule, start, end)
    assert [r.astimezone(UTC) for r in runs] == [utc(2024, 11, 3, 5, 30)]


def test_runs_between_week_across_fall_back():
    rule = parse_rule("daily 01:30 America/New_York")
    start = datetime(2024, 11, 1, 12, 0, tzinfo=NY)
    end = datetime(2024, 11, 5, 12, 0, tzinfo=NY)
    got = [r.astimezone(UTC) for r in runs_between(rule, start, end)]
    assert got == [utc(2024, 11, 2, 5, 30), utc(2024, 11, 3, 5, 30),
                   utc(2024, 11, 4, 6, 30), utc(2024, 11, 5, 6, 30)]
    assert runs_between(rule, end, start) == []


def test_strictly_after_and_foreign_zone():
    rule = DailyRule(time(9, 0), "UTC")
    assert rule.next_run(utc(2024, 5, 1, 9, 0)) == utc(2024, 5, 2, 9, 0)
    tokyo = datetime(2024, 5, 1, 17, 59, tzinfo=ZoneInfo("Asia/Tokyo"))  # 08:59 UTC
    assert rule.next_run(tokyo) == utc(2024, 5, 1, 9, 0)
    with pytest.raises(ValueError):
        rule.next_run(datetime(2024, 5, 1))
