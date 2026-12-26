import json
from pathlib import Path

import pytest

from anyeval.design_judge import build_case, check_cite, cost, find_rubric, judge_trial, load_rubric, main, parse_answers, prompt, score, select

FIXTURE = Path(__file__).parent / "fixtures" / "judge.json"
RUBRIC = load_rubric(FIXTURE)
QUESTIONS = [RUBRIC.questions[i] for i in sorted(RUBRIC.questions)]
BASE = "def keep(x):\n    return x\n"
NEW = BASE + "\n\ndef pick(a):\n    if a:\n        return 1\n    return 2\n"


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def make(tmp_path: Path, *, task="M1-thing", code=NEW):
    tasks, job = tmp_path / "tasks", tmp_path / "job"
    write(tasks / task / "environment" / "repo" / "mod.py", BASE)
    write(tasks / task / "instruction.md", "Add pick to mod.py.\n\nAlso add pytest tests for your change under `agent_tests/`, using only the public interface.\n")
    write(tmp_path / "judge.json", FIXTURE.read_text())
    write(job / "t__1" / "result.json", json.dumps({"task_name": task}))
    write(job / "t__1" / "artifacts" / "app" / "mod.py", code)
    write(job / "t__1" / "artifacts" / "app" / "tests" / "test_mod.py", "def test_x():\n    pass\n")
    return tasks, job


def reply(answers):
    return json.dumps({"answers": answers})


def all_yes(cite="mod.py:5"):
    return [{"q": i, "answer": "yes", "cite": cite, "why": "ok"} for i in range(1, 11)]


def fake(answers, usage=None):
    seen = []

    def chat(messages, model):
        seen.append((messages, model))
        return reply(answers), usage or {"prompt_tokens": 1000, "completion_tokens": 200}

    chat.seen = seen
    return chat


def test_there_are_ten_questions():
    assert len(QUESTIONS) == 10


def test_the_shared_state_question_is_not_asked_and_the_other_numbers_stay(tmp_path):
    tasks, job = make(tmp_path)
    case = build_case(tasks / "M1-thing", job / "t__1" / "artifacts" / "app")

    asked = prompt(case, RUBRIC)[-1]["content"]
    answers = parse_answers(reply(all_yes()), case.line_counts, RUBRIC)

    assert "\n7. Is aspect 7 fine?" in asked and "\n6. " not in asked and "\n10. " in asked
    assert [a.q for a in answers] == [1, 2, 3, 4, 5, 7, 8, 9, 10]


def test_the_case_shows_numbered_changed_code_and_no_tests_request(tmp_path):
    tasks, job = make(tmp_path)

    case = build_case(tasks / "M1-thing", job / "t__1" / "artifacts" / "app")

    assert "agent_tests" not in case.instruction and "Add pick" in case.instruction
    shown = case.files["mod.py"]
    assert "   6 +     if a:" in shown and "   1   def keep" in shown  # new line marked, old line not
    assert "tests/test_mod.py" not in case.files and case.line_counts["mod.py"] == 8


def test_removed_lines_are_listed(tmp_path):
    tasks, job = make(tmp_path, code="def keep(x):\n    return x + 1\n")

    case = build_case(tasks / "M1-thing", job / "t__1" / "artifacts" / "app")

    assert "-- lines the developer removed" in case.files["mod.py"] and "    return x\n" in case.files["mod.py"] + "\n"


def test_nothing_changed_means_nothing_to_judge(tmp_path):
    tasks, job = make(tmp_path, code=BASE)

    assert build_case(tasks / "M1-thing", job / "t__1" / "artifacts" / "app") is None


def test_the_judge_is_blind_to_model_and_harness_names(tmp_path):
    tasks, job = make(tmp_path, code=NEW + "\n# written with DeepSeek under Harbor\n")

    case = build_case(tasks / "M1-thing", job / "t__1" / "artifacts" / "app")
    text = json.dumps(prompt(case, RUBRIC)).lower()

    assert "deepseek" not in text and "harbor" not in text and "[redacted]" in text


def test_a_citation_must_name_a_shown_file_and_a_line_inside_it():
    counts = {"mod.py": 7}

    assert check_cite("mod.py:5", counts) == ""
    assert check_cite("mod.py:3-6", counts) == ""
    assert "outside" in check_cite("mod.py:99", counts)
    assert "not shown" in check_cite("other.py:1", counts)
    assert check_cite("mod.py:5", {"pkg/mod.py": 7}) == ""  # a bare name that fits one file
    assert "not shown" in check_cite("mod.py:5", {"a/mod.py": 7, "b/mod.py": 7})  # ...but not two
    assert "not path:line" in check_cite("somewhere", counts)


def test_answers_with_a_bad_citation_are_invalid_and_not_scored():
    answers = all_yes()
    answers[0]["cite"] = "mod.py:99"
    answers[1]["answer"] = "no"
    answers[2]["answer"] = "not-applicable"
    answers[2]["cite"] = ""

    parsed = parse_answers("noise " + reply(answers), {"mod.py": 7}, RUBRIC)

    assert [a.valid for a in parsed][:3] == [False, True, True]
    assert score(parsed) == round(6 / 7, 3)  # 7 valid yes/no answers (nine are asked): 6 yes, 1 no


def test_a_reply_that_is_not_json_gives_nine_invalid_answers_and_no_score():
    parsed = parse_answers("I cannot do that", {"mod.py": 7}, RUBRIC)

    assert len(parsed) == 9 and not any(a.valid for a in parsed) and score(parsed) is None


def test_cost_counts_cached_tokens_at_the_cheaper_rate():
    price = {"input": 1.0, "output": 2.0, "cache_read": 0.1}

    inp, out, cached, usd = cost({"prompt_tokens": 1000, "completion_tokens": 500, "prompt_tokens_details": {"cached_tokens": 400}}, price)

    assert (inp, out, cached) == (1000, 500, 400) and usd == round((600 * 1.0 + 400 * 0.1 + 500 * 2.0) / 1e6, 6)


def test_a_trial_is_judged_scored_and_costed(tmp_path):
    tasks, job = make(tmp_path)
    chat = fake(all_yes())

    j = judge_trial(job / "t__1", tasks, chat)

    assert j.score == 1.0 and j.invalid == 0 and j.input_tokens == 1000 and j.cost_usd > 0
    assert chat.seen[0][1] == "z-ai/glm-5.3-flash"


def test_only_medium_and_hard_tasks_are_selected(tmp_path):
    tasks, job = make(tmp_path, task="E1-easy")

    assert select(job, r"^[MH]\d|^T1", None) == []
    tasks2, job2 = make(tmp_path / "b", task="T1-hanging")
    assert len(select(job2, r"^[MH]\d|^T1", None)) == 1


def test_the_command_prints_a_table_and_writes_the_answers(tmp_path, capsys):
    tasks, job = make(tmp_path)
    out = tmp_path / "out.json"

    assert main([str(tasks), str(job), "--out", str(out)], chat=fake(all_yes())) == 0

    assert "| t__1 | M1-thing | 1.00 |" in capsys.readouterr().out
    assert json.loads(out.read_text())[0]["answers"][0]["cite"] == "mod.py:5"


def test_dry_run_calls_no_model(tmp_path, capsys):
    tasks, job = make(tmp_path)

    def boom(*a, **k):
        raise AssertionError("model called")

    assert main([str(tasks), str(job), "--dry-run"], chat=boom) == 0
    assert "## Questions" in capsys.readouterr().out


def test_the_agent_code_is_only_read(tmp_path):
    tasks, job = make(tmp_path, code=NEW + "\nraise SystemExit('executed')\nopen('/tmp/anyeval-judge-ran', 'w')\n")

    judge_trial(job / "t__1", tasks, fake(all_yes()))

    assert not Path("/tmp/anyeval-judge-ran").exists()


def test_the_score_counts_only_the_reliable_questions_and_the_rest_is_reported_apart(tmp_path):
    tasks, job = make(tmp_path)
    answers = all_yes()
    answers[1]["answer"] = "no"  # question 2 is not among the reliable ones
    answers[0]["answer"] = "no"  # question 1 is

    j = judge_trial(job / "t__1", tasks, fake(answers))

    assert j.score == 0.8 and j.score_other == 0.75  # one no among five reliable answers, one among the four others (question 6 is not asked)


def test_neighbouring_unchanged_files_are_shown_as_context_but_not_citable(tmp_path):
    tasks, job = make(tmp_path)
    write(tasks / "M1-thing" / "environment" / "repo" / "util.py", "def helper():\n    return 1\n")
    write(job / "t__1" / "artifacts" / "app" / "util.py", "def helper():\n    return 1\n")
    write(tasks / "M1-thing" / "environment" / "repo" / "other" / "far.py", "x = 1\n")
    write(job / "t__1" / "artifacts" / "app" / "other" / "far.py", "x = 1\n")

    case = build_case(tasks / "M1-thing", job / "t__1" / "artifacts" / "app")
    text = prompt(case, RUBRIC)[1]["content"]

    assert list(case.context) == ["util.py"] and "def helper" in text and "do not cite" in text
    assert "util.py" not in case.line_counts and "far.py" not in text


def test_the_rubric_is_read_from_the_file():
    assert len(RUBRIC.questions) == 10 and RUBRIC.scored == (1, 3, 5, 8, 9) and RUBRIC.dropped == (6,)
    assert RUBRIC.asked == (1, 2, 3, 4, 5, 7, 8, 9, 10) and RUBRIC.pattern == r"^[MH]\d|^T1"


def test_the_rubric_is_found_next_to_the_tasks_unless_a_file_is_named(tmp_path):
    tasks, _ = make(tmp_path)
    assert find_rubric(tasks) == RUBRIC
    other = write(tmp_path / "mine.json", json.dumps({"questions": [{"number": 1, "text": "Is it fine?"}], "scored": [1], "dropped": [], "pattern": "^X"}))
    assert find_rubric(tasks, other).asked == (1,)


def test_a_missing_rubric_is_a_clear_error(tmp_path):
    with pytest.raises(SystemExit, match="judge.json"):
        find_rubric(tmp_path / "evals" / "tasks")


def test_a_rubric_that_scores_an_unknown_question_is_refused(tmp_path):
    bad = write(tmp_path / "bad.json", json.dumps({"questions": [{"number": 1, "text": "x"}], "scored": [2], "dropped": [], "pattern": "^X"}))
    with pytest.raises(SystemExit, match="scored"):
        load_rubric(bad)


def test_questions_option_replaces_the_questions_asked(tmp_path, capsys):
    tasks, job = make(tmp_path)
    mine = write(tmp_path / "mine.json", json.dumps({"questions": [{"number": 1, "text": "Is it tidy?"}], "scored": [1], "dropped": [], "pattern": "^M"}))
    assert main([str(tasks), str(job), "--dry-run", "--questions", str(mine)]) == 0
    out = capsys.readouterr().out
    assert "1. Is it tidy?" in out and "2. " not in out


def test_neighbouring_files_are_labelled_for_the_question_the_file_names(tmp_path):
    tasks, job = make(tmp_path)
    write(tasks / "M1-thing" / "environment" / "repo" / "util.py", "def helper():\n    return 1\n")
    write(job / "t__1" / "artifacts" / "app" / "util.py", "def helper():\n    return 1\n")
    case = build_case(tasks / "M1-thing", job / "t__1" / "artifacts" / "app")
    assert "context for question 2 only" in prompt(case, RUBRIC)[1]["content"]
    other = load_rubric(write(tmp_path / "other.json", json.dumps({"questions": [{"number": 1, "text": "Is it tidy?"}, {"number": 4, "text": "Is it small?"}], "scored": [1], "dropped": [], "context_question": 4, "pattern": "^X"})))
    assert "context for question 4 only" in prompt(case, other)[1]["content"]


def test_without_a_context_question_neighbouring_files_are_labelled_for_none(tmp_path):
    tasks, job = make(tmp_path)
    write(tasks / "M1-thing" / "environment" / "repo" / "util.py", "def helper():\n    return 1\n")
    write(job / "t__1" / "artifacts" / "app" / "util.py", "def helper():\n    return 1\n")
    case = build_case(tasks / "M1-thing", job / "t__1" / "artifacts" / "app")
    plain = load_rubric(write(tmp_path / "plain.json", json.dumps({"questions": [{"number": 1, "text": "Is it tidy?"}], "scored": [1], "dropped": [], "pattern": "^X"})))
    text = prompt(case, plain)[1]["content"]
    assert "## Neighbouring files, unchanged (context; do not cite them)" in text and "only" not in text.split("## Task")[0]


def test_a_context_question_that_is_not_in_the_file_is_refused(tmp_path):
    bad = write(tmp_path / "bad.json", json.dumps({"questions": [{"number": 1, "text": "x"}], "scored": [1], "dropped": [], "context_question": 7, "pattern": "^X"}))
    with pytest.raises(SystemExit, match="context_question"):
        load_rubric(bad)
