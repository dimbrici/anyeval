"""A grading sheet for checking the design judge against a person.

    python -m anyeval.judge_sheet SHEET_DIR TASKS JOBS_DIR JUDGEMENTS.json [JUDGEMENTS.json ...] [--seed N]

Builds, in SHEET_DIR:

    README.md        how to fill the sheet
    examples/NN.md   one anonymised example per judged solution: the task, the code the judge saw,
                     and the ten questions. No task, trial or model names, in shuffled order.
    answers.csv      one row per example, one column per question, empty: fill with yes / no / na
    compare.py       prints how often your answers match the judge's (stdlib only)
    .judge-key/DO-NOT-OPEN-UNTIL-GRADED.json   the judge's answers, and which solution each example is

JUDGEMENTS.json files are the `--out` files of `anyeval.design_judge`. JOBS_DIR is the folder that
holds the job folders they came from (a judgement names a trial, found as JOBS_DIR/<job>/<trial>).
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
from typing import Sequence

from anyeval.design_judge import Rubric, build_case, find_rubric
from anyeval.quality import find_task

README = """# Grading sheet

You answer the same ten design questions a model answered, then compare.

1. Open `examples/01.md` to `examples/{n}.md`. Each has a task, the changed code (line numbers in front, `+` marks new or
   changed lines) and ten questions.
2. In `answers.csv`, fill one row per example, one column per question, with `yes`, `no` or `na` (not applicable).
   Answer from the code shown, like the judge did.
3. Only when all rows are filled, run `python3 compare.py`. It reads the judge's answers from `.judge-key/` and prints
   how often you agree, per question and overall, and the questions where you differ.

Do not open `.judge-key/` before you finish: it holds the judge's answers.
"""

COMPARE_SCRIPT = '''"""Compare answers.csv with the judge's answers: python3 compare.py"""
import csv, json, sys
from pathlib import Path

here = Path(__file__).resolve().parent
key = json.loads((here / ".judge-key" / "DO-NOT-OPEN-UNTIL-GRADED.json").read_text())
norm = {"yes": "yes", "no": "no", "na": "na", "not-applicable": "na", "n/a": "na"}
mine = {}
with open(here / "answers.csv", newline="") as f:
    for row in csv.DictReader(f):
        mine[row["example"]] = {int(k[1:]): norm.get(v.strip().lower(), "") for k, v in row.items() if k.startswith("q")}
per_q = {q: [0, 0] for q in range(1, 11)}
diffs = []
for ex in key["examples"]:
    judged = {a["q"]: a for a in ex["answers"]}
    for q in judged:
        theirs = norm.get(judged[q]["answer"], "")
        ours = mine.get(ex["id"], {}).get(q, "")
        if not ours:
            continue
        per_q[q][1] += 1
        if ours == theirs:
            per_q[q][0] += 1
        else:
            diffs.append((ex["id"], q, ours, theirs, judged[q]["cite"], judged[q]["why"]))
total = sum(b for _, b in per_q.values())
if not total:
    sys.exit("answers.csv has no answers yet")
print("question | agree | of | rate")
for q, (a, b) in per_q.items():
    print(f"Q{q:<7} | {a:>5} | {b:>2} | " + (f"{a / b:.0%}" if b else "-"))
print(f"overall  | {sum(a for a, _ in per_q.values()):>5} | {total:>2} | {sum(a for a, _ in per_q.values()) / total:.0%}")
print("\\nwhere you differ (example, question, you, judge, judge's citation and reason):")
for ex_id, q, ours, theirs, cite, why in diffs:
    print(f"  {ex_id} Q{q}: you {ours}, judge {theirs} ({cite}) {why}")
'''


def example_text(number: str, case, rubric: Rubric) -> str:
    code = "\n\n".join(f"### {path}\n```\n{text}\n```" for path, text in case.files.items())
    questions = "\n".join(f"{i}. {rubric.questions[i]}" for i in rubric.asked)
    return f"# Example {number}\n\n## Task\n{case.instruction}\n\n## Changed files\n{code}\n\n## Questions\nAnswer in `answers.csv` with yes, no or na.\n\n{questions}\n"


def make_sheet(out: Path, tasks: Path, jobs: Path, judgement_files: Sequence[Path], seed: int = 1, rubric: Rubric | None = None) -> int:
    rubric = rubric or find_rubric(tasks)
    items = []
    for f in judgement_files:
        for j in json.loads(Path(f).read_text()):
            if j["answers"]:
                items.append((Path(f).stem, j))
    random.Random(seed).shuffle(items)
    (out / "examples").mkdir(parents=True, exist_ok=True)
    (out / ".judge-key").mkdir(exist_ok=True)
    key = []
    rows = []
    for index, (job, j) in enumerate(items, 1):
        number = f"{index:02d}"
        task = find_task(tasks, j["task"])
        case = build_case(task, jobs / job / j["trial"] / "artifacts" / "app")
        (out / "examples" / f"{number}.md").write_text(example_text(number, case, rubric))
        key.append({"id": number, "job": job, "trial": j["trial"], "task": j["task"], "score": j["score"], "answers": j["answers"]})
        rows.append(number)
    header = ["example"] + [f"q{i}" for i in sorted(rubric.questions)]
    (out / "answers.csv").write_text("\n".join([",".join(header)] + [",".join([n] + [""] * len(rubric.questions)) for n in rows]) + "\n")
    (out / "README.md").write_text(README.format(n=f"{len(rows):02d}"))
    (out / "compare.py").write_text(COMPARE_SCRIPT)
    (out / ".judge-key" / "DO-NOT-OPEN-UNTIL-GRADED.json").write_text(json.dumps({"examples": key}, indent=2))
    return len(rows)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="anyeval.judge_sheet", description="Build a blind grading sheet from design-judge outputs.")
    parser.add_argument("sheet", type=Path)
    parser.add_argument("tasks", type=Path)
    parser.add_argument("jobs", type=Path, help="folder holding the job folders named like the judgement files")
    parser.add_argument("judgements", type=Path, nargs="+", help="design_judge --out files, named <job>.json")
    parser.add_argument("--questions", type=Path, help="the judge questions file (default: judge.json beside the tasks folder)")
    parser.add_argument("--seed", type=int, default=1, help="shuffle seed (default: %(default)s)")
    args = parser.parse_args(argv)
    print(f"{make_sheet(args.sheet, args.tasks, args.jobs, args.judgements, args.seed, find_rubric(args.tasks, args.questions))} examples written to {args.sheet}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
