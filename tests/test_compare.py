import json
import shutil
from pathlib import Path

import pytest

from anyeval.compare import compare_arms, main, render_markdown, summarize_arm

FIXTURES = Path(__file__).parent / "fixtures" / "verdict"


def job(tmp_path: Path, name: str, trials: dict[str, str], *, task_of=None) -> Path:
    """A Harbor job folder holding copies of real trial records, one per trial name."""
    root = tmp_path / name
    for trial, fixture in trials.items():
        shutil.copytree(FIXTURES / fixture, root / trial)
        if task_of:
            path = root / trial / "result.json"
            result = json.loads(path.read_text())
            result["task_name"] = task_of[trial]
            path.write_text(json.dumps(result))
    (root / "config.json").write_text("{}")  # job files sit beside the trial folders
    return root


def test_an_arm_counts_each_verdict_and_rates_only_graded_trials(tmp_path):
    arm = job(tmp_path, "plain", {"a": "pass-mock", "b": "fail-wrong-output", "c": "agent-timeout", "d": "no-reward-file"})

    summary = summarize_arm(arm)

    assert summary.name == "plain"
    assert summary.counts == {"pass": 1, "fail": 1, "not-run": 1, "not-graded": 1}
    assert summary.trials == 4
    assert summary.pass_rate == 0.5  # 1 pass out of 2 graded; not-run and not-graded don't count


def test_an_arm_with_nothing_graded_has_no_pass_rate(tmp_path):
    assert summarize_arm(job(tmp_path, "broken", {"a": "agent-timeout"})).pass_rate is None


def test_an_arm_adds_up_tokens_and_times_the_agent(tmp_path):
    summary = summarize_arm(job(tmp_path, "plain", {"a": "pass-mock", "b": "pass-mock"}))
    assert summary.input_tokens == 400
    assert summary.output_tokens == 40
    assert summary.cost_usd is None  # the mock model reports no cost
    assert summary.median_agent_seconds == pytest.approx(0.66, abs=0.01)


def test_arms_are_compared_task_by_task(tmp_path):
    plain = job(tmp_path, "plain", {"a1": "pass-mock", "a2": "fail-wrong-output"}, task_of={"a1": "t1", "a2": "t2"})
    bm = job(tmp_path, "bm", {"b1": "pass-mock", "b2": "pass-mock"}, task_of={"b1": "t1", "b2": "t2"})

    comparison = compare_arms([plain, bm])

    assert [arm.name for arm in comparison.arms] == ["plain", "bm"]
    assert comparison.by_task == {"t1": {"plain": "1/1", "bm": "1/1"}, "t2": {"plain": "0/1", "bm": "1/1"}}


def test_markdown_shows_one_row_per_arm_and_one_per_task(tmp_path):
    plain = job(tmp_path, "plain", {"a1": "pass-mock"}, task_of={"a1": "t1"})
    text = render_markdown(compare_arms([plain]))
    assert "| plain | 1 | 1 | 0 | 0 | 0 | 100% |" in text
    assert "| t1 | 1/1 |" in text


def test_main_prints_json_on_request(tmp_path, capsys):
    plain = job(tmp_path, "plain", {"a1": "pass-mock"})
    assert main([str(plain), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["arms"][0]["name"] == "plain"
    assert out["arms"][0]["trials_detail"][0]["verdict"] == "pass"


def test_main_refuses_a_folder_with_no_trials(tmp_path, capsys):
    (tmp_path / "empty").mkdir()
    assert main([str(tmp_path / "empty")]) == 2
    assert "no trials" in capsys.readouterr().err



def meter(trial: Path, orchestrator_cost: float, run_totals: list[float]) -> None:
    """Harbor's usage covers the main session; pi-meter leaves one totals file per session."""
    path = trial / "result.json"
    result = json.loads(path.read_text())
    result["agent_result"]["cost_usd"] = orchestrator_cost
    path.write_text(json.dumps(result))
    spans = trial / "agent" / "spans"
    spans.mkdir(parents=True, exist_ok=True)
    for number, cost in enumerate(run_totals):
        used = {"trace_id": "t", "cost_usd": cost, "model_calls": 1, "tool_errors": 0, "waiting_s": 0}
        (spans / f"{number}-session.totals.json").write_text(json.dumps(used))


def test_cost_counts_every_session_of_the_run(tmp_path):
    bm = job(tmp_path, "bm", {"a": "pass-mock"})
    meter(bm / "a", orchestrator_cost=0.06, run_totals=[0.06, 0.03, 0.01])

    summary = summarize_arm(bm)

    assert summary.cost_usd == pytest.approx(0.10)
    assert summary.trials_detail[0].cost_source == "run-totals"


def test_cost_falls_back_to_harbors_usage_without_run_totals(tmp_path):
    old = job(tmp_path, "old", {"a": "pass-mock", "b": "pass-mock"})
    meter(old / "a", orchestrator_cost=0.06, run_totals=[])
    meter(old / "b", orchestrator_cost=0.02, run_totals=[])
    (old / "b" / "agent" / "spans" / "1-session.totals.json").write_text("half a fi")

    summary = summarize_arm(old)

    assert summary.cost_usd == pytest.approx(0.08)
    assert [row.cost_source for row in summary.trials_detail] == ["result", "result"]


def test_markdown_says_how_many_trials_were_costed_from_run_totals(tmp_path):
    bm = job(tmp_path, "bm", {"a": "pass-mock", "b": "pass-mock"})
    meter(bm / "a", orchestrator_cost=0.06, run_totals=[0.06, 0.04])
    meter(bm / "b", orchestrator_cost=0.02, run_totals=[])

    text = render_markdown(compare_arms([bm]))

    assert "| 0/2, 1 incomplete | 0.1200 | 1/2 |" in text
    assert "main session only" in text


def run_totals(trial: Path, sessions: list[dict[str, object]]) -> None:
    """pi-meter's totals files, one per session, with whatever fields the test needs."""
    spans = trial / "agent" / "spans"
    spans.mkdir(parents=True, exist_ok=True)
    for number, fields in enumerate(sessions):
        (spans / f"{number}-session.totals.json").write_text(json.dumps(fields))


RUN_TOTALS_FIXTURES = Path(__file__).parent / "fixtures" / "run-totals"


def test_tokens_count_every_session_from_real_run_totals(tmp_path):
    arm = job(tmp_path, "bm", {"a": "pass-mock"})
    spans = arm / "a" / "agent" / "spans"
    spans.mkdir(parents=True, exist_ok=True)
    for path in RUN_TOTALS_FIXTURES.glob("*.totals.json"):
        shutil.copyfile(path, spans / path.name)  # byte for byte, as pi-meter wrote them

    row = summarize_arm(arm).trials_detail[0]

    assert (row.input_tokens, row.output_tokens) == (3056 + 1487, 45 + 3)
    assert row.cost_usd == pytest.approx(0.000297 + 0.000225)
    assert row.token_source == "run-totals"
    assert row.cost_source == "run-totals"


def test_tokens_count_every_session_of_the_run(tmp_path):
    bm = job(tmp_path, "bm", {"a": "pass-mock"})
    run_totals(bm / "a", [
        {"cost_usd": 0.06, "input_tokens": 200, "output_tokens": 20},
        {"cost_usd": 0.03, "input_tokens": 100, "output_tokens": 5},
        {"cost_usd": 0.01, "input_tokens": 50, "output_tokens": 1},
    ])

    summary = summarize_arm(bm)
    row = summary.trials_detail[0]

    assert (row.input_tokens, row.output_tokens) == (350, 26)
    assert (summary.input_tokens, summary.output_tokens) == (350, 26)
    assert row.token_source == "run-totals"


def test_tokens_fall_back_to_result_json_when_totals_hold_no_tokens(tmp_path):
    bm = job(tmp_path, "bm", {"a": "pass-mock"})
    meter(bm / "a", orchestrator_cost=0.06, run_totals=[0.06, 0.04])  # older pi-meter: cost only

    row = summarize_arm(bm).trials_detail[0]

    assert row.cost_source == "run-totals"
    assert (row.cost_usd, row.input_tokens, row.output_tokens) == (pytest.approx(0.10), 200, 20)
    assert row.token_source == "result"


def test_a_broken_or_incomplete_totals_file_is_never_a_full_number(tmp_path):
    bm = job(tmp_path, "bm", {"a": "pass-mock"})
    meter(bm / "a", orchestrator_cost=0.06, run_totals=[])
    spans = bm / "a" / "agent" / "spans"
    (spans / "0-session.totals.json").write_text(
        json.dumps({"cost_usd": 0.06, "input_tokens": 400, "output_tokens": 40}))
    (spans / "1-session.totals.json").write_text("half a fi")

    summary = summarize_arm(bm)
    row = summary.trials_detail[0]

    assert (row.cost_usd, row.input_tokens, row.output_tokens) == (pytest.approx(0.06), 200, 20)
    assert row.cost_source == "result"
    assert row.token_source == "result"
    text = render_markdown(compare_arms([bm]))
    assert "| 200/20 | 0/1, 1 incomplete | 0.0600 | 0/1, 1 incomplete |" in text
    assert "main session only" in text


def test_a_totals_file_without_one_token_count_makes_tokens_incomplete(tmp_path):
    bm = job(tmp_path, "bm", {"a": "pass-mock"})
    run_totals(bm / "a", [
        {"cost_usd": 0.06, "input_tokens": 200, "output_tokens": 20},
        {"cost_usd": 0.04, "input_tokens": 100},  # no output_tokens
    ])

    row = summarize_arm(bm).trials_detail[0]

    assert row.cost_source == "run-totals"  # cost is complete in both files
    assert row.token_source == "result"
    assert (row.input_tokens, row.output_tokens) == (200, 20)
    text = render_markdown(compare_arms([bm]))
    assert "| 200/20 | 0/1, 1 incomplete | 0.1000 | 1/1 |" in text


def test_markdown_says_how_many_trials_got_tokens_from_run_totals(tmp_path):
    bm = job(tmp_path, "bm", {"a": "pass-mock", "b": "pass-mock"})
    run_totals(bm / "a", [
        {"cost_usd": 0.06, "input_tokens": 200, "output_tokens": 20},
        {"cost_usd": 0.04, "input_tokens": 100, "output_tokens": 10},
    ])
    meter(bm / "b", orchestrator_cost=0.02, run_totals=[])  # old run: result.json only

    text = render_markdown(compare_arms([bm]))

    assert "tokens from run totals" in text
    assert "| 500/50 | 1/2 | 0.1200 | 1/2 |" in text


def test_a_trial_with_no_totals_file_is_not_counted_incomplete(tmp_path):
    bm = job(tmp_path, "bm", {"a": "pass-mock", "b": "pass-mock", "c": "pass-mock"})
    run_totals(bm / "a", [{"cost_usd": 0.06, "input_tokens": 300, "output_tokens": 30}])
    spans = bm / "c" / "agent" / "spans"
    spans.mkdir(parents=True)
    (spans / "0-session.totals.json").write_text("half a fi")

    summary = summarize_arm(bm)

    assert (summary.trials_detail[0].cost_incomplete, summary.trials_detail[0].token_incomplete) == (False, False)
    assert (summary.trials_detail[1].cost_incomplete, summary.trials_detail[1].token_incomplete) == (False, False)
    assert (summary.trials_detail[2].cost_incomplete, summary.trials_detail[2].token_incomplete) == (True, True)
    text = render_markdown(compare_arms([bm]))
    assert "| 700/70 | 1/3, 1 incomplete | 0.0600 | 1/3, 1 incomplete |" in text


def score(trial: Path, files: dict[str, str] | None = None, rewards: dict[str, float] | None = None) -> None:
    """Extra scores, as a verifier leaves them: more reward keys, or one-number files beside reward.txt."""
    if rewards:
        path = trial / "result.json"
        result = json.loads(path.read_text())
        result["verifier_result"]["rewards"].update(rewards)
        path.write_text(json.dumps(result))
    (trial / "verifier").mkdir(exist_ok=True)
    for name, text in (files or {}).items():
        (trial / "verifier" / name).write_text(text)


def test_a_trial_shows_every_extra_score_the_verifier_recorded(tmp_path):
    arm = job(tmp_path, "plain", {"a": "pass-mock"})
    score(arm / "a", files={"job.txt": "1\n", "rules.txt": "0\n", "reward.txt": "1\n", "test-stdout.txt": "3 passed\n"},
          rewards={"style": 0.5})

    assert summarize_arm(arm).trials_detail[0].scores == {"job": 1.0, "rules": 0.0, "style": 0.5}


def test_an_arm_counts_passes_per_score_over_graded_trials(tmp_path):
    arm = job(tmp_path, "plain", {"a": "pass-mock", "b": "fail-wrong-output", "c": "agent-timeout"})
    score(arm / "a", files={"job.txt": "1"})
    score(arm / "b", files={"job.txt": "0"})
    score(arm / "c", files={"job.txt": "1"})  # never ran, so it says nothing about the arm

    assert summarize_arm(arm).scores == {"job": "1/2"}


def test_scores_are_compared_per_task_with_na_where_a_task_has_none(tmp_path):
    plain = job(tmp_path, "plain", {"a1": "pass-mock", "a2": "pass-mock"}, task_of={"a1": "t1", "a2": "t2"})
    bm = job(tmp_path, "bm", {"b1": "pass-mock"}, task_of={"b1": "t1"})
    score(plain / "a1", files={"job.txt": "1"})

    comparison = compare_arms([plain, bm])

    assert comparison.scores_by_task == {
        "job": {"t1": {"plain": "1/1", "bm": "n/a"}, "t2": {"plain": "n/a", "bm": "n/a"}}
    }
    text = render_markdown(comparison)
    assert "| arm | job |" in text
    assert "| plain | 1/1 |" in text and "| bm | n/a |" in text
    assert "| t2 | n/a | n/a |" in text


def test_markdown_has_no_score_tables_when_no_verifier_recorded_one(tmp_path):
    comparison = compare_arms([job(tmp_path, "plain", {"a": "pass-mock"})])
    assert comparison.scores_by_task == {}
    assert "score" not in render_markdown(comparison).lower()
