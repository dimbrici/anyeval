import argparse
import sys
from datetime import datetime, timezone

from .describe import format_runs
from .planner import upcoming
from .rules import parse_rule


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="sched")
    p.add_argument("rule", help="e.g. 'daily 02:30 America/New_York'")
    p.add_argument("--after", help="ISO UTC timestamp, default now")
    p.add_argument("-n", type=int, default=5)
    args = p.parse_args(argv)
    try:
        rule = parse_rule(args.rule)
    except (ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    after = datetime.fromisoformat(args.after) if args.after else datetime.now(timezone.utc)
    if after.tzinfo is None:
        after = after.replace(tzinfo=timezone.utc)
    print(format_runs(upcoming(rule, after, args.n)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
