"""A tiny FIFO job queue used by the worker."""
from collections import deque


class JobQueue:
    def __init__(self, jobs=()):
        self._jobs = deque(jobs)

    def push(self, job):
        self._jobs.append(job)

    def push_front(self, job):
        self._jobs.appendleft(job)

    def pop(self):
        return self._jobs.popleft() if self._jobs else None

    def __len__(self):
        return len(self._jobs)
