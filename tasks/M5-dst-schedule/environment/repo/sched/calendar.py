from collections import Counter
from datetime import datetime, timedelta, timezone

from .planner import runs_between


def runs_per_local_day(rule, start: datetime, days: int) -> Counter:
    """Count runs per local date (in the rule's zone) over `days` days after `start`."""
    end = start + timedelta(days=days)
    counts = Counter()
    for run in runs_between(rule, start, end):
        counts[run.date()] += 1
    return counts


def gaps(runs) -> list:
    """Elapsed time between consecutive runs, as timedeltas of real time."""
    utc = [r.astimezone(timezone.utc) for r in runs]
    return [b - a for a, b in zip(utc, utc[1:])]


def summarize(rule, start: datetime, days: int) -> str:
    counts = runs_per_local_day(rule, start, days)
    total = sum(counts.values())
    return f"{total} runs over {days} days ({len(counts)} distinct days)"
