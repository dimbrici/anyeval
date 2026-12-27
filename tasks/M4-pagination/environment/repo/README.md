# tasklog

    python -m tasklog --db tasks.json list [--status open|done]
    python -m tasklog --db tasks.json add TITLE
    python -m tasklog --db tasks.json done ID

Exit codes: 0 ok, 1 runtime error (e.g. unknown id), 2 usage error. Errors go to stderr.
