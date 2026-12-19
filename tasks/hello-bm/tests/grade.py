"""Write the trial reward from pytest's CTRF report, never from pytest's exit code.

usage: grade.py <ctrf.json> <expected-test-count> <reward.txt>

Writes 1 when exactly the expected tests ran and all passed, 0 when they ran and any did not pass.
Writes nothing and exits 1 when the report is missing, unreadable, or counts a different number of
tests: Harbor then records no reward, which the verdict mapping reads as not-graded.
"""

import json
import sys
from pathlib import Path


def main(report_path: str, expected: str, reward_path: str) -> int:
    try:
        summary = json.loads(Path(report_path).read_text())["results"]["summary"]
    except (OSError, ValueError, KeyError) as exc:
        print(f"grade: no usable report at {report_path}: {exc}", file=sys.stderr)
        return 1
    if summary["tests"] != int(expected):
        print(f"grade: report counts {summary['tests']} tests, expected {expected}", file=sys.stderr)
        return 1
    Path(reward_path).write_text("1\n" if summary["passed"] == summary["tests"] else "0\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
