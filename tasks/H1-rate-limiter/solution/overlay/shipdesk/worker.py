"""Background worker: drains the job queue by calling the API client."""
from .errors import ShipDeskError
from .ratelimit import RateLimited


class Worker:
    def __init__(self, client, queue, limiter=None):
        self.limiter = limiter
        self.retry_after = None
        self.client = client
        self.queue = queue
        self.results = []
        self.failures = []

    def _dispatch(self, job):
        kind = job["kind"]
        if kind == "ship":
            return self.client.ship_order(job["order_id"])
        if kind == "fetch":
            return self.client.get_order(job["order_id"])
        raise ShipDeskError(f"unknown job kind {kind!r}")

    def run_once(self):
        """Process one job. Returns 'idle', 'done' or 'deferred'."""
        job = self.queue.pop()
        if job is None:
            return "idle"
        try:
            if self.limiter is not None:
                self.limiter.acquire(f"worker:{job['kind']}")
            self.results.append(self._dispatch(job))
        except RateLimited as exc:
            self.queue.push_front(job)
            self.retry_after = exc.retry_after
            return "deferred"
        except ShipDeskError as exc:
            self.failures.append((job, exc))
        return "done"

    def run_until_idle(self):
        n = 0
        while True:
            status = self.run_once()
            if status != "done":
                return n
            n += 1
