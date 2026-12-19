"""Compare arms: one Harbor job folder per arm (plain pi, bm, bm with gates, ...).

    python -m anyeval.compare jobs/plain jobs/bm jobs/bm-gates [--json]

Each trial gets its verdict (anyeval.verdict). The pass rate counts only graded
trials (pass and fail): a trial that never ran or couldn't be graded says nothing
about the arm's work, so it is counted on its own instead of as a failure.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

from anyeval.verdict import VERDICTS, judge_trial


@dataclass(frozen=True)
class TrialRow:
    trial: str
    task: str
    verdict: str
    reason: str
    reward: float | None
    agent_seconds: float | None
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None


@dataclass(frozen=True)
class ArmSummary:
    name: str
    trials: int
    counts: dict[str, int]
    pass_rate: float | None
    median_agent_seconds: float | None
    input_tokens: int
    output_tokens: int
    cost_usd: float | None
    trials_detail: list[TrialRow] = field(default_factory=list)


@dataclass(frozen=True)
class Comparison:
    arms: list[ArmSummary]
    by_task: dict[str, dict[str, str]]  # task -> arm -> "passes/graded"


def trial_dirs(job_dir: Path) -> list[Path]:
    return sorted(p for p in Path(job_dir).iterdir() if p.is_dir() and (p / "result.json").exists())


def read_row(trial_dir: Path) -> TrialRow:
    record = judge_trial(trial_dir)
    result = json.loads((trial_dir / "result.json").read_text())
    usage = result.get("agent_result") or {}
    return TrialRow(
        trial=trial_dir.name,
        task=result.get("task_name") or "",
        verdict=record.verdict,
        reason=record.reason,
        reward=record.reward,
        agent_seconds=_seconds(result.get("agent_execution")),
        input_tokens=usage.get("n_input_tokens"),
        output_tokens=usage.get("n_output_tokens"),
        cost_usd=usage.get("cost_usd"),
    )


def summarize_arm(job_dir: Path) -> ArmSummary:
    rows = [read_row(t) for t in trial_dirs(job_dir)]
    counts = {v: sum(r.verdict == v for r in rows) for v in VERDICTS}
    graded = counts["pass"] + counts["fail"]
    seconds = [r.agent_seconds for r in rows if r.agent_seconds is not None]
    costs = [r.cost_usd for r in rows if r.cost_usd is not None]
    return ArmSummary(
        name=Path(job_dir).name,
        trials=len(rows),
        counts=counts,
        pass_rate=counts["pass"] / graded if graded else None,
        median_agent_seconds=statistics.median(seconds) if seconds else None,
        input_tokens=sum(r.input_tokens or 0 for r in rows),
        output_tokens=sum(r.output_tokens or 0 for r in rows),
        cost_usd=sum(costs) if costs else None,
        trials_detail=rows,
    )


def compare_arms(job_dirs: Sequence[Path]) -> Comparison:
    arms = [summarize_arm(Path(d)) for d in job_dirs]
    by_task: dict[str, dict[str, str]] = {}
    for task in sorted({r.task for arm in arms for r in arm.trials_detail}):
        by_task[task] = {}
        for arm in arms:
            rows = [r for r in arm.trials_detail if r.task == task]
            passed = sum(r.verdict == "pass" for r in rows)
            graded = sum(r.verdict in ("pass", "fail") for r in rows)
            by_task[task][arm.name] = f"{passed}/{graded}" if rows else "-"
    return Comparison(arms, by_task)


def render_markdown(comparison: Comparison) -> str:
    lines = [
        "| arm | trials | pass | fail | not-run | not-graded | pass rate | median agent s | tokens in/out | cost USD |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for arm in comparison.arms:
        c = arm.counts
        lines.append(
            f"| {arm.name} | {arm.trials} | {c['pass']} | {c['fail']} | {c['not-run']} | {c['not-graded']} | "
            f"{_pct(arm.pass_rate)} | {_num(arm.median_agent_seconds)} | {arm.input_tokens}/{arm.output_tokens} | "
            f"{_num(arm.cost_usd, 4)} |"
        )
    names = [arm.name for arm in comparison.arms]
    lines += ["", "Passes / graded trials, per task:", "", "| task | " + " | ".join(names) + " |",
              "|---|" + "---|" * len(names)]
    for task, cells in comparison.by_task.items():
        lines.append(f"| {task} | " + " | ".join(cells[n] for n in names) + " |")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="anyeval.compare", description="Compare Harbor job folders, one per arm.")
    parser.add_argument("jobs", nargs="+", type=Path, help="one Harbor job folder per arm")
    parser.add_argument("--json", action="store_true", help="print JSON instead of Markdown tables")
    args = parser.parse_args(argv)
    for job_dir in args.jobs:
        if not job_dir.is_dir() or not trial_dirs(job_dir):
            print(f"anyeval: {job_dir} holds no trials (no */result.json)", file=sys.stderr)
            return 2
    comparison = compare_arms(args.jobs)
    print(json.dumps(asdict(comparison), indent=2) if args.json else render_markdown(comparison))
    return 0


def _seconds(timing: Any) -> float | None:
    if not timing or not timing.get("started_at") or not timing.get("finished_at"):
        return None
    start, end = (datetime.fromisoformat(timing[k].replace("Z", "+00:00")) for k in ("started_at", "finished_at"))
    return (end - start).total_seconds()


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{value:.0%}"


def _num(value: float | None, digits: int = 1) -> str:
    return "-" if value is None else f"{value:.{digits}f}"


if __name__ == "__main__":
    sys.exit(main())
