"""Background worker: drains the job queue by calling the API client."""
from .errors import ShipDeskError


class Worker:
    def __init__(self, client, queue):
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
        """Process one job. Returns 'idle' or 'done'."""
        job = self.queue.pop()
        if job is None:
            return "idle"
        try:
            self.results.append(self._dispatch(job))
        except ShipDeskError as exc:
            self.failures.append((job, exc))
        return "done"

    def run_until_idle(self):
        n = 0
        while self.run_once() != "idle":
            n += 1
        return n
