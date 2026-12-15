# eval-trace

Local tooling for evals of the black-museum harness (dimbrici/black-museum): it loads where an eval trial spent time and money into MLflow on your own machine. It lives here, not in the harness, so `bm` never installs it. The spans themselves are written by [pi-meter](https://github.com/dimbrici/pi-meter); this tool only reads them.

## How to

1. Install and start MLflow:

   ```bash
   pip install 'mlflow>=3.6'
   mlflow server --backend-store-uri sqlite:///mlflow.db --port 5000
   ```

2. Install [pi-meter](https://github.com/dimbrici/pi-meter) (a version with step spans) into the isolated pi config the eval uses (its agent dir, `PI_CODING_AGENT_DIR`). Every session with that config loads it, including workers started in other panes.
3. Turn spans on: create the directory `<that agent dir>/meter-spans/`. `PI_METER_SPANS_DIR` also works, but only for processes that inherit it. One folder is one trial: give each trial its own pi config, or move the folder away before the next trial.
4. Run the eval. Each trial writes `*.spans.jsonl` files into one span folder.
5. Import (one MLflow trace per directory):

   ```bash
   eval-trace/import-traces.ts DIR [DIR ...] [--summary]
   ```

   This needs Node 22.18 or later (it runs TypeScript directly, no build step). Options: `--tracking-uri` (default `$MLFLOW_TRACKING_URI`, else `http://localhost:5000`), `--experiment` (default `bm-eval`, created if missing), `--run-id`, `--dry-run` (print the OTLP JSON, send nothing).
6. Open `http://localhost:5000`, experiment `bm-eval`, tab Traces.

## What `--summary` shows

Per trial directory, one row per session (wall seconds, seconds in model calls, tools and checks, and model cost in dollars), a total row, the trial wall time, and the 10 slowest tool/check spans. Nested tool spans are not double counted. A worker session that ran inside an orchestrator tool call gets its own row; the orchestrator's row counts only its own model calls. A tool's seconds are wall time, so `orch_dispatch` or `orch_merge_back` includes the waiting it did.

## Who writes the spans

- pi-meter: one file per pi session, `<dir>/<pid>-<sessionId>.spans.jsonl`, with session, agent run, turn, model call and tool call spans. It sets `PI_METER_SPANS_DIR` for the process, so everything the session starts writes into the same folder. The `agent` attribute of a session span is the name pi-meter uses for the session (the herdr agent name, else `session-<id>`).
- Anything else may append `check` spans with `parent: null` to `<dir>/helpers.spans.jsonl`; the importer nests them by time. Nothing writes that file yet: the merge battery shows as one `orch_merge_back` tool span.

## Span format

JSON Lines, one span per line, written when the span ends:

```json
{"trace": "<32 hex>", "span": "<16 hex>", "parent": "<16 hex> or null",
 "name": "...", "kind": "session|agent|turn|llm|tool|check",
 "start": 1765800000000, "end": 1765800001234, "attrs": {}}
```

`start` and `end` are epoch milliseconds. `attrs` holds flat string, number or boolean values:

| kind | attrs |
| --- | --- |
| session | `agent`, `session_id`, `cwd` |
| turn | `turn_index` |
| llm | `model`, `provider`, `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_write_tokens`, `cost_usd`, `stop_reason`, `error` |
| tool | `tool`, `tool_call_id`, `parent_tool_call_id`, `is_error` |
| check | `command`, `exit_code`, `phase` (`pre` or `post`), `package`, `helper` |

A span still open when its session shut down carries `closed_at_shutdown: true`. The importer gives every span of a folder one trace id, adds a `trial <folder>` root, and nests a span with no known parent under the innermost tool span that contains it in time, else under the root.

Tests: `npm test`
