# Task format (Harbor-style), one folder per task: tasks/<ID>-<slug>/
- instruction.md            what the agent sees (plain, states the goal and any public interface; no hints about the fix location unless the task is a rename-style change)
- task.toml                 copy tasks/E1-*/task.toml pattern: [metadata] difficulty, tags; agent timeout (easy 600s, medium 1200s, hard 2400s); verifier timeout 120s
- environment/Dockerfile    FROM python:3.12-slim; pip install pytest; WORKDIR /app; COPY repo/ /app/ ; git init + commit (so agents can diff)
- environment/repo/         the starting project (what the agent edits). NO tests that reveal the hidden ones; a small visible tests/ folder with 1-3 passing tests is fine
- tests/test.sh             cd /app && python -m pytest /tests -q -p no:cacheprovider; write 1 or 0 to /logs/verifier/reward.txt from pytest's exit code AND require the expected number of tests collected (count check)
- tests/test_hidden.py      hidden pytest tests (pytest only, never unittest); import from the project as the agent would; deterministic, no network, no sleeping > 1s
- solution/overlay/         files that, copied over environment/repo/, make the hidden tests pass (the reference solution; full replacements of changed files)
- solution/solve.sh         cp -r /solution/overlay/. /app/
Rules: stdlib only. Tests must fail on the untouched repo and pass with the overlay, check with ../validate.sh. Tests check behaviour, not code layout, except where the instruction demands a structure. Instructions must be unambiguous enough that every hidden test is derivable from them. Python 3.12.
