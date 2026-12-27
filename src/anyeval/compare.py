"""Compare arms: one Harbor job folder per arm (plain pi, bm, bm with gates, ...).

    python -m anyeval.compare jobs/plain jobs/bm jobs/bm-gates [--json]

Each trial gets its verdict (anyeval.verdict). The pass rate counts only graded
trials (pass and fail): a trial that never ran or couldn't be graded says nothing
about the arm's work, so it is counted on its own instead of as a failure.

A trial's cost and tokens are pi-meter's run total: the sum of the totals files that every
session of the run (orchestrator and workers) left in agent/spans/. A measure is taken
from those files only when every file is readable and holds a finite number. A broken or
incomplete totals file is never skipped, since a partial sum would look like a full one:
the trial falls back to Harbor's usage in result.json, which covers the main session only,
and the arm table counts it in that measure's incomplete count. A trial with no totals
file is not counted as incomplete. A session that left no totals file at all cannot be
detected.

A verifier can record more than the reward: further keys in Harbor's rewards, and
files holding one number beside reward.txt (verifier/<name>.txt). Each is shown per
trial as it is; an arm counts it as passed at 1 or more, over its graded trials.
"""

from __future__ import annotations

import argparse
import json
import math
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
    cost_source: str | None  # "run-totals" (all sessions) or "result" (main session only)
    token_source: str | None  # same sources as cost_source, for input and output tokens
    cost_incomplete: bool  # totals files exist but cost is broken or lacks a number
    token_incomplete: bool  # totals files exist but tokens are broken or lack a number
    scores: dict[str, float] = field(default_factory=dict)  # every named score but the reward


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
    scores: dict[str, str] = field(default_factory=dict)  # score -> "passes/scored"


@dataclass(frozen=True)
class Comparison:
    arms: list[ArmSummary]
    by_task: dict[str, dict[str, str]]  # task -> arm -> "passes/graded"
    scores_by_task: dict[str, dict[str, dict[str, str]]] = field(default_factory=dict)  # score -> task -> arm


def trial_dirs(job_dir: Path) -> list[Path]:
    return sorted(p for p in Path(job_dir).iterdir() if p.is_dir() and (p / "result.json").exists())


def read_row(trial_dir: Path) -> TrialRow:
    record = judge_trial(trial_dir)
    result = json.loads((trial_dir / "result.json").read_text())
    usage = result.get("agent_result") or {}
    cost, input_tokens, output_tokens, has_totals = _run_totals(trial_dir)
    cost_incomplete = has_totals and cost is None
    token_incomplete = has_totals and (input_tokens is None or output_tokens is None)
    cost_source = "run-totals"
    if cost is None:
        cost = usage.get("cost_usd")
        cost_source = None if cost is None else "result"
    token_source = "run-totals"
    if input_tokens is None or output_tokens is None:
        input_tokens = usage.get("n_input_tokens")
        output_tokens = usage.get("n_output_tokens")
        token_source = None if input_tokens is None and output_tokens is None else "result"
    return TrialRow(
        trial=trial_dir.name,
        task=result.get("task_name") or "",
        verdict=record.verdict,
        reason=record.reason,
        reward=record.reward,
        agent_seconds=_seconds(result.get("agent_execution")),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_usd=cost,
        cost_source=cost_source,
        token_source=token_source,
        cost_incomplete=cost_incomplete,
        token_incomplete=token_incomplete,
        scores=_scores(trial_dir, result),
    )


def _scores(trial_dir: Path, result: dict[str, Any]) -> dict[str, float]:
    found: dict[str, float] = {}
    for path in (trial_dir / "verifier").glob("*.txt"):
        try:
            found[path.stem] = float(path.read_text())
        except (OSError, ValueError):
            continue  # test output and notes are not scores
    found.update((result.get("verifier_result") or {}).get("rewards") or {})
    found.pop("reward", None)
    return dict(sorted(found.items()))


def _score_tally(rows: list[TrialRow], name: str) -> str:
    """"passes/scored" over the graded trials that have this score, or "n/a"."""
    values = [r.scores[name] for r in rows if name in r.scores and r.verdict in ("pass", "fail")]
    return f"{sum(v >= 1 for v in values)}/{len(values)}" if values else "n/a"


def _score_names(rows: list[TrialRow]) -> list[str]:
    return sorted({name for r in rows for name in r.scores})


def _run_totals(trial_dir: Path) -> tuple[float | None, int | None, int | None, bool]:
    """Cost and tokens over every session's totals file, with whether any file exists.

    Every *.totals.json file must be readable and hold a finite number: one broken or
    incomplete file makes the measure None, never a partial sum that would look like a
    full number.
    """
    paths = sorted((trial_dir / "agent" / "spans").glob("*.totals.json"))
    costs: list[float] = []
    input_tokens = 0
    output_tokens = 0
    cost_complete = tokens_complete = bool(paths)
    for path in paths:
        try:
            record = json.loads(path.read_text())
        except (OSError, ValueError):
            record = None
        if not isinstance(record, dict):
            cost_complete = tokens_complete = False
            continue
        file_cost = _number(record.get("cost_usd"))
        file_input = _number(record.get("input_tokens"))
        file_output = _number(record.get("output_tokens"))
        if file_cost is None:
            cost_complete = False
        else:
            costs.append(file_cost)
        if file_input is None or file_output is None:
            tokens_complete = False
        else:
            input_tokens += int(file_input)
            output_tokens += int(file_output)
    return (
        math.fsum(costs) if cost_complete else None,
        input_tokens if tokens_complete else None,
        output_tokens if tokens_complete else None,
        bool(paths),
    )


def _number(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
        if math.isfinite(number):
            return number
    return None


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
        scores={name: _score_tally(rows, name) for name in _score_names(rows)},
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
    return Comparison(arms, by_task, _scores_by_task(arms, list(by_task)))


def _scores_by_task(arms: list[ArmSummary], tasks: list[str]) -> dict[str, dict[str, dict[str, str]]]:
    return {
        name: {
            task: {arm.name: _score_tally([r for r in arm.trials_detail if r.task == task], name) for arm in arms}
            for task in tasks
        }
        for name in _score_names([r for arm in arms for r in arm.trials_detail])
    }


@dataclass(frozen=True)
class Table:
    """One result table, rendered the same way into Markdown and HTML."""

    title: str  # empty for the first table, which needs none
    header: list[str]
    rows: list[list[str]]
    note: str = ""


def tables(comparison: Comparison) -> list[Table]:
    names = [arm.name for arm in comparison.arms]
    found = [
        _arm_table(comparison.arms),
        Table(
            "Passes / graded trials, per task:",
            ["task", *names],
            [[task, *(cells[n] for n in names)] for task, cells in comparison.by_task.items()],
        ),
    ]
    return found + _score_tables(comparison, names)


def _arm_table(arms: list[ArmSummary]) -> Table:
    header = ["arm", "trials", "pass", "fail", "not-run", "not-graded", "pass rate", "median agent s",
              "tokens in/out", "tokens from run totals", "cost USD", "cost from run totals"]
    rows = []
    for arm in arms:
        costed = sum(r.cost_source == "run-totals" for r in arm.trials_detail)
        tokenised = sum(r.token_source == "run-totals" for r in arm.trials_detail)
        cost_incomplete = sum(r.cost_incomplete for r in arm.trials_detail)
        token_incomplete = sum(r.token_incomplete for r in arm.trials_detail)
        tokens_cell = f"{tokenised}/{arm.trials}"
        if token_incomplete:
            tokens_cell += f", {token_incomplete} incomplete"
        cost_cell = f"{costed}/{arm.trials}"
        if cost_incomplete:
            cost_cell += f", {cost_incomplete} incomplete"
        rows.append([
            arm.name, str(arm.trials), *(str(arm.counts[v]) for v in VERDICTS), _pct(arm.pass_rate),
            _num(arm.median_agent_seconds), f"{arm.input_tokens}/{arm.output_tokens}",
            tokens_cell, _num(arm.cost_usd, 4), cost_cell,
        ])
    note = ("Cost and tokens cover all sessions where they come from run totals. A trial whose "
            "totals files are broken or incomplete falls back to result.json, which covers the "
            "main session only, and adds to the incomplete count of the matching cell. A trial "
            "with no totals file is not counted as incomplete.")
    return Table("", header, rows, note)


def _score_tables(comparison: Comparison, names: list[str]) -> list[Table]:
    scores = list(comparison.scores_by_task)
    if not scores:
        return []
    return [
        Table(
            "Extra scores, passes (1 or more) / graded trials that have the score:",
            ["arm", *scores],
            [[arm.name, *(arm.scores.get(s, "n/a") for s in scores)] for arm in comparison.arms],
        ),
        Table(
            "Extra scores, per task:",
            ["score", "task", *names],
            [[score, task, *(cells[n] for n in names)]
             for score, by_task in comparison.scores_by_task.items()
             for task, cells in by_task.items()],
        ),
    ]


def render_markdown(comparison: Comparison) -> str:
    return "\n\n".join(_markdown(table) for table in tables(comparison))


def _markdown(table: Table) -> str:
    lines = [table.title, ""] if table.title else []
    lines += ["| " + " | ".join(table.header) + " |", "|" + "---|" * len(table.header)]
    lines += ["| " + " | ".join(row) + " |" for row in table.rows]
    if table.note:
        lines += ["", table.note]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="anyeval.compare", description="Compare Harbor job folders, one per arm.")
    parser.add_argument("jobs", nargs="+", type=Path, help="one Harbor job folder per arm")
    parser.add_argument("--json", action="store_true", help="print JSON instead of Markdown tables")
    parser.add_argument("--html", type=Path, metavar="OUT", help="also write one HTML page with charts and tables")
    args = parser.parse_args(argv)
    for job_dir in args.jobs:
        if not job_dir.is_dir() or not trial_dirs(job_dir):
            print(f"anyeval: {job_dir} holds no trials (no */result.json)", file=sys.stderr)
            return 2
    comparison = compare_arms(args.jobs)
    if args.html:
        from anyeval.report_html import render_html  # imports this module's tables

        args.html.write_text(render_html(comparison), encoding="utf-8")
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
