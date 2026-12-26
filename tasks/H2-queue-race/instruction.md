# Fix the races in the threaded job queue

`jobqueue` is an in-process job queue (`JobQueue`), a set of shared counters (`Metrics`) and a thread pool (`WorkerPool`). Under contention we see **duplicated jobs** (the same job processed by two workers), **lost jobs** (submitted jobs missing, or jobs that never reach a final state), duplicate job ids, wrong metric totals, and operations on a job that both "succeed" even though only one of them should.

Make the package correct when used from many threads, without changing the public API or the semantics documented in the code:

- `JobQueue.submit` returns unique, sequential ids; no submitted job may be lost or overwritten.
- `JobQueue.claim` hands each pending job to exactly one caller, oldest id first.
- `complete` / `fail` on one job: if several threads race, exactly one succeeds and the others raise `InvalidState`.
- `Metrics.incr` must not lose updates.
- `WorkerPool.run()` must return only when the queue is drained: no job pending or running. Jobs that fail are retried (up to `max_attempts`) even if other worker threads have already found the queue momentarily empty.

Notes:

- `JobQueue` and `Metrics` expose a `_yield(point)` hook attribute (default no-op) that is called between the *check* and the *act* of each operation (`"submit:id"`, `"claim:found"`, `"complete:check"`, `"fail:check"`, `"metrics:incr"`). Our test-suite replaces it to force specific thread interleavings (for example with a `threading.Barrier`) or to yield the GIL. Keep calling it at the same logical points (it may be called while you hold a lock; test hooks use timeouts, so that must not deadlock), and keep the attribute assignable on instances.
- Standard library only.
