# anyeval

Tooling for evaluating coding-agent harnesses.

- [eval-trace](eval-trace/README.md): per-step timing and cost of an eval trial, loaded into a local MLflow.

## Compare arms

One Harbor job folder per arm:

```bash
python -m anyeval.compare jobs/plain jobs/other --html report.html
```

It prints pass rate, time, tokens and cost per arm, and passes per task. `--json` prints the same per trial, and `--html` also writes one self-contained page with a pass-rate-against-cost chart and a task-by-arm grid.

A verifier can record more than the reward: extra keys in Harbor's `rewards`, or files holding one number beside `reward.txt`. Each shows up by name, per trial and per arm, and counts as passed at 1 or more.
