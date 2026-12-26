In the `billing` package, the function `calc_total` in `billing/pricing.py` must be renamed to `compute_total`. Its behaviour does not change.

Do the whole rename:
- Rename the function definition to `compute_total` in `billing/pricing.py`.
- Update every caller so the package works with the new name. The callers are in `billing/invoice.py`, `billing/report.py` and `billing/cli.py`.
- The old name `calc_total` must not remain anywhere in the `billing` package: no alias, no leftover import, and no comment or docstring that mentions it.
- Keep these names and their behaviour unchanged: `TAX_RATE`, `build_invoice`, `daily_report` and `main`.

The tests in `tests/` must pass with `pytest`.
