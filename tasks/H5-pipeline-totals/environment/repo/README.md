# ledgerflow

Three-stage transaction pipeline: **ingest** (CSV / JSON feeds) -> **normalise**
(base currency, cleanup) -> **aggregate** (totals by category / month / account).

    python -m ledgerflow.cli feed.csv --json feed.json
