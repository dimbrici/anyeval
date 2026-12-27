# anyeval

Tooling for evaluating coding-agent harnesses.

**Start here: [Run your first comparison](docs/run-your-first-comparison.md)**, from a clean clone to a table of two arms.

- [quality](#quality-scores): edge tests and planted faults, scored on a finished trial's saved `/app`. Never changes a reward.
- [complexity](#complexity-scores): how much code a trial added and how tangled it is, next to the reference solution's numbers.
- [scripted trials](#scripted-multi-turn-and-multi-session-trials): several turns and several pi sessions in one trial, for long-context and memory harnesses.

## Compare arms

One Harbor job folder per arm:

```bash
python -m anyeval.compare jobs/plain jobs/other --html report.html
```

It prints pass rate, time, tokens and cost per arm, and passes per task. `--json` prints the same per trial, and `--html` also writes one self-contained page with a pass-rate-against-cost chart and a task-by-arm grid.

A verifier can record more than the reward: extra keys in Harbor's `rewards`, or files holding one number beside `reward.txt`. Each shows up by name, per trial and per arm, and counts as passed at 1 or more.

## Quality scores

```bash
docker build -f eval/img/Dockerfile.quality -t anyeval-quality eval/img
python -m anyeval.quality path/to/tasks path/to/harbor/job [--json]
```

Per trial it prints `edge` (share of the task's extra hidden tests the agent's code passes) and `faults` (how many of the task's planted bugs the agent's own `agent_tests/` catch, counting only tests that pass on the reference). Tasks without a `quality/` folder show `n/a`. The folder layout is described in black-museum's `evals/SPEC.md`.

The agent's code and tests are untrusted, so every pytest run happens in a container with `--network none` and a read-only input. `--host` skips the container and exists only for trusted code such as reference solutions.

## Complexity scores

```bash
python -m anyeval.complexity path/to/tasks path/to/harbor/job [--json]
```

Per trial: lines added plus removed, files changed, new functions, the highest and total cyclomatic complexity of new or changed functions, and lines copied inside the new code. Each is shown as `agent / reference (ratio)`. Tasks whose reference changes no Python code show `n/a`. The code is only parsed, never run, so it is safe on the host. There is no pass mark.

## Scripted multi-turn and multi-session trials

By default `anyeval.agents.pi:TracedPi` sends the task's instruction to pi once. A script replaces that with several turns, over one or more sessions, so a harness can be tested on a long conversation or on what it remembers from an earlier session.

`job.yaml`, two agents with the same script. `anyeval.compare` treats one job folder as one arm, so to compare them put each in its own job file:

```yaml
jobs_dir: jobs
n_concurrent_trials: 1
agent_timeout_multiplier: 3.0   # one timeout covers every turn
agents:
  - import_path: anyeval.agents.pi:TracedPi
    model_name: provider/model-name
    kwargs:
      version: "1.8.0"
      skip_install: true   # the eval-plain image has pi
      sessions_file: /opt/sessions.json
      pi_settings: {compaction: {reserveTokens: 16384}}
  - import_path: anyeval.agents.pi:TracedPi
    model_name: provider/model-name
    kwargs:
      version: "1.8.0"
      sessions_file: /opt/sessions.json
      extensions: /opt/memory-extension/index.ts
tasks:
  - path: path/to/task
```

The example above shows the options only. A job file that runs as it is: [examples/first-comparison/scripted.yaml](examples/first-comparison/scripted.yaml).

For `sessions_file`, put `sessions.json` in the task's `environment/` folder and add `COPY sessions.json /opt/sessions.json` to its Dockerfile. Every arm that runs the task then has the file, so use inline `sessions` when another arm must not see the script:

```json
{"sessions": [
  ["Project rule: indent with tabs.", "Correction: the tests run with `make test`, not pytest."],
  ["{instruction}"]
]}
```

| Option | Meaning |
|---|---|
| `sessions` | The script inline: a list of sessions, each a list of prompts. |
| `sessions_file` | A `.json` or YAML file in the container with `{"sessions": [...]}`. Set this or `sessions`, not both. |
| `between_sessions` | Shell commands run in the container between consecutive sessions (entry 0 runs after session 1 and before session 2). Blank entries are skipped; a failing command stops the trial. |
| `pi_settings` | Merged into pi's global `settings.json` before pi starts. Works with or without a script. [How it merges](#how-pi_settings-merges). |

### How `pi_settings` merges

The image's `settings.json` loads its packages, such as pi-meter and the model provider, so an arm adds to it:

- Objects merge key by key. `{compaction: {reserveTokens: 4000}}` changes that one value.
- `packages`, `extensions`, `skills`, `prompts` and `themes` are joined: the image's entries, then the arm's new ones.
- An arm's entry for a package the image already lists takes its place, so `npm:name@newer` changes the version. `npm:` and `git:` sources are matched without the version or ref; anything else must be written as the image writes it.
- Every other value, including other lists, is replaced by the arm's.

A `settings.json` in the image that is not a JSON object stops the trial.

How a script runs:

- `{instruction}` in a prompt stands for the task's own instruction. Without it, pi never sees that instruction.
- Turns of one session resume `agent/sessions/session-<N>.jsonl`. Each new session starts an empty file in the same working folder, so files and `.pi/` state stay and the transcript does not. Earlier sessions' transcripts, turn logs, `pi.txt`, and spans are stashed outside the container while later sessions run, then restored when the script finishes so later sessions cannot read earlier transcripts off disk.
- `agent/pi.txt` holds every turn, each after an `anyeval_turn` line, and `agent/pi-s<N>-t<M>.txt` holds one turn. `anyeval.verdict` judges how the last turn ended.
- The script stops at the first turn that crashes, times out or ends on a model provider error.
- Token and cost figures in `result.json` cover all sessions. No `agent/trajectory.json` is written.
- `max_turns` counts per turn, not per trial, and a turn that reaches it ends the script.

The agent under test can read a `sessions_file` in its container, later prompts included. Use `sessions` in `job.yaml` when it must not.

`anyeval.compare` takes cost and tokens from pi-meter's run totals, the sum over every session of the run, orchestrator and workers included. A broken or incomplete totals file is never skipped: that measure falls back to `result.json`, which covers the main session only, and the table counts the trial as incomplete in that measure's cell. A trial that left no totals file is not counted as incomplete. A session that left no totals file at all cannot be detected. Trials recorded with an older pi-meter hold cost but no token counts, so their cost comes from the run totals and their tokens from `result.json`; older pi-meter also leaves out compaction summary calls from pi-meter v0.5.1, the version `eval/img` pins.
