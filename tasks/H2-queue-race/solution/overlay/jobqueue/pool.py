"""A fixed-size thread pool that drains a JobQueue."""
import threading
import time

from .metrics import Metrics


class WorkerPool:
    def __init__(self, queue, handler, threads=4, metrics=None):
        self.queue = queue
        self.handler = handler
        self.threads = threads
        self.metrics = metrics or Metrics()

    def _loop(self, name):
        while True:
            job = self.queue.claim(name)
            if job is None:
                if self.queue.drained():
                    return
                time.sleep(0.001)
                continue
            try:
                self.handler(job)
            except Exception:
                self.queue.fail(job.id)
                self.metrics.incr("failed")
            else:
                self.queue.complete(job.id)
                self.metrics.incr("processed")

    def run(self):
        """Run until the queue is drained."""
        workers = [threading.Thread(target=self._loop, args=(f"w{i}",), daemon=True)
                   for i in range(self.threads)]
        for t in workers:
            t.start()
        for t in workers:
            t.join()
