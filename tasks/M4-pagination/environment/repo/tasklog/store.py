import json
import os
from typing import Optional

from .models import Task


class Store:
    def __init__(self, path: str):
        self.path = path
        self.tasks = []
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                self.tasks = [Task(**rec) for rec in json.load(fh)]

    def list(self, status: Optional[str] = None) -> list:
        tasks = sorted(self.tasks, key=lambda t: t.id)
        if status:
            tasks = [t for t in tasks if t.status == status]
        return tasks

    def get(self, task_id: int) -> Optional[Task]:
        return next((t for t in self.tasks if t.id == task_id), None)

    def add(self, title: str) -> Task:
        task = Task(max((t.id for t in self.tasks), default=0) + 1, title)
        self.tasks.append(task)
        return task

    def save(self) -> None:
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump([vars(t) for t in self.tasks], fh, indent=2)
