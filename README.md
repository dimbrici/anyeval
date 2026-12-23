# anyeval

Tooling for evaluating coding-agent harnesses.

- [eval-trace](eval-trace/README.md): per-step timing and cost of an eval trial, loaded into a local MLflow.
- [quality](#quality-scores): edge tests and planted faults, scored on a finished trial's saved `/app`. Never changes a reward.

- [complexity](#complexity-scores): how much code a trial added and how tangled it is, next to the reference solution's numbers.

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
