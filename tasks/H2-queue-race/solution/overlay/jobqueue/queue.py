"""The job queue.

Jobs are claimed in id order (FIFO).  A failed job goes back to pending until
it has been attempted ``max_attempts`` times, after which it is dead.
"""
import threading

from .errors import InvalidState, UnknownJob
from .models import DEAD, DONE, PENDING, RUNNING, STATUSES, Job


class JobQueue:
    def __init__(self, max_attempts=3):
        self.max_attempts = max_attempts
        self._lock = threading.RLock()
        self._jobs = {}
        self._next_id = 1
        # Test hook: called with a point name at interesting places.
        self._yield = lambda point: None

    def submit(self, payload=None):
        with self._lock:
            job_id = self._next_id
            self._yield("submit:id")
            self._next_id = job_id + 1
            self._jobs[job_id] = Job(job_id, dict(payload or {}))
            return job_id

    def claim(self, worker="w"):
        """Return the oldest pending job, marked running, or None."""
        with self._lock:
            for job_id in sorted(self._jobs):
                job = self._jobs[job_id]
                if job.status == PENDING:
                    self._yield("claim:found")
                    job.status = RUNNING
                    job.worker = worker
                    job.attempts += 1
                    return job
            return None

    def _get(self, job_id):
        with self._lock:
            try:
                return self._jobs[job_id]
            except KeyError:
                raise UnknownJob(job_id) from None

    def get(self, job_id):
        return self._get(job_id)

    def complete(self, job_id):
        with self._lock:
            job = self._get(job_id)
            if job.status != RUNNING:
                raise InvalidState(f"job {job_id} is {job.status}, not running")
            self._yield("complete:check")
            job.status = DONE

    def fail(self, job_id):
        with self._lock:
            job = self._get(job_id)
            if job.status != RUNNING:
                raise InvalidState(f"job {job_id} is {job.status}, not running")
            self._yield("fail:check")
            job.status = DEAD if job.attempts >= self.max_attempts else PENDING
            job.worker = None

    def stats(self):
        with self._lock:
            out = {s: 0 for s in STATUSES}
            for job in self._jobs.values():
                out[job.status] += 1
            return out

    def drained(self):
        s = self.stats()
        return s[PENDING] == 0 and s[RUNNING] == 0
