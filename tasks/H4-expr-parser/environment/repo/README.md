# calc

A small calculator with a REPL (`python -m calc.cli`). The expression evaluator
(`calc/evaluator.py`) is the missing piece: it used to shell out to `eval()`,
which was removed for security reasons.
