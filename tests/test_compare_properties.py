"""Property tests for the rules in .planning/spec/SPEC.md.

Each test name starts with the id of the rule it covers.
"""
from __future__ import annotations

import json
import math
import shutil
import tempfile
from pathlib import Path

from hypothesis import example, given, settings, strategies as st

from anyeval.compare import compare_arms, render_markdown, summarize_arm

FIXTURES = Path(__file__).parent / "fixtures" / "verdict"
USAGE = (200, 20)
COST = 0.013  # what result.json says for the main session


def make_arm(root: Path, trials: list[tuple[str, list[str]]]) -> Path:
    """Make an arm with one pass-mock trial per (name, totals file texts) pair."""
    arm = root / "arm"
    arm.mkdir(parents=True)
    for name, files in trials:
        path = arm / name
        shutil.copytree(FIXTURES / "pass-mock", path)
        result_path = path / "result.json"
        result = json.loads(result_path.read_text())
        result["agent_result"]["n_input_tokens"] = USAGE[0]
        result["agent_result"]["n_output_tokens"] = USAGE[1]
        result["agent_result"]["cost_usd"] = COST
        result_path.write_text(json.dumps(result))
        spans = path / "agent" / "spans"
        spans.mkdir(parents=True, exist_ok=True)
        for number, text in enumerate(files):
            (spans / f"{number:03d}-session.totals.json").write_text(text)
    return arm


def is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def record(text: str) -> dict | None:
    try:
        value = json.loads(text)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def file_completeness(text: str) -> tuple[bool, bool]:
    """(cost is a number, both token counts are numbers) for one totals file."""
    value = record(text)
    if value is None:
        return False, False
    cost_ok = is_number(value.get("cost_usd"))
    tokens_ok = is_number(value.get("input_tokens")) and is_number(value.get("output_tokens"))
    return cost_ok, tokens_ok


def totals_expectation(files: list[str]) -> tuple[bool, bool]:
    parts = [file_completeness(text) for text in files]
    return (
        bool(files) and all(cost_ok for cost_ok, _ in parts),
        bool(files) and all(tokens_ok for _, tokens_ok in parts),
    )


def arm_cell(text: str, column: str) -> str:
    lines = [line for line in text.splitlines() if line.startswith("|")]
    header = [cell.strip() for cell in lines[0].strip("|").split("|")]
    row = next(line for line in lines[2:] if line.startswith("| arm |"))
    cells = [cell.strip() for cell in row.strip("|").split("|")]
    return cells[header.index(column)]


def totals_cell(ok: bool, incomplete: bool, trials: int = 1) -> str:
    cell = f"{int(ok)}/{trials}"
    return f"{cell}, {int(incomplete)} incomplete" if incomplete else cell


count = st.integers(min_value=0, max_value=10_000)
cost_number = st.integers(min_value=0, max_value=1_000)  # integer cents keep sums exact
complete = st.fixed_dictionaries(
    {"cost_usd": cost_number, "input_tokens": count, "output_tokens": count}
)
complete_text = complete.map(json.dumps)
mixed_file = st.one_of(
    complete,
    st.fixed_dictionaries({"cost_usd": cost_number}),
    st.fixed_dictionaries({"input_tokens": count, "output_tokens": count}),
    st.fixed_dictionaries({"cost_usd": cost_number, "input_tokens": count}),
).map(json.dumps)


@settings(max_examples=60, deadline=None)
@given(files=st.lists(mixed_file, min_size=1, max_size=4))
@example(files=[
    '{"cost_usd": 1, "input_tokens": 1, "output_tokens": 1}',
    '{"cost_usd": 2, "input_tokens": 2, "output_tokens": 2}',
])
@example(files=[
    '{"cost_usd": 1, "input_tokens": 1, "output_tokens": 1}',
    '{"input_tokens": 2, "output_tokens": 2}',
])
def test_r1_tokens_come_from_the_same_files_as_cost(files):
    with tempfile.TemporaryDirectory() as tmp:
        arm = make_arm(Path(tmp), [("a", files)])
        summary = summarize_arm(arm)
        row = summary.trials_detail[0]
        cost_ok, tokens_ok = totals_expectation(files)
        records = [record(text) for text in files]
        if tokens_ok:
            assert row.token_source == "run-totals"
            assert row.input_tokens == summary.input_tokens == sum(r["input_tokens"] for r in records)
            assert row.output_tokens == summary.output_tokens == sum(r["output_tokens"] for r in records)
            if cost_ok:
                assert row.cost_source == "run-totals"
                assert row.cost_usd == sum(r["cost_usd"] for r in records)
        else:
            assert row.token_source == "result"
            assert (row.input_tokens, row.output_tokens) == USAGE
        if not cost_ok:
            assert row.cost_source == "result"
            assert row.cost_usd == COST
        text = render_markdown(compare_arms([arm]))
        assert "main session only" in text
        assert arm_cell(text, "tokens from run totals") == totals_cell(tokens_ok, not tokens_ok)
        assert arm_cell(text, "cost from run totals") == totals_cell(cost_ok, not cost_ok)


bad_value = st.one_of(
    st.none(),
    st.just("12"),
    st.just(True),
    st.just([1]),
    st.sampled_from([float("nan"), float("inf"), float("-inf")]),
)
defective_text = st.one_of(
    st.sampled_from([
        "half a fi", "{", "[1, 2]", "42",
        '{"cost_usd": NaN, "input_tokens": 1, "output_tokens": 1}',
        '{"cost_usd": 1, "input_tokens": Infinity, "output_tokens": 1}',
    ]),
    st.builds(lambda c, i: json.dumps({"cost_usd": c, "input_tokens": i}), cost_number, count),
    st.builds(lambda i, o: json.dumps({"input_tokens": i, "output_tokens": o}), count, count),
    st.builds(
        lambda c, i, o: json.dumps({"cost_usd": c, "input_tokens": i, "output_tokens": o}),
        cost_number, count, bad_value,
    ),
    st.builds(
        lambda c, i, o: json.dumps({"cost_usd": c, "input_tokens": i, "output_tokens": o}),
        bad_value, count, count,
    ),
)
defective_files = st.tuples(
    defective_text, st.lists(complete_text, max_size=2)
).map(lambda pair: [pair[0], *pair[1]])


@settings(max_examples=60, deadline=None)
@given(files=defective_files)
@example(files=["half a fi"])
@example(files=[
    "half a fi",
    '{"cost_usd": 1, "input_tokens": 1, "output_tokens": 1}',
])
@example(files=["[1, 2]"])
@example(files=['{"cost_usd": NaN, "input_tokens": 1, "output_tokens": 1}'])
@example(files=['{"cost_usd": Infinity, "input_tokens": 1, "output_tokens": 1}'])
@example(files=['{"cost_usd": -Infinity, "input_tokens": 1, "output_tokens": 1}'])
@example(files=['{"cost_usd": 1, "input_tokens": NaN, "output_tokens": 1}'])
@example(files=['{"cost_usd": 1, "input_tokens": Infinity, "output_tokens": 1}'])
@example(files=['{"cost_usd": 1, "input_tokens": -Infinity, "output_tokens": 1}'])
@example(files=['{"cost_usd": 1, "input_tokens": 1, "output_tokens": NaN}'])
@example(files=['{"cost_usd": 1, "input_tokens": 1, "output_tokens": Infinity}'])
@example(files=['{"cost_usd": 1, "input_tokens": 1, "output_tokens": -Infinity}'])
def test_r2_a_broken_or_incomplete_totals_file_is_reported_incomplete(files):
    with tempfile.TemporaryDirectory() as tmp:
        arm = make_arm(Path(tmp), [("a", files)])
        summary = summarize_arm(arm)
        row = summary.trials_detail[0]
        cost_ok, tokens_ok = totals_expectation(files)
        assert not (cost_ok and tokens_ok)
        assert row.token_source == ("run-totals" if tokens_ok else "result")
        assert row.cost_source == ("run-totals" if cost_ok else "result")
        if not tokens_ok:
            assert (row.input_tokens, row.output_tokens) == USAGE
        if not cost_ok:
            assert row.cost_usd == COST
        text = render_markdown(compare_arms([arm]))
        assert arm_cell(text, "tokens from run totals") == totals_cell(tokens_ok, not tokens_ok)
        assert arm_cell(text, "cost from run totals") == totals_cell(cost_ok, not cost_ok)
        assert "main session only" in text


@settings(max_examples=50, deadline=None)
@given(sessions=st.lists(complete_text, min_size=1, max_size=4), extra=complete_text)
@example(
    sessions=['{"cost_usd": 1, "input_tokens": 1, "output_tokens": 1}'],
    extra='{"cost_usd": 0, "input_tokens": 0, "output_tokens": 0}',
)
def test_r3_order_of_files_and_trials_does_not_change_arm_numbers_and_adding_a_session_never_lowers_them(
    sessions, extra
):
    def metrics(arm: Path):
        summary = summarize_arm(arm)
        return (
            summary.counts,
            summary.pass_rate,
            summary.median_agent_seconds,
            summary.input_tokens,
            summary.output_tokens,
            summary.cost_usd,
        )

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        in_order = make_arm(root / "in-order", [("a", sessions)])
        files_reversed = make_arm(root / "files-reversed", [("a", list(reversed(sessions)))])
        assert metrics(in_order) == metrics(files_reversed)

        two = make_arm(root / "two", [("a", sessions), ("b", [extra])])
        trials_swapped = make_arm(root / "trials-swapped", [("a", [extra]), ("b", sessions)])
        assert metrics(two) == metrics(trials_swapped)

        before = summarize_arm(in_order)
        more = make_arm(root / "more", [("a", sessions + [extra])])
        after = summarize_arm(more)
        assert after.input_tokens >= before.input_tokens
        assert after.output_tokens >= before.output_tokens
        assert after.cost_usd >= before.cost_usd
        records = [record(text) for text in sessions + [extra]]
        assert after.input_tokens == sum(r["input_tokens"] for r in records)
        assert after.output_tokens == sum(r["output_tokens"] for r in records)


VERDICTS = {
    "pass": "pass-mock",
    "fail": "fail-wrong-output",
    "not-run": "agent-timeout",
    "not-graded": "no-reward-file",
}


@settings(max_examples=40, deadline=None)
@given(verdicts=st.lists(st.sampled_from(sorted(VERDICTS)), max_size=6))
@example(verdicts=["not-graded"])
@example(verdicts=["not-run", "not-graded"])
@example(verdicts=["pass", "not-graded"])
def test_r4_pass_rate_counts_only_graded_trials(verdicts):
    with tempfile.TemporaryDirectory() as tmp:
        arm = Path(tmp) / "arm"
        arm.mkdir()
        for number, verdict in enumerate(verdicts):
            shutil.copytree(FIXTURES / VERDICTS[verdict], arm / f"t{number:02d}")
        summary = summarize_arm(arm)
        passed = verdicts.count("pass")
        graded = passed + verdicts.count("fail")
        expected = passed / graded if graded else None
        assert summary.pass_rate == expected
        assert summary.counts == {name: verdicts.count(name) for name in VERDICTS}
