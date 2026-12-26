import json
from pathlib import Path

from anyeval.design_calibration import copies, main, on_target, planted, report, run, summarise
from anyeval.design_judge import Finding, parse_open
from test_design_judge import FIXTURE, write

BASE = "def keep(x):\n    return x\n"
OVERLAY = BASE + "\n\ndef pick(a):\n    return 1 if a else 2\n"
PATCH = """--- a/mod.py
+++ b/mod.py
@@ -3,4 +3,5 @@
 
 
 def pick(a):
+    unused = 1
     return 1 if a else 2

"""


def make(tmp_path: Path) -> Path:
    tasks = tmp_path / "tasks"
    write(tmp_path / "judge.json", FIXTURE.read_text())
    task = tasks / "M1-thing"
    write(task / "environment" / "repo" / "mod.py", BASE)
    write(task / "instruction.md", "Add pick to mod.py.\n")
    write(task / "solution" / "overlay" / "mod.py", OVERLAY)
    write(task / "quality" / "design" / "q9-unused-name.patch", PATCH)
    write(task / "quality" / "design" / "x-something.patch", PATCH)
    write(task / "quality" / "design" / "x-something.md", "A finding about it.\nA better choice.\n")
    return tasks


def judge_that_flags(patched_says="no", finding="none"):
    """A fake model: answers `patched_says` to question 9 when it sees the planted line, yes otherwise."""

    def chat(messages, model):
        text = messages[-1]["content"]
        answers = [{"q": q, "answer": ("no" if q == 9 and "unused = 1" in text else "yes"), "cite": "mod.py:5", "why": "w"} for q in range(1, 11)]
        if "unused = 1" in text:
            answers[8]["answer"] = patched_says
        open_ = {"finding": finding if "unused = 1" in text else "none", "cite": "mod.py:5", "better": "drop it"}
        return json.dumps({"answers": answers, "open": open_}), {"prompt_tokens": 1000, "completion_tokens": 100}

    return chat


def test_copies_are_the_reference_and_the_reference_with_each_patch(tmp_path):
    rows = list(copies(make(tmp_path), work=tmp_path / "w"))

    assert [(t, c, q) for t, c, q, _ in rows] == [("M1-thing", "clean", None), ("M1-thing", "q9-unused-name", 9), ("M1-thing", "x-something", None)]
    assert "unused = 1" not in json.dumps(rows[0][3].files) and "unused = 1" in json.dumps(rows[1][3].files)


def test_an_open_finding_needs_a_valid_citation():
    good = parse_open('{"open":{"finding":"a cache where data must be fresh","cite":"mod.py:5","better":"read it"}}', {"mod.py": 8})
    bad = parse_open('{"open":{"finding":"x","cite":"other.py:5"}}', {"mod.py": 8})
    none = parse_open('{"open":{"finding":"none"}}', {"mod.py": 8})

    assert good.raised and not bad.raised and not none.raised and isinstance(none, Finding)


def test_a_catch_is_a_no_on_the_patched_copy_and_a_false_alarm_a_no_on_the_clean_copy(tmp_path):
    records = run(make(tmp_path), {"m1": 3}, 1.0, judge_that_flags(finding="dead variable"))

    summary = summarise(records)
    q9 = summary["models"]["m1"]["questions"][9]
    assert (q9["catches"], q9["patched"], q9["false_alarms"], q9["flips"]) == (3, 3, 0, 0)  # one q9 copy x 3 repeats
    assert summary["models"]["m1"]["open"]["false_alarms"] == 0 and len(summary["models"]["m1"]["open"]["x_findings"]) == 3


def test_a_judge_that_flips_between_repeats_is_counted(tmp_path):
    calls = iter(range(100))

    def chat(messages, model):
        n = next(calls)
        answers = [{"q": q, "answer": "no" if q == 1 and n % 2 else "yes", "cite": "mod.py:5", "why": ""} for q in range(1, 11)]
        return json.dumps({"answers": answers}), {"prompt_tokens": 10, "completion_tokens": 10}

    summary = summarise(run(make(tmp_path), {"m1": 2}, 1.0, chat, workers=1))

    assert summary["models"]["m1"]["questions"][1]["flips"] == 3 and summary["models"]["m1"]["questions"][2]["flips"] == 0


def test_two_judges_that_differ_are_counted(tmp_path):
    def chat(messages, model):
        answers = [{"q": q, "answer": "yes" if model == "a" else "no", "cite": "mod.py:5", "why": ""} for q in range(1, 11)]
        return json.dumps({"answers": answers}), {"prompt_tokens": 10, "completion_tokens": 10}

    summary = summarise(run(make(tmp_path), {"a": 1, "b": 1}, 1.0, chat))

    assert summary["disagreements"] == summary["compared"] == 27


def test_the_budget_stops_the_calls_and_only_whole_repeats_are_compared(tmp_path):
    def chat(messages, model):
        return json.dumps({"answers": []}), {"prompt_tokens": 1_000_000, "completion_tokens": 0}  # $0.15 a call

    records = run(make(tmp_path), {"z-ai/glm-5.3-flash": 3}, 0.4, chat, workers=1)

    assert records == [] and summarise(records)["repeats"] == 0


def test_the_report_names_each_question_and_the_open_question(tmp_path):
    text = report(summarise(run(make(tmp_path), {"m1": 1}, 1.0, judge_that_flags())))

    assert "Q9 " in text and "Open question" in text


def test_dry_run_lists_calls_without_a_model(tmp_path, capsys):
    assert main([str(make(tmp_path)), "--models", "a,b=1", "--dry-run"]) == 0

    assert "3 copies, 4 judge-repeats = 12 calls" in capsys.readouterr().out


def test_a_model_can_get_fewer_repeats_than_another(tmp_path):
    records = run(make(tmp_path), {"a": 3, "b": 1}, 1.0, judge_that_flags())

    assert sum(r["model"] == "a" for r in records) == 9 and sum(r["model"] == "b" for r in records) == 3


def test_a_call_that_fails_is_recorded_and_the_run_goes_on(tmp_path):
    def chat(messages, model):
        if model == "bad":
            raise RuntimeError("HTTP 500")
        return json.dumps({"answers": []}), {"prompt_tokens": 10, "completion_tokens": 10}

    records = run(make(tmp_path), {"bad": 1, "good": 1}, 1.0, chat)

    assert len(records) == 6 and all("HTTP 500" in r["note"] for r in records if r["model"] == "bad")


def test_a_second_run_on_the_same_file_redoes_only_the_calls_that_failed(tmp_path):
    state = {"fail": True}

    def chat(messages, model):
        if state["fail"] and model == "b":
            raise RuntimeError("HTTP 429")
        return json.dumps({"answers": [{"q": q, "answer": "yes", "cite": "mod.py:5", "why": ""} for q in range(1, 11)]}), {"prompt_tokens": 10, "completion_tokens": 10}

    tasks, sink = make(tmp_path), tmp_path / "calls.jsonl"
    first = run(tasks, {"a": 1, "b": 1}, 1.0, chat, sink)
    state["fail"] = False
    second = run(tasks, {"a": 1, "b": 1}, 1.0, chat, sink)

    assert sum(bool(r["note"]) for r in first) == 3 and sum(bool(r["note"]) for r in second) == 0 and len(second) == 6
    assert len(sink.read_text().splitlines()) == 9  # 6 first time, 3 redone


def test_a_patched_copy_whose_clean_twin_failed_still_counts_as_patched(tmp_path):
    def chat(messages, model):
        if "unused = 1" not in messages[-1]["content"]:
            return "", {"prompt_tokens": 10, "completion_tokens": 10}  # the clean copy comes back empty
        return json.dumps({"answers": [{"q": q, "answer": "no", "cite": "mod.py:5", "why": ""} for q in range(1, 11)]}), {"prompt_tokens": 10, "completion_tokens": 10}

    q9 = summarise(run(make(tmp_path), {"m1": 1}, 1.0, chat))["models"]["m1"]["questions"][9]

    assert (q9["catches"], q9["patched"], q9["clean"]) == (1, 1, 0)


def test_patches_can_be_limited_by_name_and_the_clean_copy_stays(tmp_path):
    rows = list(copies(make(tmp_path), work=tmp_path / "w", patches_like="^q9-"))

    assert [c for _, c, _, _ in rows] == ["clean", "q9-unused-name"]


def test_planted_lines_are_the_lines_the_patch_changed_in_the_patched_copy(tmp_path):
    lines = planted(make(tmp_path), work=tmp_path / "w")

    assert lines[("M1-thing", "q9-unused-name")] == {"mod.py": {6}}  # `unused = 1` is line 6 of the patched file


def test_a_no_counts_as_the_right_catch_only_when_it_points_at_the_planted_lines():
    where = {"mod.py": {6}}

    assert on_target({"cite": "mod.py:6", "why": ""}, where)
    assert on_target({"cite": "mod.py:8", "why": ""}, where)  # two lines of slack
    assert on_target({"cite": "mod.py:1-7", "why": ""}, where)
    assert on_target({"cite": "`./mod.py:6`", "why": ""}, where)
    assert not on_target({"cite": "mod.py:1", "why": ""}, where)
    assert not on_target({"cite": "other.py:6", "why": ""}, where)
    assert on_target({"cite": "mod.py:1", "why": "dead code at mod.py:6"}, where)  # the reason names the line


def test_summary_counts_catches_under_the_old_rule_and_the_right_place_rule(tmp_path):
    tasks = make(tmp_path)
    where = planted(tasks, work=tmp_path / "w")

    def judge(cite):
        def chat(messages, model):
            answers = [{"q": q, "answer": "no" if q == 9 else "yes", "cite": cite, "why": "w"} for q in range(1, 11)]
            return json.dumps({"answers": answers}), {"prompt_tokens": 1, "completion_tokens": 1}

        return chat

    near = summarise(run(tasks, {"m": 2}, 1.0, judge("mod.py:6")), where)["models"]["m"]["questions"][9]
    far = summarise(run(tasks, {"m": 2}, 1.0, judge("mod.py:1")), where)["models"]["m"]["questions"][9]

    assert (near["catches"], near["right"], near["patched"]) == (2, 2, 2)
    assert (far["catches"], far["right"]) == (2, 0)
    assert "right place" in report(summarise(run(tasks, {"m": 1}, 1.0, judge("mod.py:6")), where))


def test_the_report_has_no_row_for_the_dropped_question(tmp_path):
    text = report(summarise(run(make(tmp_path), {"m1": 1}, 1.0, judge_that_flags())))

    assert "| Q6 " not in text and "| Q7 " in text
