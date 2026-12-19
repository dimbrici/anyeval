# Fix daily schedules around DST transitions

`DailyRule("daily 02:30 America/New_York")` and friends misbehave around daylight-saving changes. Fix the schedule calculation (it spans `sched/localtime.py`, `sched/rules.py` and `sched/planner.py`) so it follows these rules. `rule.next_run(after)` returns the earliest run **strictly after the instant `after`**, as an aware datetime in the rule's zone; `after` may be in any zone, a naive one raises `ValueError`. Everything is about real instants: two datetimes denote the same moment whatever their tzinfo, `fold` included.

1. **Normal days:** the run is at the local wall time `at` on that date.
2. **Skipped time (spring forward):** if the wall time does not exist on that date (e.g. 02:30 on 2024-03-10 in America/New_York), the rule still runs exactly once that day, at the wall time shifted forward by the length of the gap: 03:30 EDT, which is 07:30 UTC. The returned datetime must itself show the valid local time (`.hour == 3`, offset -4h), not a non-existent 02:30.
3. **Repeated time (fall back):** if the wall time occurs twice (e.g. 01:30 on 2024-11-03 in America/New_York), the rule runs exactly once that day, at the **first** occurrence (EDT, 05:30 UTC). It must never return an instant that is not after `after`, even when `after` is inside the repeated hour (e.g. `after` = 06:10 UTC, which is 01:10 EST: the next run is the following day's 01:30 EST, 2024-11-04 06:30 UTC).
4. `sched.planner.upcoming(rule, after, count)` returns the next `count` runs, strictly increasing, one per local day.
5. `sched.planner.runs_between(rule, start, end)` returns every run `r` with `start < r <= end` comparing instants. `start` and `end` may be in the rule's own zone (comparison must not be confused by two datetimes sharing a tzinfo object).

Standard-library `zoneinfo` only; the public names and signatures (`DailyRule`, `parse_rule`, `upcoming`, `runs_between`, `resolve`) stay the same. Existing tests must still pass.
