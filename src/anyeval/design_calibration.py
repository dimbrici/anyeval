"""Check the design judge on solutions with one planted flaw, no job folder needed.

    python -m anyeval.design_calibration TASKS --models A,B [--questions FILE] [--repeats 3] [--budget 0.5] [--out FILE] [--dry-run]

For each medium or hard task with `quality/design/*.patch`, the reference (environment/repo with
solution/overlay on top) is the clean copy, and the reference with one patch applied is a patched
copy. `q<N>-*.patch` plants a flaw for question N; `x-*.patch` plants one the numbered questions do not
name (its `.md` says what a good finding looks like). Every copy is judged by every model, repeated.

Per question N, for the judge: a catch is a patched copy that answers "no" to question N; a false
alarm is the clean copy of the same task answering "no" to N; steadiness is how often a (copy,
question) pair gets different answers across the repeats. Answers with a bad citation count
as no answer. A catch is counted twice: by "any no", and by "right place", where the citation (or a path:line in
the reason) must point at a line the patch changed, give or take two lines. Patches for a question that is no longer
asked (the `dropped` list of the questions file) are skipped. For the open question, a false alarm is a clean copy with a valid finding; whether a
finding on an `x-*` copy matches its `.md` is left to a person (the report lists them).

Run it again on the same --out to redo only the calls that failed. Calls run one repeat at a time, many at once, so a stop on the budget leaves whole repeats. Every call is
appended to `--out` (JSON lines) as it finishes. Code is only read, never run.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import shutil
import tempfile
from collections import defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import asdict
from pathlib import Path
from typing import Iterator, Sequence

from anyeval.design_judge import CITE, DEFAULT_PRICE, PRICES, Case, Chat, Judgement, Rubric, build_case, find_rubric, http_chat, judge_case, prompt
from anyeval.quality import apply_patch, build_reference, find_task

PATCH = re.compile(r"^(q(?P<q>\d+)|x)-.+\.patch$")


def trees(tasks: Path, pattern: str, work: Path, patches_like: str = "", dropped: tuple[int, ...] = ()) -> Iterator[tuple[str, str, int | None, Path, Path]]:
    """(task, copy name, question number or None, copy tree, clean tree): the clean copy first, then each patched copy."""
    rx = re.compile(pattern)
    for task in sorted(p for p in Path(tasks).iterdir() if (p / "quality" / "design").is_dir() and rx.search(p.name)):
        patches = sorted(f for f in (task / "quality" / "design").glob("*.patch") if PATCH.match(f.name) and re.search(patches_like, f.name))
        if not patches:
            continue
        clean = build_reference(task, work / task.name / "clean")
        yield task.name, "clean", None, clean, clean
        for patch in patches:
            tree = work / task.name / patch.stem
            number = int(PATCH.match(patch.name)["q"]) if PATCH.match(patch.name)["q"] else None
            if number in dropped:  # its question is no longer asked
                continue
            shutil.copytree(clean, tree, symlinks=True)
            if not apply_patch(tree, patch):
                raise SystemExit(f"{task.name}: {patch.name} does not apply to the reference")
            yield task.name, patch.stem, number, tree, clean


def copies(tasks: Path, pattern: str | None = None, work: Path | None = None, patches_like: str = "", rubric: Rubric | None = None) -> Iterator[tuple[str, str, int | None, Case]]:
    """(task, copy name, question number or None, case): the clean copy first, then each patched copy."""
    work = work or Path(tempfile.mkdtemp(prefix="calibration-"))
    rubric = rubric or find_rubric(tasks)
    for name, copy, number, tree, _ in trees(tasks, pattern or rubric.pattern, work, patches_like, rubric.dropped):
        case = build_case(find_task(tasks, name), tree)
        if case is not None:
            yield name, copy, number, case


def planted(tasks: Path, pattern: str | None = None, work: Path | None = None, patches_like: str = "", rubric: Rubric | None = None) -> dict[tuple[str, str], dict[str, set[int]]]:
    """For each patched copy, the lines of each file the patch changed, numbered as the judge sees them (in the patched file).

    A deleted block counts as the line before it and the line after it. No model is called.
    """
    work = work or Path(tempfile.mkdtemp(prefix="calibration-"))
    rubric = rubric or find_rubric(tasks)
    out: dict[tuple[str, str], dict[str, set[int]]] = {}
    for name, copy, number, tree, clean in trees(tasks, pattern or rubric.pattern, work, patches_like, rubric.dropped):
        if tree == clean:
            continue
        changed: dict[str, set[int]] = {}
        for path in sorted(tree.rglob("*.py")):
            rel = path.relative_to(tree).as_posix()
            was = (clean / rel).read_text(errors="replace").splitlines() if (clean / rel).exists() else []
            now = path.read_text(errors="replace").splitlines()
            for tag, _, _, j1, j2 in difflib.SequenceMatcher(None, was, now, autojunk=False).get_opcodes():
                if tag in ("replace", "insert"):
                    changed.setdefault(rel, set()).update(range(j1 + 1, j2 + 1))
                elif tag == "delete":
                    changed.setdefault(rel, set()).update({j1, j1 + 1})
        out[(name, copy)] = {rel: {n for n in lines if n >= 1} for rel, lines in changed.items()}
    return out


def finished(record: dict) -> bool:
    """A call that came back with a usable reply: no error, and at least one answer that is not 'no answer'."""
    return not record["note"] and any(a["problem"] != "no answer" for a in record["answers"])


def safely(case: Case, name: str, chat: Chat, model: str, rubric: Rubric) -> Judgement:
    """One judgement; a call that fails for good is recorded with its error, so the rest of the run goes on."""
    try:
        return judge_case(case, name, chat, model, PRICES.get(model, DEFAULT_PRICE), rubric)
    except Exception as err:  # noqa: BLE001 - any failure of one call must not end the run
        return Judgement(name, case.task, model, note=f"call failed: {err}"[:300])


def run(tasks: Path, models: dict[str, int], budget: float, chat: Chat, sink: Path | None = None, pattern: str | None = None, workers: int = 6, patches_like: str = "", rubric: Rubric | None = None) -> list[dict]:
    """Judge every copy, repeat by repeat; `models` maps a model id to how many repeats it gets.

    Up to `workers` calls are in flight. Before each new call the budget is checked against the average cost
    of the calls so far, counting those in flight; a stop leaves out the repeat it interrupted, so every repeat returned is whole.
    """
    work = Path(tempfile.mkdtemp(prefix="calibration-"))
    try:
        rubric = rubric or find_rubric(tasks)
        cases = list(copies(tasks, pattern, work, patches_like, rubric))
        records: list[dict] = []
        if sink and sink.exists():  # resume: keep what an earlier run finished, redo what failed
            earlier = [json.loads(line) for line in sink.read_text().splitlines() if line.strip()]
            records = [r for r in earlier if finished(r) and r["model"] in models]
            spent = sum(r["cost_usd"] or 0 for r in earlier)  # failed calls were billed too; the file keeps them
        else:
            spent = 0.0
        seen = {(r["repeat"], r["task"], r["copy"], r["model"]) for r in records}
        for repeat in range(1, max(models.values()) + 1):
            jobs = [(task, name, number, case, model) for task, name, number, case in cases for model in models if repeat <= models[model] and (repeat, task, name, model) not in seen]
            stopped = False
            with ThreadPoolExecutor(workers) as pool:
                pending: dict = {}
                queue = list(reversed(jobs))
                while queue or pending:
                    average = sum(r["cost_usd"] or 0 for r in records) / len(records) if records else 0.0
                    while queue and len(pending) < workers and not stopped:
                        if spent + average * (len(pending) + 1) > budget:
                            stopped = True
                            break
                        job = queue.pop()
                        pending[pool.submit(safely, job[3], job[1], chat, job[4], rubric)] = job
                    if not pending:
                        break
                    done, _ = wait(pending, return_when=FIRST_COMPLETED)
                    for future in done:
                        task, name, number, _, model = pending.pop(future)
                        j = future.result()
                        spent += j.cost_usd or 0.0
                        records.append({"repeat": repeat, "task": task, "copy": name, "question": number, "model": model, **asdict(j)})
                        if sink:
                            with sink.open("a") as f:
                                f.write(json.dumps(records[-1]) + "\n")
                    if stopped and not queue:
                        break
            if stopped:
                return [r for r in records if r["repeat"] < repeat]  # only whole repeats are compared
        return records
    finally:
        shutil.rmtree(work, ignore_errors=True)


def said(record: dict, q: int) -> str:
    """The answer to question q, or '' when it is missing or its citation is not valid."""
    for a in record["answers"]:
        if a["q"] == q and a["valid"]:
            return a["answer"]
    return ""


SLACK = 2  # a cited line this close to a planted line still points at the plant
REF = re.compile(r"(?P<ref>[\w./-]+\.py:\d+(?:-\d+)?)")


def on_target(answer: dict, lines: dict[str, set[int]]) -> bool:
    """Does the answer's citation, or a path:line named in its reason, point at the lines the patch changed?"""
    refs = [answer["cite"]] + REF.findall(answer["why"])
    for ref in refs:
        m = CITE.match(ref.strip().replace("`", ""))
        if not m:
            continue
        path, first, last = m["path"].lstrip("./"), int(m["a"]), int(m["b"] or m["a"])
        for planted_path, nums in lines.items():
            if planted_path == path or planted_path.rsplit("/", 1)[-1] == path.rsplit("/", 1)[-1]:
                if any(first - SLACK <= n <= last + SLACK for n in nums):
                    return True
    return False


def right_place(record: dict, q: int, where: dict[str, set[int]]) -> bool:
    """A 'no' to question q whose citation or reason points at the planted change."""
    return any(a["q"] == q and a["valid"] and a["answer"] == "no" and on_target(a, where) for a in record["answers"])


def summarise(records: Sequence[dict], where: dict | None = None, rubric: Rubric | None = None) -> dict:
    """`where` maps (task, copy) to the planted lines (see `planted`); with it, catches are also counted by the stricter rule."""
    failed = sum(not finished(r) for r in records)
    records = [r for r in records if finished(r)]
    asked = rubric.asked if rubric else tuple(sorted({a["q"] for r in records for a in r["answers"]}))
    out: dict = {"failed_calls": failed, "models": {}, "disagreements": 0, "compared": 0, "repeats": len({r["repeat"] for r in records}), "texts": dict(rubric.questions) if rubric else {}}
    by_model = defaultdict(list)
    for r in records:
        by_model[r["model"]].append(r)
    majority: dict[tuple, str] = {}
    for model, rows in by_model.items():
        clean = {(r["task"], r["repeat"]): r for r in rows if r["copy"] == "clean"}
        per_q = {q: {"catches": 0, "right": 0, "patched": 0, "false_alarms": 0, "clean": 0, "flips": 0, "pairs": 0} for q in asked}
        open_stats = {"false_alarms": 0, "clean": 0, "x_findings": [], "x_copies": 0}
        groups = defaultdict(list)
        for r in rows:
            groups[(r["task"], r["copy"])].append(r)
            if r["copy"] == "clean":
                open_stats["clean"] += 1
                open_stats["false_alarms"] += bool(r["open"]["finding"]) and _raised(r)
            elif r["question"] is None:
                open_stats["x_copies"] += 1
                if _raised(r):
                    open_stats["x_findings"].append({"task": r["task"], "copy": r["copy"], "repeat": r["repeat"], **r["open"]})
            elif r["question"] in per_q:  # records of a question that is no longer asked are left out
                q = r["question"]
                per_q[q]["patched"] += 1
                per_q[q]["catches"] += said(r, q) == "no"
                per_q[q]["right"] += bool(where) and right_place(r, q, where.get((r["task"], r["copy"]), {}))
                twin = clean.get((r["task"], r["repeat"]))  # the clean copy of the same task and repeat, when its call worked
                if twin:
                    per_q[q]["clean"] += 1
                    per_q[q]["false_alarms"] += said(twin, q) == "no"
        for (task, copy), group in groups.items():
            for q in asked:
                answers = [said(r, q) for r in group]
                if len(group) > 1:  # a copy judged once says nothing about steadiness
                    per_q[q]["pairs"] += 1
                    per_q[q]["flips"] += len(set(answers)) > 1
                top = max(set(answers), key=answers.count)
                majority[(model, task, copy, q)] = top
        out["models"][model] = {"questions": per_q, "open": open_stats, "cost_usd": round(sum(r["cost_usd"] or 0 for r in rows), 4), "calls": len(rows), "repeats": len({r["repeat"] for r in rows})}
    models = list(by_model)
    if len(models) == 2:
        a, b = models
        for key, val in majority.items():
            if key[0] == a and val in ("yes", "no") and majority.get((b,) + key[1:]) in ("yes", "no"):
                out["compared"] += 1
                out["disagreements"] += val != majority[(b,) + key[1:]]
    return out


def _raised(record: dict) -> bool:
    from anyeval.design_judge import Finding

    f = record["open"]
    return Finding(f["finding"], f["cite"], f["better"], f["valid"], f["problem"]).raised


def report(summary: dict) -> str:
    lines = [f"Repeats compared: {summary['repeats']}; calls with no usable reply (left out): {summary['failed_calls']}"]
    for model, data in summary["models"].items():
        lines += ["", f"### {model} ({data['calls']} calls, {data['repeats']} repeat(s), ${data['cost_usd']})", "| question | catches (any no) | catches (right place) | false alarms | flips |", "|---|---|---|---|---|"]
        for q, s in data["questions"].items():
            lines.append(f"| Q{q} {summary['texts'].get(q, '')[:48]} | {s['catches']}/{s['patched']} | {s['right']}/{s['patched']} | {s['false_alarms']}/{s['clean']} | " + (f"{s['flips']}/{s['pairs']}" if data["repeats"] > 1 else "n/a") + " |")
        o = data["open"]
        lines.append(f"\nOpen question: {o['false_alarms']}/{o['clean']} clean copies got a finding; {len(o['x_findings'])} findings on {o['x_copies']} x copies (match each to its .md by hand).")
    if summary["compared"]:
        lines.append(f"\nJudges disagree on {summary['disagreements']} of {summary['compared']} (copy, question) pairs, by majority answer.")
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None, chat: Chat | None = None) -> int:
    parser = argparse.ArgumentParser(prog="anyeval.design_calibration", description="Check the design judge on solutions with one planted design flaw.")
    parser.add_argument("tasks", type=Path)
    parser.add_argument("--models", default="", help="comma-separated judge model ids; `id=N` gives that model N repeats instead of --repeats")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--budget", type=float, default=0.5, help="stop before the total cost (USD) would pass this")
    parser.add_argument("--out", type=Path, help="append every call as a JSON line")
    parser.add_argument("--questions", type=Path, help="the judge questions file (default: judge.json beside the tasks folder)")
    parser.add_argument("--pattern", help="only tasks whose name matches (default: the pattern in the questions file)")
    parser.add_argument("--patches", default="", help="only patches whose file name matches, e.g. '^q(2|4)-'; clean copies of their tasks are kept")
    parser.add_argument("--report", type=Path, help="no calls: summarise a finished --out file")
    parser.add_argument("--dry-run", action="store_true", help="list the copies and the number of calls, call no model")
    args = parser.parse_args(argv)
    rubric = find_rubric(args.tasks, args.questions)
    if args.report:
        rows = [json.loads(line) for line in args.report.read_text().splitlines() if line.strip()]
        kept = {(r["repeat"], r["task"], r["copy"], r["model"]): r for r in rows if finished(r)}
        summary = summarise(list(kept.values()), planted(args.tasks, args.pattern, patches_like=args.patches, rubric=rubric), rubric)
        summary["failed_calls"] = len(rows) - len(kept)  # includes calls that were redone
        print(report(summary), end="")
        return 0
    models = {m.partition("=")[0]: int(m.partition("=")[2] or args.repeats) for m in args.models.split(",")}
    if args.dry_run:
        rows = list(copies(args.tasks, args.pattern, patches_like=args.patches, rubric=rubric))
        print(f"{len(rows)} copies, {sum(models.values())} judge-repeats = {len(rows) * sum(models.values())} calls")
        return 0
    records = run(args.tasks, models, args.budget, chat or http_chat, args.out, args.pattern, patches_like=args.patches, rubric=rubric)
    print(report(summarise(records, planted(args.tasks, args.pattern, patches_like=args.patches, rubric=rubric), rubric)), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
