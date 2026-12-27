from datetime import datetime, time, timezone

import pytest

from sched.describe import format_run
from sched.planner import runs_between, upcoming
from sched.rules import DailyRule, parse_rule

UTC = timezone.utc


def test_next_run_simple():
    rule = parse_rule("daily 09:00 Europe/Berlin")
    run = rule.next_run(datetime(2024, 6, 1, 12, 0, tzinfo=UTC))
    assert run.astimezone(UTC) == datetime(2024, 6, 2, 7, 0, tzinfo=UTC)
    assert format_run(run) == "2024-06-02 09:00 CEST"


def test_naive_rejected():
    with pytest.raises(ValueError):
        DailyRule(time(9), "UTC").next_run(datetime(2024, 1, 1))


def test_upcoming_and_between():
    rule = DailyRule(time(6, 30), "Asia/Tokyo")
    start = datetime(2024, 1, 1, tzinfo=UTC)
    assert len(upcoming(rule, start, 3)) == 3
    assert len(runs_between(rule, start, datetime(2024, 1, 4, tzinfo=UTC))) == 3
