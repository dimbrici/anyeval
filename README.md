# anyeval

Tooling for evaluating coding-agent harnesses.

- [eval-trace](eval-trace/README.md): per-step timing and cost of an eval trial, loaded into a local MLflow.
- [quality](#quality-scores): edge tests and planted faults, scored on a finished trial's saved `/app`. Never changes a reward.

## Quality scores

```bash
docker build -f eval/img/Dockerfile.quality -t anyeval-quality eval/img
python -m anyeval.quality path/to/tasks path/to/harbor/job [--json]
```

Per trial it prints `edge` (share of the task's extra hidden tests the agent's code passes) and `faults` (how many of the task's planted bugs the agent's own `agent_tests/` catch, counting only tests that pass on the reference). Tasks without a `quality/` folder show `n/a`. The folder layout is described in black-museum's `evals/SPEC.md`.

The agent's code and tests are untrusted, so every pytest run happens in a container with `--network none` and a read-only input. `--host` skips the container and exists only for trusted code such as reference solutions.
