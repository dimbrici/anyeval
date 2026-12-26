# Add `--json` output to `inventory list` and `inventory show`

Both read-only commands should accept a `--json` flag (given after the sub-command, e.g. `python -m inventory --db stock.json list --tag hw --json`). With the flag, the command prints **only** a single JSON document to stdout (nothing else on stdout) instead of the human-readable text.

**`list --json`** prints an object:

```json
{"count": 2, "total_value": 299.25, "items": [ <item>, <item> ]}
```

- `items` uses the same ordering and `--tag` filtering as the human output.
- `count` is `len(items)`; `total_value` is the sum of the item values, rounded to 2 decimals (as in the human "Total value" line). An empty result is `{"count": 0, "total_value": 0, "items": []}` (the number 0 may be `0` or `0.0`).

**`show SKU --json`** prints just one `<item>` object.

An `<item>` object has exactly these keys: `"sku"` (string), `"name"` (string), `"qty"` (integer), `"price"` (number), `"value"` (number, qty*price rounded to 2 decimals), `"tags"` (list of strings, empty list when none).

Requirements:

- Exit codes are unchanged. In particular `show` for an unknown SKU with `--json` still exits 1, prints the existing error message to **stderr**, and prints nothing to stdout.
- Without `--json`, output must be byte-for-byte what it is today.
- Non-ASCII names must round-trip through the JSON output.
- Existing tests under `tests/` must still pass. The `add` command is not affected.
