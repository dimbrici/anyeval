from datetime import datetime


def upcoming(rule, after: datetime, count: int) -> list:
    """The next `count` runs after `after`."""
    runs = []
    cur = after
    for _ in range(count):
        cur = rule.next_run(cur)
        runs.append(cur)
    return runs


def runs_between(rule, start: datetime, end: datetime) -> list:
    """All runs r with start < r <= end."""
    runs = []
    cur = start
    while True:
        nxt = rule.next_run(cur)
        if nxt > end:
            return runs
        runs.append(nxt)
        cur = nxt
