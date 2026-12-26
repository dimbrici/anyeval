# The pipeline totals are wrong

`ledgerflow` ingests transaction feeds (CSV and JSON), normalises them into a base currency, and aggregates totals. Finance reports that the numbers don't add up. For example, for these inputs

```
# feed.csv
id,date,account,category,amount,currency
1,2024-01-03,main,Food,19.99,USD
2,2024-01-05,main,Travel,120.00,EUR
3,2024-01-11,side,food,0.10,USD
4,2024-02-02,main,Food,0.20,USD
5,2024-01-20,side,Travel,45.50,GBP
```
```
# feed.json
[{"id":"j1","date":"2024-02-10","account":"main","category":"Travel","amount":"80.00","currency":"EUR"},
 {"id":"j2","date":"2024-01-15","account":"side","category":"Food","amount":"12.30","currency":"USD"}]
```

`python -m ledgerflow.cli feed.csv --json feed.json` prints

```
Report (USD) - 7 transactions
Category totals
  food           12.30
  travel        151.10
Month totals
  2024-01         12.30
  2024-02         93.31
Account totals
  main         93.31
  side         12.30
Grand total  313.29
```

The category, month and account totals clearly don't add up to the grand total, some categories seem to be missing entries, and larger real feeds show totals that drift by a few cents from what accounting computes by hand. Find and fix the problems so that the reported numbers are correct.

What "correct" means here:

- Money is exact decimal: amounts, rates and totals are `decimal.Decimal` (`Txn.amount`, `Report.grand_total` and the values of `Report.by_category/by_month/by_account` are `Decimal`). The rates in `currency.RATES` are exact decimals as written.
- `ingest_csv` / `ingest_json` return transactions in their **original** currency (upper-cased code), amounts parsed exactly (thousands separators in amounts are ignored as today). Currency conversion happens in exactly one place: the normalise stage.
- Normalise converts each transaction to the base currency once, as `amount * rate(currency) / rate(base)`, and rounds the result to cents (0.01) with **round-half-up** (half away from zero for negatives). Everything after that is a plain exact sum of those cent amounts.
- Every distinct category / month / account key appears exactly once in its dict with the sum over **all** its transactions, regardless of input order; dicts are ordered by key.
- Everything else (category clean-up, de-duplication by id with the first occurrence winning — CSV rows before JSON rows — the `Report` fields, the text report format and the CLI) keeps working as before.

Standard library only.
