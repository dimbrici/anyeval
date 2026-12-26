"""How much code a trial added and how tangled it is, next to the reference solution's numbers.

    python -m anyeval.complexity TASKS_DIR JOB_DIR [--json]

For every trial of JOB_DIR the agent's saved `artifacts/app` is compared with the task's starting
`environment/repo`, and so is the reference (`environment/repo` with `solution/overlay` on top).
Only Python files outside `tests/`, `agent_tests/` and `quality/` count. Reported for each side:

    lines       lines added plus lines removed
    files       files changed
    new         functions that did not exist in the starting repo
    max_cc      the highest cyclomatic complexity among new or changed functions
    total_cc    the sum of cyclomatic complexity over new or changed functions
    max_nest    the deepest nesting among new or changed functions
    dup         lines of code copied inside the new or changed code (functions and blocks)

and the ratio agent / reference. A task whose reference changes no Python code (review and
diagnose tasks, tasks solved by a script) shows `n/a`. Nothing here ever changes a reward.

The code is only parsed with `ast`, never imported or run, so an agent's files are safe to read
on the host. `crapper` and `dryer` were looked at and not used: crapper runs the project's test
suite (that executes the agent's code), dryer only parses but is a separate tool that may not be
installed. The numbers below are simple stand-ins for what they measure: cyclomatic complexity
(crapper's complexity term, without coverage) and structural copies (dryer's idea, exact matches
only, not similarity).

Cyclomatic complexity of a function is 1 plus its decision points: `if`, `elif`, conditional
expression, `for`, `while`, each `except`, each `and`/`or` operand beyond the first, each `case`,
each loop and `if` inside a comprehension. A nested function is counted on its own.

Nesting of a function is how many blocks sit inside each other on its deepest path: the body of an
`if`, `for`, `while`, `try`, `with` or `match` (also the `async` forms) is one level deeper than the
statement itself, so a function with no block has nesting 0, one `if` gives 1, and a `for` holding an
`if` holding a `while` gives 3. Blocks side by side do not add up. An `elif` is flat (it continues its
`if`), but an `if` written inside an `else:` is one level deeper, which is how the code reads. The
branches of a `try` (`except`, `else`, `finally`) are at the same level as its body, and the cases
of a `match` are not a level of their own. Comprehensions and lambdas add nothing, and a nested function
or class is measured on its own, as for cyclomatic complexity.
"""

from __future__ import annotations

import argparse
import ast
import difflib
import copy
import hashlib
import json
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterator, Sequence

from anyeval.quality import build_reference, find_task

SKIP_DIRS = {"tests", "agent_tests", "quality", "_edge", ".git", "__pycache__", ".pytest_cache", "state"}
MIN_BLOCK_LINES = 5
METRICS = ("lines", "files", "new", "max_cc", "total_cc", "max_nest", "dup")
BLOCKS = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.With, ast.AsyncWith, ast.Match) + ((ast.TryStar,) if hasattr(ast, "TryStar") else ())


@dataclass(frozen=True)
class Measure:
    lines: int = 0
    files: int = 0
    new: int = 0
    max_cc: int = 0
    total_cc: int = 0
    max_nest: int = 0
    dup: int = 0

    @property
    def empty(self) -> bool:
        return self.lines == 0


@dataclass(frozen=True)
class FuncInfo:
    name: str  # qualified, e.g. "Resolver.resolve"
    cc: int
    nest: int
    lines: int
    fingerprint: str  # same shape, names and values blanked: a renamed copy matches
    raw: str  # exact body: a different value here means the function changed


def python_files(root: Path) -> dict[str, Path]:
    """Relative path -> file, for every .py file outside the skipped folders and not a test file."""
    out: dict[str, Path] = {}
    for p in sorted(root.rglob("*.py")):
        rel = p.relative_to(root)
        if SKIP_DIRS & set(rel.parts[:-1]) or p.name.startswith("test_") or p.name == "conftest.py" or p.is_symlink():
            continue
        out[rel.as_posix()] = p
    return out


def parse(text: str) -> ast.AST | None:
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def cyclomatic(func: ast.AST) -> int:
    """1 plus the decision points of one function, not counting nested functions."""
    total = 1
    stack = list(ast.iter_child_nodes(func))
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            continue
        if isinstance(node, (ast.If, ast.IfExp, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.match_case)):
            total += 1
        elif isinstance(node, ast.BoolOp):
            total += len(node.values) - 1
        elif isinstance(node, ast.comprehension):
            total += 1 + len(node.ifs)
        stack.extend(ast.iter_child_nodes(node))
    return total


def nesting(func: ast.AST) -> int:
    """How many blocks sit inside each other on the deepest path of one function, not counting nested functions."""

    def deepest(node: ast.AST, level: int, parent: ast.AST | None) -> int:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)) and node is not func:
            return level
        flat_elif = isinstance(node, ast.If) and isinstance(parent, ast.If) and parent.orelse == [node] and node.col_offset == parent.col_offset
        inside = level + 1 if isinstance(node, BLOCKS) and not flat_elif else level
        best = inside if isinstance(node, BLOCKS) else level
        for child in ast.iter_child_nodes(node):
            best = max(best, deepest(child, inside, node))
        return best

    return deepest(func, 0, None)


class _Normalise(ast.NodeTransformer):
    """Same shape, different names and values: so a renamed copy still matches."""

    def visit_Name(self, node):
        return ast.copy_location(ast.Name(id="_", ctx=node.ctx), node)

    def visit_arg(self, node):
        return ast.copy_location(ast.arg(arg="_"), node)

    def visit_Attribute(self, node):
        self.generic_visit(node)
        node.attr = "_"
        return node

    def visit_FunctionDef(self, node):
        self.generic_visit(node)
        node.name = "_"
        return node

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Constant(self, node):
        return ast.copy_location(ast.Constant(value=0), node)


def shape(node: ast.AST) -> str:
    return ast.dump(_Normalise().visit(copy.deepcopy(node)), annotate_fields=False)


def functions(tree: ast.AST) -> Iterator[tuple[str, ast.AST]]:
    def walk(node: ast.AST, prefix: str):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = prefix + child.name
                yield name, child
                yield from walk(child, name + ".")
            elif isinstance(child, ast.ClassDef):
                yield from walk(child, prefix + child.name + ".")
            else:
                yield from walk(child, prefix)

    yield from walk(tree, "")


def func_infos(tree: ast.AST) -> dict[str, FuncInfo]:
    out = {}
    for name, node in functions(tree):
        size = (node.end_lineno or node.lineno) - node.lineno + 1
        out[name] = FuncInfo(name, cyclomatic(node), nesting(node), size, shape(node), ast.dump(node))
    return out


def blocks(tree: ast.AST) -> Iterator[tuple[str, int]]:
    """(shape, lines) of every compound statement long enough to count as a copied block."""
    for node in ast.walk(tree):
        if isinstance(node, (ast.If, ast.For, ast.While, ast.Try, ast.With)):
            size = (node.end_lineno or node.lineno) - node.lineno + 1
            if size >= MIN_BLOCK_LINES:
                yield shape(node), size


def changed_lines(before: str, after: str) -> int:
    diff = difflib.unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=0)
    return sum(1 for line in diff if line[:1] in "+-" and line[:3] not in ("+++", "---"))


def read(path: Path) -> str:
    return path.read_text(errors="replace")


def measure(base: Path, tree: Path) -> Measure:
    """What `tree` changed in `base`, counting only Python code outside tests."""
    before, after = python_files(base), python_files(tree)
    lines = files = new = 0
    infos: list[FuncInfo] = []
    block_shapes: list[tuple[str, int]] = []
    for rel in sorted(set(before) | set(after)):
        old = read(before[rel]) if rel in before else ""
        cur = read(after[rel]) if rel in after else ""
        if old == cur:
            continue
        files += 1
        lines += changed_lines(old, cur)
        new_tree = parse(cur) if cur else None
        if new_tree is None:
            continue
        old_tree = parse(old) if old else None
        old_funcs = func_infos(old_tree) if old_tree is not None else {}
        for name, info in func_infos(new_tree).items():
            if name not in old_funcs:
                new += 1
                infos.append(info)
            elif old_funcs[name].raw != info.raw:
                infos.append(info)
        block_shapes.extend(blocks(new_tree))
    return Measure(lines, files, new, max((i.cc for i in infos), default=0), sum(i.cc for i in infos), max((i.nest for i in infos), default=0), duplicated_lines(infos, block_shapes))


def duplicated_lines(infos: Sequence[FuncInfo], block_shapes: Sequence[tuple[str, int]]) -> int:
    """Lines in the second and later copies of the same shape, over whole functions and long blocks."""
    total = 0
    seen: set[str] = set()
    for info in infos:
        digest = hashlib.sha1(info.fingerprint.encode()).hexdigest()
        if digest in seen:
            total += info.lines
        seen.add(digest)
    seen_blocks: set[str] = set()
    for fingerprint, size in block_shapes:
        digest = hashlib.sha1(fingerprint.encode()).hexdigest()
        if digest in seen_blocks:
            total += size
        seen_blocks.add(digest)
    return total


@dataclass(frozen=True)
class ComplexityRow:
    trial: str
    task: str
    agent: dict | None
    reference: dict | None
    ratio: dict | None
    note: str = ""


def ratios(agent: Measure, reference: Measure) -> dict:
    out = {}
    for metric in METRICS:
        ref = getattr(reference, metric)
        out[metric] = round(getattr(agent, metric) / ref, 2) if ref else None
    return out


def score_trial(trial: Path, tasks: Path) -> ComplexityRow:
    result = json.loads((trial / "result.json").read_text())
    name = result.get("task_name") or ""
    task = find_task(tasks, name)
    app = trial / "artifacts" / "app"
    if task is None:
        return ComplexityRow(trial.name, name, None, None, None, "task folder not found")
    if not (task / "solution" / "overlay").is_dir():
        return ComplexityRow(trial.name, name, None, None, None, "n/a: the reference is not a code overlay")
    with tempfile.TemporaryDirectory(prefix="anyeval-complexity-") as tmp:
        reference = measure(task / "environment" / "repo", build_reference(task, Path(tmp) / "ref"))
    if reference.empty:
        return ComplexityRow(trial.name, name, None, asdict(reference), None, "n/a: the reference changes no Python code")
    if not app.is_dir():
        return ComplexityRow(trial.name, name, None, asdict(reference), None, "no saved artifact")
    agent = measure(task / "environment" / "repo", app)
    return ComplexityRow(trial.name, name, asdict(agent), asdict(reference), ratios(agent, reference))


def score_job(tasks: Path, job: Path) -> list[ComplexityRow]:
    trials = sorted(p for p in Path(job).iterdir() if p.is_dir() and (p / "result.json").exists())
    return [score_trial(t, Path(tasks)) for t in trials]


def cell(row: ComplexityRow, metric: str) -> str:
    if row.agent is None or row.reference is None:
        return "n/a"
    ratio = row.ratio[metric]
    return f"{row.agent[metric]} / {row.reference[metric]}" + (f" ({ratio})" if ratio is not None else "")


def render(rows: Sequence[ComplexityRow]) -> str:
    head = "| trial | task | " + " | ".join(f"{m} (agent / ref)" for m in METRICS) + " | note |"
    lines = [head, "|" + "---|" * (len(METRICS) + 3)]
    for r in rows:
        lines.append(f"| {r.trial} | {r.task} | " + " | ".join(cell(r, m) for m in METRICS) + f" | {r.note} |")
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="anyeval.complexity", description="Compare a trial's added code and complexity with the reference solution. Parses code only, never runs it.")
    parser.add_argument("tasks", type=Path, help="folder holding the task folders")
    parser.add_argument("job", type=Path, help="a Harbor job folder")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    rows = score_job(args.tasks, args.job)
    if args.json:
        print(json.dumps([asdict(r) for r in rows], indent=2))
    else:
        print(render(rows), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
