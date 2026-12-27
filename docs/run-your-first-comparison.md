# Run your first comparison

From nothing to a table that compares two arms on one task. An **arm** is one setup of the agent under test: a model, a pi version, extensions, settings. The **task** is a folder with the instruction and hidden tests. Harbor runs each **trial** (one arm on one task) in Docker, and `anyeval.compare` puts the arms side by side.

Run every command from the root of the checkout, in one shell.

## 1. What you need

- Docker, running.
- [uv](https://docs.astral.sh/uv/) and git.
- A model API key. The example uses [Command Code](https://commandcode.ai); [other providers](#another-provider) need two edits.

**Docker must be able to see the checkout and the key file.** Docker Desktop and a default Colima share your home folder, so keep both inside it. A Colima VM with its own `mounts` list sees only those folders. A folder Docker cannot see shows up empty inside containers.

## 2. Install

```bash
git clone https://github.com/dimbrici/anyeval
cd anyeval
uv venv --python 3.13
uv pip install -e '.[harbor]'
```

## 3. The image

The task starts `FROM eval-plain`, the image with pi and pi-meter (which records cost and timing per step). You do not build it: the first run does, when Docker does not have it. That takes a few minutes and needs network.

To build it yourself instead:

```bash
docker build -t eval-plain -f eval/img/Dockerfile.plain eval/img
```

An existing image is never rebuilt. See [eval/img](../eval/img/README.md) to pick up a new version pin.

## 4. MLflow, where traces go

`anyeval.run` refuses to start without an OpenTelemetry endpoint. Start MLflow in a second terminal and leave it running:

```bash
uvx mlflow server --host 127.0.0.1 --port 5055 --allowed-hosts 'localhost:*,127.0.0.1:*,host.docker.internal:*'
```

`--allowed-hosts` matters. Trial containers reach your machine as `host.docker.internal`, and MLflow refuses that name by default, so the per-step spans would be lost. Port 5000, MLflow's own default, is taken by AirPlay on macOS.

Back in the first terminal:

```bash
export OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:5055
export OTEL_EXPORTER_OTLP_HEADERS=x-mlflow-experiment-id=0
```

On Linux, containers may not reach a server that listens on 127.0.0.1. Set `ANYEVAL_AGENT_OTLP_ENDPOINT` to an address they can reach.

## 5. The key

The code the agent writes and runs is untrusted, so the trial never gets your key. A small **key proxy** ([eval/proxy](../eval/proxy/compose.yaml)) runs beside each trial, holds the key and adds it to each model request. The trial only has a dummy.

Put your key in a file only you can read, without printing it or typing it into a command line:

```bash
install -m 600 /dev/null ~/.anyeval-key
```

Open the file in an editor and paste the key. Then:

```bash
export ANYEVAL_DIR="$PWD"
export ANYEVAL_KEY_FILE="$HOME/.anyeval-key"
export ANYEVAL_UPSTREAM=https://api.commandcode.ai/provider
```

The proxy appends each request's path to `ANYEVAL_UPSTREAM`.

## 6. Run both arms

The example is in [examples/first-comparison](../examples/first-comparison): the same small task, run by plain pi with one prompt ([plain.yaml](../examples/first-comparison/plain.yaml)) and by a scripted arm with two sessions and a compaction setting ([scripted.yaml](../examples/first-comparison/scripted.yaml)). `scripted.yaml` is the one to copy for multi-turn and multi-session trials: each list under `sessions` is one session, each string one turn. Both call your model, so both cost money: two short trials with a small model.

```bash
.venv/bin/python -m anyeval.run examples/first-comparison/plain.yaml
.venv/bin/python -m anyeval.run examples/first-comparison/scripted.yaml
```

## 7. Compare

```bash
.venv/bin/python -m anyeval.compare jobs/first-comparison/plain jobs/first-comparison/scripted
```

You get one row per arm, then passes per task. **One job folder is one arm**: give each arm its own job file and `job_name`. Two agents in one job would be counted together.

Each trial has a verdict:

| Verdict | Meaning |
|---|---|
| `pass` / `fail` | The agent finished and the hidden tests gave 1 / 0. |
| `not-run` | The agent never finished: timeout, crash, provider error. It does not count in the pass rate. |
| `not-graded` | The agent finished but the check gave no usable result. |

The `tokens from run totals` and `cost from run totals` columns should read `1/1` here. `0/1` means that measure covers the main session only, or nothing: pi-meter did not run, or its totals files are broken or incomplete. A cell reads `1/3, 1 incomplete` when one of three trials had broken or incomplete totals files for that measure; a trial with no totals file is not counted as incomplete.

Two lines during a run are expected: `LiteLLM could not resolve model` for a model it has no price list for (pi still runs it, so ignore the advice to set `OPENAI_BASE_URL`), and `anyeval did not build it` when you built `eval-plain` yourself.

Tokens and cost in the table are pi-meter's run totals: the sum over the totals files that every session of the run, orchestrator and workers, left in `agent/spans/`. A session that left no totals file at all cannot be detected. For a trial whose totals files are broken or incomplete for a measure, that measure falls back to `result.json`, which covers the main session only, and the trial is counted as incomplete in the matching cell.

A run finishing is not a trial passing. Read the table, and for anything odd read the trial's folder: `agent/pi.txt` (what pi did), `trial.log`, `exception.txt`.

**To run again**, delete the job folder or change `job_name`. Harbor resumes a job folder that exists, and does not repeat finished trials.

## Your own task

Copy `examples/first-comparison/fizzbuzz`:

```text
my-task/
├── instruction.md          what the agent is asked to do
├── task.toml               timeouts
├── environment/Dockerfile  FROM eval-plain:latest, then COPY the starting code into /app
└── tests/test.sh           writes 1 or 0 to /logs/verifier/reward.txt
```

The agent does not see `tests/`. Harbor mounts it at `/tests` after the agent has finished and runs `test.sh`, which must create `/logs/verifier` itself. `eval-plain` has `pytest`.

Check the task before you pay for a model. With your reference solution in a folder `solution/`, this must end with `1`; with the untouched starting code it must end with `0`:

```bash
docker run --rm -v "$PWD/solution:/app" -v "$PWD/my-task/tests:/tests:ro" eval-plain bash -c 'bash /tests/test.sh; cat /logs/verifier/reward.txt'
```

List the folder under `tasks:` in every arm's job file.

## Your own arms

Change `agents:` in a job file.

| Option | Use |
|---|---|
| `version`, `skip_install` | The pi version. `skip_install: true` uses the one in `eval-plain`; keep both as in the example. |
| `model_name` | `provider/model`. Keep it equal across arms unless the model is what you compare. |
| `extensions` | Paths of pi extensions inside the container. |
| `setup_command` | Runs in the container before pi, for example to install an extension. It needs network there. |
| `sessions`, `sessions_file` | [Several turns and sessions](../README.md#scripted-multi-turn-and-multi-session-trials) in place of one prompt. |
| `between_sessions` | Shell commands run in the container between consecutive scripted sessions (for example, to retire a session-1 fixture). |
| `pi_settings` | pi settings, [merged](../README.md#how-pi_settings-merges) into the image's. |

At the top level of a job file, `job_name` and `jobs_dir` decide the job folder.

Limits of scripted trials:

- Give a script inline with `sessions`. A `sessions_file` lives in the task's image, which every arm shares, so another arm's agent could read your later prompts.
- Do not use an extension's slash command (such as `/remember`) as a turn. The script ends there early.
- A Harbor prompt template, if you set one, wraps every turn, not only the first.
- In a multi-step Harbor task that resumes, a later step reuses the session files of the earlier one.
- Without `{instruction}` in some turn, the agent never sees the task.
- `max_turns` counts per turn, and `agent_timeout_multiplier` covers all turns together.

## Another provider

For a provider pi knows, such as Anthropic, you can skip the proxy. **The trial then holds your real key**, so do this only if you accept that the agent's code can read it. In each job file remove `extra_docker_compose` and `env`, and set `model_name` (for example `anthropic/<model>`). Then `export ANTHROPIC_API_KEY=...` before running.

Do not set a `*_BASE_URL` variable for this. With one, Harbor gives pi a separate settings folder, pi-meter is not loaded, and no cost is recorded.

This route is not covered by the example run above. Check the cost column after your first trial.

## When it fails

| You see | Cause |
|---|---|
| `set OTEL_EXPORTER_OTLP_ENDPOINT` | Step 4's exports are missing in this shell. |
| `set ANYEVAL_DIR` (or another `ANYEVAL_` name) | Step 5's exports are missing. |
| `llmproxy-1 exited (1)` | The proxy could not read its script or the key: Docker cannot see the folder (step 1). |
| every trial `not-run` | The model call failed. Read `agent/pi.txt`: wrong key, no credit, wrong model name. |
| no new trial, old numbers | The job folder already existed. |
| no per-step spans in MLflow | MLflow was started without `--allowed-hosts`. |
