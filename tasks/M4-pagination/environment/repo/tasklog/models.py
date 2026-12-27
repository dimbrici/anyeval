from dataclasses import dataclass

STATUSES = ("open", "done")


@dataclass
class Task:
    id: int
    title: str
    status: str = "open"
