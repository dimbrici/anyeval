# anyeval comparison rules

These rules cover how `anyeval.compare` counts cost, tokens and pass rate per arm.
They are checked by the property tests in `tests/test_compare_properties.py`.

## R1: Tokens come from the same totals files as cost

When every totals file of a trial can be read and holds numeric cost_usd, input_tokens and output_tokens, the trial's cost and token counts are the sums over those same files; when any of them lacks a numeric input_tokens or output_tokens, the trial's tokens come from result.json and the table counts the trial as main session only.

Kept in: `src/anyeval/compare.py`

Test: `tests/test_compare_properties.py`

## R2: A broken or incomplete totals file is shown as incomplete

A trial with a totals file that cannot be read or parsed, is not a JSON object, or lacks a numeric cost_usd, input_tokens or output_tokens is shown as incomplete for that measure, never as a full run-totals number: the measure falls back to result.json and the table does not count the trial as from run totals; a session that left no totals file at all cannot be detected.

Kept in: `src/anyeval/compare.py`

Test: `tests/test_compare_properties.py`

## R3: Order does not change an arm's numbers and adding a session never lowers them

Reordering a trial's totals files or an arm's trials leaves the arm's counts, pass rate, median agent time, token sums and cost unchanged, and adding a totals file with numeric, non-negative cost and token counts to a trial whose cost and tokens already come from run totals never lowers the arm's token sums or cost.

Kept in: `src/anyeval/compare.py`

Test: `tests/test_compare_properties.py`

## R4: The pass rate counts only graded trials

An arm's pass rate equals the number of pass trials divided by the number of pass and fail trials, leaving out not-run and not-graded trials, and is None when no trial is graded.

Kept in: `src/anyeval/compare.py`

Test: `tests/test_compare_properties.py`
