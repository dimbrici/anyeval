import json
import subprocess
import sys
from pathlib import Path

from anyeval.design_judge import judge_trial
from anyeval.judge_sheet import make_sheet
from test_design_judge import all_yes, fake, make


def build(tmp_path: Path):
    tasks, job = make(tmp_path)
    jobs = tmp_path / "jobs"
    jobs.mkdir()
    job.rename(jobs / "pilot-x")
    judgement = judge_trial(jobs / "pilot-x" / "t__1", tasks, fake(all_yes()))
    from dataclasses import asdict

    f = tmp_path / "pilot-x.json"
    f.write_text(json.dumps([asdict(judgement)]))
    sheet = tmp_path / "sheet"
    n = make_sheet(sheet, tasks, jobs, [f])
    return sheet, n


def test_the_sheet_has_an_anonymous_example_an_empty_answer_row_and_a_hidden_key(tmp_path):
    sheet, n = build(tmp_path)

    example = (sheet / "examples" / "01.md").read_text()
    assert n == 1 and "Add pick to mod.py" in example and "10. Is every new name accurate" in example
    assert "M1-thing" not in example and "t__1" not in example and "pilot-x" not in example
    assert (sheet / "answers.csv").read_text().splitlines()[1] == "01,,,,,,,,,,"
    key = json.loads((sheet / ".judge-key" / "DO-NOT-OPEN-UNTIL-GRADED.json").read_text())
    assert key["examples"][0]["task"] == "M1-thing" and key["examples"][0]["answers"][0]["answer"] == "yes"


def run_compare(sheet: Path) -> str:
    done = subprocess.run([sys.executable, str(sheet / "compare.py")], capture_output=True, text=True)
    return done.stdout + done.stderr


def test_compare_reports_agreement_per_question_and_the_differences(tmp_path):
    sheet, _ = build(tmp_path)
    answers = ["yes"] * 9 + ["no"]
    (sheet / "answers.csv").write_text("example," + ",".join(f"q{i}" for i in range(1, 11)) + "\n01," + ",".join(answers) + "\n")

    out = run_compare(sheet)

    assert "overall  |     8 |  9 | 89%" in out  # question 6 is not asked, so nine are compared
    assert "01 Q10: you no, judge yes" in out


def test_compare_with_an_empty_sheet_says_so(tmp_path):
    sheet, _ = build(tmp_path)

    assert "no answers yet" in run_compare(sheet)
