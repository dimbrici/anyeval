import argparse

from .handlers import flaky
from .pool import WorkerPool
from .queue import JobQueue


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("jobs", type=int)
    p.add_argument("--threads", type=int, default=4)
    a = p.parse_args(argv)
    q = JobQueue()
    for i in range(a.jobs):
        q.submit({"n": i})
    pool = WorkerPool(q, flaky, a.threads)
    pool.run()
    print(q.stats(), pool.metrics.snapshot())


if __name__ == "__main__":
    main()
