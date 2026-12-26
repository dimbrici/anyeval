import json
import subprocess
from pathlib import Path

import pytest

from anyeval import quality
from anyeval.quality import Outcome, docker_command, main, parse_junit, run_pytest, score_job

PATCH = """--- a/calc.py
+++ b/calc.py
@@ -1,2 +1,2 @@
 def double(x):
-    return x * 2
+    return x * 3
"""


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def make_task(tasks: Path, name: str = "T1", *, quality_data: bool = True) -> Path:
    task = tasks / name
    write(task / "environment" / "repo" / "calc.py", "def double(x):\n    return x\n")
    write(task / "solution" / "overlay" / "calc.py", "def double(x):\n    return x * 2\n")
    if quality_data:
        write(task / "quality" / "edge" / "test_edge.py", "from calc import double\n\n\ndef test_zero():\n    assert double(0) == 0\n\n\ndef test_two():\n    assert double(2) == 4\n")
        write(task / "quality" / "faults" / "triples.patch", PATCH)
    return task


def make_trial(job: Path, trial: str, task: str, *, code: str, agent_tests: str | None) -> Path:
    t = job / trial
    write(t / "result.json", json.dumps({"task_name": task}))
    write(t / "artifacts" / "app" / "calc.py", code)
    if agent_tests is not None:
        write(t / "artifacts" / "app" / "agent_tests" / "test_calc.py", agent_tests)
    return t


GOOD_CODE = "def double(x):\n    return x * 2\n"
AGENT_TESTS = "from calc import double\n\n\ndef test_two():\n    assert double(2) == 4\n\n\ndef test_wrong_expectation():\n    assert double(2) == 5\n"


def test_junit_counts_failures_errors_and_ignores_skips():
    xml = ('<testsuites><testsuite><testcase classname="a" name="ok"/>'
           '<testcase classname="a" name="bad"><failure/></testcase>'
           '<testcase classname="a" name="boom"><error/></testcase>'
           '<testcase classname="a" name="later"><skipped/></testcase></testsuite></testsuites>')

    outcome = parse_junit(xml)

    assert outcome.passed == {"a::ok"} and outcome.failed == {"a::bad", "a::boom"}


def test_an_unreadable_report_counts_as_no_result():
    assert parse_junit("not xml").timed_out


def test_a_good_solution_with_a_good_test_scores_full_edge_and_catches_the_fault(tmp_path):
    tasks, job = tmp_path / "tasks", tmp_path / "job"
    make_task(tasks)
    make_trial(job, "t__1", "T1", code=GOOD_CODE, agent_tests=AGENT_TESTS)

    [row] = score_job(tasks, job, host=True)

    assert (row.edge, row.faults) == ("2/2", "1/1")
    assert "1 valid agent tests" in row.note  # the test that fails on the reference is invalid


def test_a_solution_that_misses_an_edge_case_loses_edge_points(tmp_path):
    tasks, job = tmp_path / "tasks", tmp_path / "job"
    make_task(tasks)
    make_trial(job, "t__1", "T1", code="def double(x):\n    return x * 2 if x else 1\n", agent_tests=None)

    [row] = score_job(tasks, job, host=True)

    assert row.edge == "1/2"


def test_no_agent_tests_catch_nothing_and_say_so(tmp_path):
    tasks, job = tmp_path / "tasks", tmp_path / "job"
    make_task(tasks)
    make_trial(job, "t__1", "T1", code=GOOD_CODE, agent_tests=None)

    [row] = score_job(tasks, job, host=True)

    assert (row.faults, row.note) == ("0/1", "no agent tests")


def test_a_test_that_passes_with_the_fault_does_not_catch_it(tmp_path):
    tasks, job = tmp_path / "tasks", tmp_path / "job"
    make_task(tasks)
    weak = "from calc import double\n\n\ndef test_zero():\n    assert double(0) == 0\n"
    make_trial(job, "t__1", "T1", code=GOOD_CODE, agent_tests=weak)

    [row] = score_job(tasks, job, host=True)

    assert row.faults == "0/1"


def test_a_task_without_quality_data_is_not_applicable(tmp_path):
    tasks, job = tmp_path / "tasks", tmp_path / "job"
    make_task(tasks, quality_data=False)
    make_trial(job, "t__1", "t1", code=GOOD_CODE, agent_tests=None)

    [row] = score_job(tasks, job, host=True)

    assert (row.edge, row.faults) == ("n/a", "n/a")


def test_scoring_never_writes_to_the_job_folder(tmp_path):
    tasks, job = tmp_path / "tasks", tmp_path / "job"
    make_task(tasks)
    make_trial(job, "t__1", "T1", code=GOOD_CODE, agent_tests=AGENT_TESTS)
    before = sorted(str(p.relative_to(job)) for p in job.rglob("*"))

    score_job(tasks, job, host=True)

    assert sorted(str(p.relative_to(job)) for p in job.rglob("*")) == before


def test_the_docker_run_has_no_network_and_a_read_only_input(tmp_path):
    cmd = docker_command(tmp_path, "img", "n", "agent_tests")

    assert cmd[cmd.index("--network") + 1] == "none"
    assert f"{tmp_path}:/in:ro" in cmd
    assert cmd[cmd.index("--cap-drop") + 1] == "ALL"


def test_the_default_run_uses_docker_and_never_the_host_interpreter(tmp_path, monkeypatch):
    seen = []

    def fake_run(cmd, **kw):
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout='<testsuite><testcase classname="a" name="ok"/></testsuite>', stderr="")

    monkeypatch.setattr(quality.subprocess, "run", fake_run)

    outcome = run_pytest(tmp_path, "agent_tests", host=False, image="img")

    assert seen[0][0] == "docker" and outcome.passed == {"a::ok"}


def test_a_docker_timeout_removes_the_container_and_counts_as_no_result(tmp_path, monkeypatch):
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd[:2])
        if cmd[1] == "run":
            raise subprocess.TimeoutExpired(cmd, 1)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(quality.subprocess, "run", fake_run)

    outcome = run_pytest(tmp_path, "x", host=False, image="img", timeout=1)

    assert outcome == Outcome(frozenset(), frozenset(), True) and ["docker", "rm"] in calls


def test_the_command_prints_a_table_and_json(tmp_path, capsys):
    tasks, job = tmp_path / "tasks", tmp_path / "job"
    make_task(tasks)
    make_trial(job, "t__1", "T1", code=GOOD_CODE, agent_tests=AGENT_TESTS)

    assert main([str(tasks), str(job), "--host"]) == 0
    assert "| t__1 | T1 | 2/2 | 1/1 |" in capsys.readouterr().out
    main([str(tasks), str(job), "--host", "--json"])
    assert json.loads(capsys.readouterr().out)[0]["faults"] == "1/1"


def test_help_says_host_mode_is_for_trusted_code_only(capsys):
    with pytest.raises(SystemExit):
        main(["--help"])
    assert "ONLY for trusted code" in " ".join(capsys.readouterr().out.split())


def test_a_run_with_no_report_is_an_error_not_zero_of_zero(tmp_path, monkeypatch):
    tasks, job = tmp_path / "tasks", tmp_path / "job"
    make_task(tasks)
    make_trial(job, "t__1", "T1", code=GOOD_CODE, agent_tests=AGENT_TESTS)
    monkeypatch.setattr(quality.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout="", stderr=""))

    [row] = score_job(tasks, job)

    assert (row.edge, row.faults) == ("error", "error")


def test_the_work_dir_is_where_the_inputs_are_copied(tmp_path):
    tasks, job, work = tmp_path / "tasks", tmp_path / "job", tmp_path / "shared"
    work.mkdir()
    make_task(tasks)
    make_trial(job, "t__1", "T1", code=GOOD_CODE, agent_tests=None)
    seen = []
    real = quality.run_pytest

    def spy(tree, *a, **kw):
        seen.append(tree)
        return real(tree, *a, **kw)

    quality.run_pytest = spy
    try:
        score_job(tasks, job, host=True, work_dir=work)
    finally:
        quality.run_pytest = real

    assert seen and all(work in t.parents for t in seen)
