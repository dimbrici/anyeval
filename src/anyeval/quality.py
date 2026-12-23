"""Code-quality scores for finished Harbor trials. They never touch the reward.

    python -m anyeval.quality TASKS_DIR JOB_DIR [--image IMAGE] [--json]
    python -m anyeval.quality TASKS_DIR JOB_DIR --host      # trusted code only, see below

TASKS_DIR holds the task folders. A task with a `quality/` folder has:

    quality/edge/test_*.py    extra hidden tests that pass on the reference
    quality/faults/*.patch    one planted bug each, a `patch -p1` diff against the reference

The reference is `environment/repo` with `solution/overlay` copied over it. For every trial
of JOB_DIR the saved `artifacts/app` (the agent's /app) is scored twice:

    edge    share of the edge tests the agent's code passes
    faults  the agent's own tests are in `artifacts/app/agent_tests/`. Each is first run on the
            reference: a test that fails there is invalid and ignored. A fault is caught when
            a valid test fails on reference + fault. Reported as caught/total.

A task without `quality/` shows `n/a`. A trial that left no artifact or no `agent_tests/` is
scored from what exists (no agent tests: 0 faults caught) and says so in `note`.
A run that times out counts as not caught: a hang is not evidence of a test that would fail.

The agent's code and tests are untrusted. By default every pytest run happens in a docker
container with `--network none`: the inputs are copied into a read-only mount first, the
container copies them into its own scratch space, and nothing is written back but the junit
report on stdout. `--host` runs pytest directly on this machine and is only for trusted code
such as reference solutions; never use it on an agent's output.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Sequence

DEFAULT_IMAGE = "anyeval-quality"
TIMEOUT_SECONDS = 120
IGNORED = shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache", "*.pyc")


@dataclass(frozen=True)
class QualityRow:
    trial: str
    task: str
    edge: str  # "passed/total" or "n/a"
    faults: str  # "caught/total" or "n/a"
    note: str = ""


@dataclass(frozen=True)
class Outcome:
    """Test ids that passed and failed in one pytest run. `timed_out` means no report exists."""

    passed: frozenset[str]
    failed: frozenset[str]
    timed_out: bool = False


def parse_junit(xml_text: str) -> Outcome:
    """Read a junit report: a testcase fails on a `failure` or `error`; skipped ones are ignored."""
    passed: set[str] = set()
    failed: set[str] = set()
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return Outcome(frozenset(), frozenset(), timed_out=True)
    for case in root.iter("testcase"):
        name = f"{case.get('classname', '')}::{case.get('name', '')}"
        kids = {child.tag for child in case}
        if kids & {"failure", "error"}:
            failed.add(name)
        elif "skipped" not in kids:
            passed.add(name)
    return Outcome(frozenset(passed), frozenset(failed))


def docker_command(tree: Path, image: str, name: str, target: str) -> list[str]:
    """The sandboxed pytest run: no network, no capabilities, inputs read-only, scratch in memory."""
    script = f"cp -r /in/. /work/ && cd /work && python -m pytest -q -p no:cacheprovider --junitxml=/tmp/j.xml {target} >/dev/null 2>&1; cat /tmp/j.xml"
    return ["docker", "run", "--rm", "--name", name, "--network", "none", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges", "--pids-limit", "256", "--memory", "512m",
            "--tmpfs", "/work:exec,size=256m", "--tmpfs", "/tmp:size=64m", "-v", f"{tree}:/in:ro",
            "--workdir", "/work", image, "sh", "-c", script]


def run_pytest(tree: Path, target: str, *, host: bool, image: str, timeout: int = TIMEOUT_SECONDS) -> Outcome:
    """Run the tests in `tree/target` and return which passed and which failed."""
    if host:
        report = tree / "_junit.xml"
        cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={report}", target]
        try:
            subprocess.run(cmd, cwd=tree, capture_output=True, timeout=timeout, env={"PYTHONDONTWRITEBYTECODE": "1", "PATH": "/usr/bin:/bin"})
        except subprocess.TimeoutExpired:
            return Outcome(frozenset(), frozenset(), timed_out=True)
        return parse_junit(report.read_text()) if report.exists() else Outcome(frozenset(), frozenset(), timed_out=True)
    name = f"anyeval-quality-{uuid.uuid4().hex[:8]}"
    try:
        done = subprocess.run(docker_command(tree, image, name, target), capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
        return Outcome(frozenset(), frozenset(), timed_out=True)
    return parse_junit(done.stdout)


def build_reference(task: Path, into: Path) -> Path:
    """environment/repo with solution/overlay copied over it."""
    shutil.copytree(task / "environment" / "repo", into, ignore=IGNORED, symlinks=True)
    overlay = task / "solution" / "overlay"
    if overlay.is_dir():
        shutil.copytree(overlay, into, ignore=IGNORED, symlinks=True, dirs_exist_ok=True)
    return into


def apply_patch(tree: Path, patch: Path) -> bool:
    done = subprocess.run(["patch", "-p1", "-s", "-F0", "-i", str(patch)], cwd=tree, capture_output=True)
    return done.returncode == 0


def edge_score(task: Path, app: Path, work: Path, *, host: bool, image: str) -> str:
    edge = task / "quality" / "edge"
    if not edge.is_dir():
        return "n/a"
    tree = work / "edge"
    shutil.copytree(app, tree, ignore=IGNORED, symlinks=True)
    shutil.copytree(edge, tree / "_edge", symlinks=True)
    outcome = run_pytest(tree, "_edge", host=host, image=image)
    if outcome.timed_out:
        return "error"
    return f"{len(outcome.passed)}/{len(outcome.passed | outcome.failed)}"


def faults_score(task: Path, app: Path, work: Path, *, host: bool, image: str) -> tuple[str, str]:
    patches = sorted((task / "quality" / "faults").glob("*.patch"))
    if not patches:
        return "n/a", ""
    total = len(patches)
    agent_tests = app / "agent_tests"
    if not agent_tests.is_dir() or not any(agent_tests.rglob("test_*.py")):
        return f"0/{total}", "no agent tests"
    reference = build_reference(task, work / "ref")
    own = work / "ref-run"
    shutil.copytree(reference, own, symlinks=True)
    shutil.copytree(agent_tests, own / "agent_tests", ignore=IGNORED, symlinks=True)
    ran = run_pytest(own, "agent_tests", host=host, image=image)
    valid = ran.passed
    if ran.timed_out:
        return "error", "no test report on the reference run (timeout, or the container saw no input: see --work-dir)"
    if not valid:
        return f"0/{total}", "no valid agent tests"
    caught = 0
    for patch in patches:
        tree = work / f"fault-{patch.stem}"
        shutil.copytree(reference, tree, symlinks=True)
        if not apply_patch(tree, patch):
            return "n/a", f"patch {patch.name} does not apply to the reference"
        shutil.copytree(agent_tests, tree / "agent_tests", ignore=IGNORED, symlinks=True)
        if run_pytest(tree, "agent_tests", host=host, image=image).failed & valid:
            caught += 1
    return f"{caught}/{total}", f"{len(valid)} valid agent tests"


def find_task(tasks: Path, name: str) -> Path | None:
    for candidate in tasks.iterdir():
        if candidate.is_dir() and candidate.name.lower() == name.lower():
            return candidate
    return None


def score_trial(trial: Path, tasks: Path, *, host: bool, image: str, work_dir: Path | None = None) -> QualityRow:
    result = json.loads((trial / "result.json").read_text())
    name = result.get("task_name") or ""
    task = find_task(tasks, name)
    if task is None or not (task / "quality").is_dir():
        return QualityRow(trial.name, name, "n/a", "n/a")
    app = trial / "artifacts" / "app"
    if not app.is_dir():
        return QualityRow(trial.name, name, "n/a", "n/a", "no saved artifact")
    with tempfile.TemporaryDirectory(prefix="anyeval-quality-", dir=work_dir) as tmp:
        work = Path(tmp)
        edge = edge_score(task, app, work, host=host, image=image)
        faults, note = faults_score(task, app, work, host=host, image=image)
    return QualityRow(trial.name, name, edge, faults, note)


def score_job(tasks: Path, job: Path, *, host: bool = False, image: str = DEFAULT_IMAGE, work_dir: Path | None = None) -> list[QualityRow]:
    trials = sorted(p for p in Path(job).iterdir() if p.is_dir() and (p / "result.json").exists())
    return [score_trial(t, Path(tasks), host=host, image=image, work_dir=work_dir) for t in trials]


def render(rows: Sequence[QualityRow]) -> str:
    lines = ["| trial | task | edge | faults caught | note |", "|---|---|---|---|---|"]
    lines += [f"| {r.trial} | {r.task} | {r.edge} | {r.faults} | {r.note} |" for r in rows]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="anyeval.quality", description="Score the code quality of finished trials. Never changes a reward.")
    parser.add_argument("tasks", type=Path, help="folder holding the task folders (with quality/ data)")
    parser.add_argument("job", type=Path, help="a Harbor job folder")
    parser.add_argument("--image", default=DEFAULT_IMAGE, help="docker image with python and pytest (default: %(default)s, see eval/img/Dockerfile.quality)")
    parser.add_argument("--host", action="store_true", help="run pytest on this machine, not in docker. ONLY for trusted code such as reference solutions; an agent's code and tests are untrusted.")
    parser.add_argument("--work-dir", type=Path, default=None, help="where to copy the inputs before mounting them (default: the system temp folder). With Colima or another VM, pick a folder the VM shares with the host, or the container sees an empty input.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    rows = score_job(args.tasks, args.job, host=args.host, image=args.image, work_dir=args.work_dir)
    print(json.dumps([asdict(r) for r in rows], indent=2) if args.json else render(rows), end="" if not args.json else "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
