from typing import Iterable

from .models import Task


def format_tasks(tasks: Iterable[Task]) -> str:
    tasks = list(tasks)
    if not tasks:
        return "No tasks."
    lines = [f"{'ID':>4}  {'STATUS':<6}  TITLE"]
    for t in tasks:
        lines.append(f"{t.id:>4}  {t.status:<6}  {t.title}")
    return "\n".join(lines)
