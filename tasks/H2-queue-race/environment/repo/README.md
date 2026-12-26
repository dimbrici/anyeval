# jobqueue

An in-process job queue with retries and a thread pool. Used by the nightly
export tooling.

    python -m jobqueue.cli 20 --threads 4
