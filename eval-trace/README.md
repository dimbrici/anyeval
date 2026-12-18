# eval-trace

Local tooling for evals of the black-museum harness (dimbrici/black-museum): it shows one eval
trial as one trace in MLflow on your own machine, so you can see where the trial spent time and
money. It lives here, not in the harness, so `bm` never installs it.

The steps themselves (each session, agent run, turn, model call and tool call) are recorded by
[pi-meter](https://github.com/dimbrici/pi-meter) 0.3.0 or later, as standard OpenTelemetry
spans. This tool adds only the trial around them: one root span that every session of the
trial hangs under.

## How it fits

```text
trial "task-3 run 1"            <- root span, written by trial.ts
├── invoke_agent orchestrator   <- pi-meter, one per pi session
│   └── agent run
│       └── turn 1
│           ├── chat <model>
│           └── execute_tool orch_dispatch
└── invoke_agent worker-1       <- another pane, same folder, same trace
    └── ...
```

pi-meter joins the trace named in its spans folder's `trace-context` file. `trial.ts start`
writes that file before any session starts, naming the trial's root span, so every session that
writes into the folder becomes a child of the trial. No session needs an environment variable
from the one that started it, so this works for sessions in other terminal panes too.

## How to

1. Start MLflow 3.6 or later:

   ```bash
   pip install 'mlflow>=3.6'
   mlflow server --backend-store-uri sqlite:///mlflow.db --port 5000
   ```

2. Give the eval its own pi config (`PI_CODING_AGENT_DIR`) and install pi-meter into it. Every
   session with that config loads it, including workers started in other panes.

3. Open the trial. The folder is pi-meter's spans folder, `<agent dir>/meter-spans/`, which every
   session using that config writes into:

   ```bash
   eval-trace/trial.ts start "$PI_CODING_AGENT_DIR/meter-spans" --name "task-3 run 1"
   ```

   It prints `PI_METER_SPANS_DIR` and `TRACEPARENT` exports. You only need them for a session
   that cannot see the folder (another machine, say): give it the `TRACEPARENT`. Sessions that
   see the folder need nothing.

4. Run the trial. Sessions that have `OTEL_EXPORTER_OTLP_ENDPOINT` and
   `OTEL_EXPORTER_OTLP_HEADERS=x-mlflow-experiment-id=<id>` send their spans as they go. Every
   other session, and any send that fails, leaves `*.otlp.jsonl` files in the folder.

5. Close the trial:

   ```bash
   eval-trace/trial.ts end "$PI_CODING_AGENT_DIR/meter-spans"
   ```

   It sends the root span, then every `*.otlp.jsonl` file, and renames each sent file to
   `*.otlp.jsonl.sent`. Options: `--tracking-uri` (default `$MLFLOW_TRACKING_URI`, else
   `http://localhost:5000`), `--experiment` (default `bm-eval`, created if missing),
   `--run-id`. If MLflow refuses something, fix it and run `end` again: the root span is not
   sent twice, and only files not yet renamed are sent.

6. Move the folder away before the next trial (`start` refuses a folder that already holds a
   trace), then open `http://localhost:5000`, experiment `bm-eval`, tab Traces.

Both commands need Node 22.18 or later (they run TypeScript directly, no build step).

## What the folder holds

| file | written by | what |
| --- | --- | --- |
| `trace-context` | `trial.ts start` | the trial's W3C traceparent, `00-<trace id>-<root span id>-01` |
| `trial.json` | `trial.ts start`, `end` | trial name, ids, start time, and whether the root span was sent |
| `<pid>-<session>.otlp.jsonl` | pi-meter | spans not sent live, one OTLP export request per line |
| `*.otlp.jsonl.sent` | `trial.ts end` | the same file after it was sent |

Tests: `npm test`
