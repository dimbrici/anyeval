# sched

Compute run times for "daily at HH:MM in zone Z" schedules.

- `sched.localtime`  turn a local date + wall time into an aware datetime
- `sched.rules`      `DailyRule`, `parse_rule`
- `sched.planner`    `upcoming`, `runs_between`
- `sched.describe`   human formatting
