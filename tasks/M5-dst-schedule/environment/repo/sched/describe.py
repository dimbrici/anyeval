from datetime import datetime


def format_run(run: datetime) -> str:
    return run.strftime("%Y-%m-%d %H:%M %Z")


def format_runs(runs) -> str:
    return "\n".join(format_run(r) for r in runs)
