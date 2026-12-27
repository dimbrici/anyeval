# anyeval comparison rules

These rules cover how `anyeval.compare` counts cost, tokens and pass rate per arm.
They are checked by the property tests in `tests/test_compare_properties.py`.

## R1: Tokens come from the same totals files as cost

When every totals file of a trial can be read and holds numeric cost_usd, input_tokens and output_tokens, the trial's cost and token counts are the sums over those same files; when any of them lacks a numeric input_tokens or output_tokens, the trial's tokens come from result.json and the table counts the trial as main session only.

Kept in: `src/anyeval/compare.py`
Test: `tests/test_compare_properties.py`

## R2: A broken or incomplete totals file is shown as incomplete

A trial with totals files where one cannot be read or parsed, is not a JSON object, or lacks a finite numeric cost_usd, input_tokens or output_tokens for a measure is never counted as from run totals for that measure, comes from result.json for it, and adds one to the N of the arm table's corresponding "X/Y, N incomplete" cell; a trial with no totals file is counted in X/Y as not from run totals but not in N, and a session that left no file at all cannot be detected.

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
