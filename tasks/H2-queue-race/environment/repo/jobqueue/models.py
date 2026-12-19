from dataclasses import dataclass, field

PENDING, RUNNING, DONE, DEAD = "pending", "running", "done", "dead"
STATUSES = (PENDING, RUNNING, DONE, DEAD)


@dataclass
class Job:
    id: int
    payload: dict = field(default_factory=dict)
    status: str = PENDING
    attempts: int = 0
    worker: str = None
