"""Trial verdicts: pass | fail | not-run | not-graded.

Fixtures are real Harbor trial records (result.json + agent/pi.txt) from real runs.
Cases with no real record yet copy a real fixture and change one fact.
"""

import json
import shutil
from pathlib import Path

import pytest

from anyeval.verdict import judge_trial, parse_agent_end

FIXTURES = Path(__file__).parent / "fixtures" / "verdict"


@pytest.fixture
def variant(tmp_path):
    def make(name: str) -> Path:
        target = tmp_path / name
        shutil.copytree(FIXTURES / name, target)
        return target

    return make


def edit_result(trial: Path, change) -> None:
    path = trial / "result.json"
    result = json.loads(path.read_text())
    change(result)
    path.write_text(json.dumps(result))


def edit_pi(trial: Path, change) -> None:
    path = trial / "agent" / "pi.txt"
    path.write_text(change(path.read_text()))


def test_check_passes_and_agent_settled_normally_is_pass():
    assert judge_trial(FIXTURES / "pass-mock").verdict == "pass"


def test_check_fails_and_agent_settled_normally_is_fail():
    assert judge_trial(FIXTURES / "fail-wrong-output").verdict == "fail"


def test_real_model_says_done_but_check_fails_is_fail_with_stop_reason():
    record = judge_trial(FIXTURES / "fail-real-model")
    assert (record.verdict, record.stop_reason) == ("fail", "stop")


def test_agent_killed_by_timeout_is_not_run_even_though_scored_zero():
    record = judge_trial(FIXTURES / "agent-timeout")
    assert (record.verdict, record.reward) == ("not-run", 0)


def test_provider_error_with_exit_zero_is_not_run():
    record = judge_trial(FIXTURES / "provider-error-exit0")
    assert (record.verdict, record.stop_reason) == ("not-run", "error")
    assert "ENOTFOUND llmproxy" in record.reason


def test_last_turn_aborted_is_not_run_even_if_check_passed(variant):
    trial = variant("pass-mock")
    edit_pi(trial, lambda t: t.replace('"stopReason":"stop"', '"stopReason":"aborted"'))
    assert judge_trial(trial).verdict == "not-run"


def test_a_scored_pass_with_a_recorded_exception_is_not_graded(variant):
    trial = variant("pass-mock")
    edit_result(trial, lambda r: r.update(exception_info={"exception_type": "RuntimeError", "exception_message": "teardown"}))
    record = judge_trial(trial)
    assert (record.verdict, record.exception) == ("not-graded", "RuntimeError")


def test_settled_but_aborted_is_not_run(variant):
    trial = variant("pass-mock")
    edit_pi(trial, lambda t: t.replace('"aborted":false', '"aborted":true', 1))
    assert judge_trial(trial).verdict == "not-run"


def test_a_torn_last_line_does_not_hide_the_rest(variant):
    trial = variant("pass-mock")
    edit_pi(trial, lambda t: t + '{"type":"agent_')
    assert judge_trial(trial).verdict == "pass"


def test_settled_without_a_model_turn_lets_the_check_decide(variant):
    trial = variant("pass-mock")
    edit_pi(trial, lambda t: '{"type":"agent_settled","aborted":false}\n')
    record = judge_trial(trial)
    assert (record.verdict, record.stop_reason) == ("pass", None)


def test_no_pi_output_at_all_is_not_run(variant):
    trial = variant("pass-mock")
    shutil.rmtree(trial / "agent")
    assert judge_trial(trial).verdict == "not-run"


def test_verifier_could_not_start_is_not_graded():
    record = judge_trial(FIXTURES / "verifier-crashed")
    assert (record.verdict, record.exception) == ("not-graded", "ValueError")


def test_no_reward_file_is_not_graded():
    record = judge_trial(FIXTURES / "no-reward-file")
    assert (record.verdict, record.exception) == ("not-graded", "RewardFileNotFoundError")


def test_reward_marked_invalid_is_not_graded(variant):
    trial = variant("pass-mock")
    edit_result(trial, lambda r: r.update(reward_valid=False))
    assert judge_trial(trial).verdict == "not-graded"


def test_verifier_result_without_rewards_is_not_graded(variant):
    trial = variant("pass-mock")
    edit_result(trial, lambda r: r.update(verifier_result={"rewards": None}))
    assert judge_trial(trial).verdict == "not-graded"


def test_partial_credit_is_not_graded(variant):
    trial = variant("pass-mock")
    edit_result(trial, lambda r: r.update(verifier_result={"rewards": {"reward": 0.5}}))
    assert judge_trial(trial).verdict == "not-graded"


def test_missing_result_json_is_a_broken_record(variant):
    trial = variant("pass-mock")
    (trial / "result.json").unlink()
    with pytest.raises(FileNotFoundError, match="result.json"):
        judge_trial(trial)


def test_in_a_scripted_trial_only_the_last_turn_says_how_the_agent_stopped():
    marker = '{"type":"anyeval_turn","session":1,"turn":%d}\n'
    settled = '{"type":"agent_settled"}\n'
    assert parse_agent_end(marker % 1 + settled + marker % 2 + settled).settled
    assert not parse_agent_end(marker % 1 + settled + marker % 2).settled  # turn 2 was killed
