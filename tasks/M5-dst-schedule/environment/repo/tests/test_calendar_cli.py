from datetime import date, datetime, timedelta, timezone

from sched.calendar import gaps, runs_per_local_day, summarize
from sched.cli import main
from sched.planner import upcoming
from sched.rules import parse_rule

UTC = timezone.utc


def test_gaps_and_counts_in_summer():
    rule = parse_rule("daily 09:00 Europe/Berlin")
    start = datetime(2024, 7, 1, tzinfo=UTC)
    runs = upcoming(rule, start, 3)
    assert gaps(runs) == [timedelta(days=1)] * 2
    counts = runs_per_local_day(rule, start, 3)
    assert counts[date(2024, 7, 1)] == 1 and sum(counts.values()) == 3
    assert summarize(rule, start, 3) == "3 runs over 3 days (3 distinct days)"


def test_cli(capsys):
    assert main(["daily 09:00 Europe/Berlin", "--after", "2024-07-01T00:00:00", "-n", "2"]) == 0
    assert capsys.readouterr().out.splitlines() == ["2024-07-01 09:00 CEST", "2024-07-02 09:00 CEST"]
    assert main(["weekly 09:00 UTC"]) == 2
