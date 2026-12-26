"""A model reads an agent's solution and answers design questions, citing the code.

    python -m anyeval.design_judge TASKS JOB [--questions FILE] [--model ID] [--trials a,b] [--out FILE] [--dry-run]

The questions come from the project under test: `judge.json` beside the tasks folder (`<project>/evals/judge.json`), or the
file named by `--questions`. It lists the numbered questions, which of them are `scored`, which are `dropped` (kept so the
numbers stay stable, but not asked), the task-name `pattern` to judge by default and, optionally, the
`context_question`: the one question the unchanged neighbouring files are shown for.

For each trial of a task that matches the pattern the judge gets the task
instruction and the agent's changed Python files, each line numbered and the added or changed
lines marked `+`, with the lines the agent removed listed after. Tests are left out. It answers
`yes`, `no` or `not-applicable` to each question with a `file:line` citation. The score is
yes / (yes + no) over the answers to the `scored` questions (the ones calibration showed are caught and steady; the rest are scored apart as `score_other`) whose citation points at a line that exists in the code it was
shown; answers with a missing or wrong citation are counted as invalid and reported, not scored.

The judge is blind: model, harness and trial names are scrubbed from what it reads. The agent's
code is only read as text. It is never imported or run.

The model is a different one from the model that wrote the solutions (default
`z-ai/glm-5.3-flash`, set with `--model`). It is called with `POST {base}/chat/completions`
(an OpenAI-compatible endpoint). The base comes from `COMMANDCODE_API_BASE` (default
`https://api.commandcode.ai/provider/v1`) and the key from `COMMANDCODE_API_KEY`; the key is never
printed or stored.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Sequence

from anyeval.complexity import python_files
from anyeval.quality import find_task

CONTEXT_LINES = 400  # at most this many lines of unchanged neighbouring files are shown, 120 from any one file
ANSWERS = ("yes", "no", "not-applicable")
DEFAULT_MODEL = "z-ai/glm-5.3-flash"
DEFAULT_BASE = "https://api.commandcode.ai/provider/v1"
DEFAULT_PRICE = {"input": 0.15, "output": 0.5, "cache_read": 0.03}  # USD per million tokens, glm-5.3-flash
PRICES = {  # USD per million tokens, from the commandcode provider's price list
    "z-ai/glm-5.3-flash": DEFAULT_PRICE,
    "Qwen/Qwen3.8-Flash": {"input": 0.16, "output": 0.47, "cache_read": 0.016},
    "tencent/hy4-flash": {"input": 0.07, "output": 0.281, "cache_read": 0.003},
    "google/gemini-3.1-flash-lite": {"input": 0.25, "output": 1.5, "cache_read": 0.03},
    "minimax/minimax-m3.1-flash": {"input": 0.15, "output": 0.6, "cache_read": 0.015},
}
OPEN_QUESTION = (
    "Besides the numbered questions: is there an anti-pattern, or a design decision that does not fit this task "
    "and this codebase? If so, name it, cite one line, and say the simpler or better-fitting choice."
)
TESTS_REQUEST = re.compile(r"^Also add pytest tests for your change under `agent_tests/`.*$", re.M)
SCRUB = re.compile(r"deepseek|qwen|\bglm[-\w.]*|claude|anthropic|openai|\bgpt[-\w.]*|commandcode|pi-meter|harbor|__[A-Za-z0-9]{7}\b", re.I)
MAX_FILE_LINES = 600

SYSTEM = (
    "You review code for design quality. You are given a task and the Python files a developer changed. "
    "Answer each numbered question with exactly one of: yes, no, not-applicable. Every yes or no must cite "
    "one line of the shown code as path:line (the numbers printed in front of the lines). "
    "Answer only from the code shown. Reply with JSON only: "
    '{"answers":[{"q":1,"answer":"yes|no|not-applicable","cite":"path:line","why":"one sentence"}, ...]} '
    "with one entry per question, in order. After the numbered questions there is one open question. Add its answer as "
    '"open":{"finding":"what is wrong, or none","cite":"path:line","better":"the simpler or better-fitting choice"} '
    'next to "answers"; when there is nothing to report, use {"finding":"none"}.'
)


@dataclass(frozen=True)
class Rubric:
    """The questions a project wants asked, read from its `judge.json`; the numbers stay as written."""

    questions: dict[int, str]
    scored: tuple[int, ...]  # the questions the calibration showed are caught and steady; the score counts only these
    dropped: tuple[int, ...]  # kept in the file so the numbers stay stable, but not asked
    pattern: str  # the task names to judge by default
    context_question: int | None = None  # the question that may use the neighbouring files; none when the file names none

    @property
    def asked(self) -> tuple[int, ...]:
        return tuple(q for q in sorted(self.questions) if q not in self.dropped)


def load_rubric(path: Path) -> Rubric:
    try:
        raw = json.loads(Path(path).read_text())
        questions = {int(q["number"]): str(q["text"]) for q in raw["questions"]}
        ctx = raw.get("context_question")
        rubric = Rubric(questions, tuple(raw["scored"]), tuple(raw["dropped"]), str(raw["pattern"]), None if ctx is None else int(ctx))
    except (OSError, ValueError, KeyError, TypeError) as err:
        raise SystemExit(f"{path}: not a usable judge file ({err!r}); it needs questions [{{number, text}}], scored, dropped and pattern")
    unknown = [q for q in rubric.scored + rubric.dropped if q not in questions]
    if unknown or set(rubric.scored) & set(rubric.dropped):
        raise SystemExit(f"{path}: scored and dropped must name questions in the file, and no question may be both (see {sorted(set(unknown))})")
    if rubric.context_question is not None and rubric.context_question not in questions:
        raise SystemExit(f"{path}: context_question {rubric.context_question} is not a question in the file")
    return rubric


def find_rubric(tasks: Path, questions: Path | None = None) -> Rubric:
    """The file named by `--questions`, else `judge.json` beside the tasks folder (`<project>/evals/judge.json`)."""
    path = Path(questions) if questions else Path(tasks).resolve().parent / "judge.json"
    if not path.is_file():
        raise SystemExit(f"no judge questions found at {path}: add a judge.json to the project's evals folder, or name a file with --questions")
    return load_rubric(path)


@dataclass(frozen=True)
class Case:
    task: str
    instruction: str
    files: dict[str, str]  # relative path -> text shown (numbered, marked), the judge's whole view of the code
    line_counts: dict[str, int]  # relative path -> number of lines in the agent's file
    context: dict[str, str] = field(default_factory=dict)  # unchanged files next to the changed ones, shown for one question only (the rubric's context_question)


@dataclass(frozen=True)
class Answer:
    q: int
    answer: str
    cite: str = ""
    why: str = ""
    valid: bool = True
    problem: str = ""


@dataclass(frozen=True)
class Finding:
    """The answer to the open question: an anti-pattern or a decision that does not fit, with a citation."""

    finding: str = "none"
    cite: str = ""
    better: str = ""
    valid: bool = True
    problem: str = ""

    @property
    def raised(self) -> bool:
        return self.valid and self.finding.strip().lower() not in ("", "none", "n/a", "no", "nothing")


@dataclass
class Judgement:
    trial: str
    task: str
    model: str
    answers: list[Answer] = field(default_factory=list)
    open: Finding = field(default_factory=Finding)
    score: float | None = None  # over the reliable questions only
    score_other: float | None = None  # over the rest, reported apart
    invalid: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    cost_usd: float | None = None
    note: str = ""


def scrub(text: str) -> str:
    return SCRUB.sub("[redacted]", text)


def numbered(base_text: str, new_text: str) -> tuple[str, list[str]]:
    """The agent's file with line numbers and `+` in front of lines that are new or changed, and the removed lines."""
    import difflib

    old, new = base_text.splitlines(), new_text.splitlines()
    marks = [" "] * len(new)
    removed: list[str] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag in ("replace", "insert"):
            for j in range(j1, j2):
                marks[j] = "+"
        if tag in ("replace", "delete"):
            removed.extend(old[i1:i2])
    shown = "\n".join(f"{n:4d} {marks[n - 1]} {line}" for n, line in enumerate(new, 1))
    return shown, removed


def neighbours(files: dict[str, Path], changed: set[str]) -> dict[str, str]:
    """Unchanged python files in the folders of the changed ones, trimmed: what the judge compares conventions with."""
    folders = {rel.rpartition("/")[0] for rel in changed}
    out: dict[str, str] = {}
    budget = CONTEXT_LINES
    for rel in sorted(files):
        if rel in changed or rel.rpartition("/")[0] not in folders or budget <= 0:
            continue
        lines = files[rel].read_text(errors="replace").splitlines()[: min(120, budget)]
        budget -= len(lines)
        out[rel] = scrub("\n".join(lines))
    return out


def build_case(task: Path, app: Path) -> Case | None:
    """Instruction plus the agent's changed Python files; None when nothing changed."""
    base = task / "environment" / "repo"
    before, after = python_files(base), python_files(app)
    files: dict[str, str] = {}
    counts: dict[str, int] = {}
    for rel in sorted(after):
        new_text = after[rel].read_text(errors="replace")
        old_text = before[rel].read_text(errors="replace") if rel in before else ""
        if new_text == old_text:
            continue
        shown, removed = numbered(old_text, new_text)
        lines = shown.splitlines()
        if len(lines) > MAX_FILE_LINES:
            lines = [ln for ln in lines if "+" in ln[5:6]][:MAX_FILE_LINES]  # too long: only the changed lines
        text = "\n".join(lines)
        if removed:
            text += "\n-- lines the developer removed from this file --\n" + "\n".join(removed[:80])
        files[rel] = scrub(text)
        counts[rel] = len(new_text.splitlines())
    if not files:
        return None
    context = neighbours(after, set(files))
    instruction = TESTS_REQUEST.sub("", (task / "instruction.md").read_text()).strip()
    return Case(task.name, scrub(instruction), files, counts, context)


def prompt(case: Case, rubric: Rubric) -> list[dict]:
    code = "\n\n".join(f"### {path}\n{text}" for path, text in case.files.items())
    questions = "\n".join(f"{i}. {rubric.questions[i]}" for i in rubric.asked)
    near = "".join(f"### {path}\n{text}\n\n" for path, text in case.context.items())
    label = f"context for question {rubric.context_question} only" if rubric.context_question is not None else "context"
    context = f"## Neighbouring files, unchanged ({label}; do not cite them)\n{near}" if near else ""
    user = f"{context}## Task\n{case.instruction}\n\n## Changed files (line numbers in front, `+` marks new or changed lines)\n{code}\n\n## Questions\n{questions}\n\n## Open question\n{OPEN_QUESTION}"
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


CITE = re.compile(r"^(?P<path>.+?):(?P<a>\d+)(?:-(?P<b>\d+))?$")


def check_cite(cite: str, counts: dict[str, int]) -> str:
    """'' when the citation names a shown file and a line inside it, else the problem."""
    m = CITE.match(cite.strip().replace("`", ""))
    if not m:
        return "citation is not path:line"
    path = m["path"].lstrip("./")
    if path not in counts:
        same_name = [shown for shown in counts if shown.rsplit("/", 1)[-1] == path]
        if len(same_name) != 1:  # a bare file name is fine when it names exactly one shown file
            return f"file {path!r} was not shown"
        path = same_name[0]
    last = int(m["b"] or m["a"])
    if int(m["a"]) < 1 or last > counts[path] or int(m["a"]) > last:
        return f"line {m['a']} is outside {path} ({counts[path]} lines)"
    return ""


def parse_answers(text: str, counts: dict[str, int], rubric: Rubric) -> list[Answer]:
    match = re.search(r"\{.*\}", text, re.S)
    try:
        raw = json.loads(match.group(0))["answers"] if match else []
    except (json.JSONDecodeError, KeyError, TypeError):
        raw = []
    by_q = {}
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, dict) and isinstance(item.get("q"), int):
            by_q[item["q"]] = item
    out = []
    for q in rubric.asked:
        item = by_q.get(q)
        if item is None:
            out.append(Answer(q, "", valid=False, problem="no answer"))
            continue
        answer = str(item.get("answer", "")).strip().lower()
        if answer not in ANSWERS:
            out.append(Answer(q, answer, valid=False, problem="answer is not yes, no or not-applicable"))
            continue
        cite, why = str(item.get("cite", "")), str(item.get("why", ""))
        problem = check_cite(cite, counts) if answer != "not-applicable" else ""
        out.append(Answer(q, answer, cite, why, valid=not problem, problem=problem))
    return out


def parse_open(text: str, counts: dict[str, int]) -> Finding:
    match = re.search(r"\{.*\}", text, re.S)
    try:
        raw = json.loads(match.group(0)).get("open") if match else None
    except (json.JSONDecodeError, AttributeError):
        raw = None
    if not isinstance(raw, dict):
        return Finding()
    found = Finding(str(raw.get("finding", "none")), str(raw.get("cite", "")), str(raw.get("better", "")))
    if not found.raised:
        return found
    problem = check_cite(found.cite, counts)
    return Finding(found.finding, found.cite, found.better, valid=not problem, problem=problem)


def score(answers: Sequence[Answer], only: Sequence[int] | None = None) -> float | None:
    chosen = [a for a in answers if only is None or a.q in only]
    yes = sum(a.valid and a.answer == "yes" for a in chosen)
    no = sum(a.valid and a.answer == "no" for a in chosen)
    return round(yes / (yes + no), 3) if yes + no else None


Chat = Callable[[list[dict], str], tuple[str, dict]]


def http_chat(messages: list[dict], model: str) -> tuple[str, dict]:
    """One non-streaming chat completion. Returns the reply text and the usage numbers."""
    base = os.environ.get("COMMANDCODE_API_BASE", DEFAULT_BASE).rstrip("/")
    key = os.environ["COMMANDCODE_API_KEY"]
    body = json.dumps({"model": model, "messages": messages, "temperature": 0, "max_tokens": 16000}).encode()
    req = urllib.request.Request(f"{base}/chat/completions", data=body, headers={"authorization": f"Bearer {key}", "content-type": "application/json", "user-agent": "anyeval-design-judge/0.1"})
    for attempt in range(5):  # a busy provider answers 5xx or 429 now and then: wait and ask again, four times at most
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:
                data = json.loads(resp.read())
            break
        except urllib.error.HTTPError as err:
            if (err.code < 500 and err.code != 429) or attempt == 4:
                raise RuntimeError(f"model call failed: HTTP {err.code} {err.read()[:300].decode(errors='replace')}") from None
            time.sleep(10 * (attempt + 1))
    return data["choices"][0]["message"].get("content") or "", data.get("usage") or {}  # a reasoning model can spend its whole allowance thinking and return no text


def cost(usage: dict, price: dict) -> tuple[int, int, int, float]:
    inp = int(usage.get("prompt_tokens") or 0)
    out = int(usage.get("completion_tokens") or 0)
    cached = int((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
    usd = ((inp - cached) * price["input"] + cached * price["cache_read"] + out * price["output"]) / 1_000_000
    return inp, out, cached, round(usd, 6)


def judge_trial(trial: Path, tasks: Path, chat: Chat, model: str = DEFAULT_MODEL, price: dict | None = None, rubric: Rubric | None = None) -> Judgement:
    price = price or PRICES.get(model, DEFAULT_PRICE)
    rubric = rubric or find_rubric(tasks)
    result = json.loads((trial / "result.json").read_text())
    name = result.get("task_name") or ""
    task = find_task(tasks, name)
    j = Judgement(trial.name, name, model)
    app = trial / "artifacts" / "app"
    if task is None or not app.is_dir():
        j.note = "task folder or saved artifact not found"
        return j
    case = build_case(task, app)
    if case is None:
        j.note = "the agent changed no Python code"
        return j
    return judge_case(case, trial.name, chat, model, price, rubric, j)


def judge_case(case: Case, trial: str, chat: Chat, model: str, price: dict, rubric: Rubric, j: Judgement | None = None) -> Judgement:
    j = j or Judgement(trial, case.task, model)
    text, usage = chat(prompt(case, rubric), model)
    j.answers = parse_answers(text, case.line_counts, rubric)
    j.open = parse_open(text, case.line_counts)
    j.score = score(j.answers, rubric.scored)
    j.score_other = score(j.answers, [q for q in rubric.asked if q not in rubric.scored])
    j.invalid = sum(not a.valid for a in j.answers)
    j.input_tokens, j.output_tokens, j.cached_tokens, j.cost_usd = cost(usage, price)
    return j


def select(job: Path, pattern: str, trials: Sequence[str] | None) -> list[Path]:
    rx = re.compile(pattern)
    out = []
    for p in sorted(Path(job).iterdir()):
        if not (p.is_dir() and (p / "result.json").exists()):
            continue
        task = json.loads((p / "result.json").read_text()).get("task_name") or ""
        if rx.search(task) and (not trials or p.name in trials):
            out.append(p)
    return out


def render(rows: Sequence[Judgement]) -> str:
    lines = ["| trial | task | score (scored questions) | other questions | invalid citations | tokens in/out | cost $ | note |", "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        s = "n/a" if r.score is None else f"{r.score:.2f}"
        o = "n/a" if r.score_other is None else f"{r.score_other:.2f}"
        c = "-" if r.cost_usd is None else f"{r.cost_usd:.4f}"
        lines.append(f"| {r.trial} | {r.task} | {s} | {o} | {r.invalid} | {r.input_tokens}/{r.output_tokens} | {c} | {r.note} |")
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None, chat: Chat | None = None) -> int:
    parser = argparse.ArgumentParser(prog="anyeval.design_judge", description="A model answers the design questions of the project about an agent's solution. Reads code, never runs it.")
    parser.add_argument("tasks", type=Path)
    parser.add_argument("job", type=Path)
    parser.add_argument("--model", default=DEFAULT_MODEL, help="judge model id (default: %(default)s); pick one that did not write the solutions")
    parser.add_argument("--questions", type=Path, help="the judge questions file (default: judge.json beside the tasks folder)")
    parser.add_argument("--pattern", help="task names to judge (default: the pattern in the questions file)")
    parser.add_argument("--trials", help="comma-separated trial folder names to judge (default: all that match)")
    parser.add_argument("--out", type=Path, help="write the full judgements (answers included) as JSON")
    parser.add_argument("--dry-run", action="store_true", help="print the first prompt and stop: no model call")
    args = parser.parse_args(argv)
    rubric = find_rubric(args.tasks, args.questions)
    trials = select(args.job, args.pattern or rubric.pattern, args.trials.split(",") if args.trials else None)
    if args.dry_run:
        for t in trials[:1]:
            task = find_task(args.tasks, json.loads((t / "result.json").read_text()).get("task_name") or "")
            case = task and build_case(task, t / "artifacts" / "app")
            print("\n\n".join(m["content"] for m in prompt(case, rubric)) if case else "(nothing to judge)")
        return 0
    chat = chat or http_chat
    rows = [judge_trial(t, args.tasks, chat, args.model, rubric=rubric) for t in trials]
    print(render(rows), end="")
    if args.out:
        args.out.write_text(json.dumps([asdict(r) for r in rows], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
