import threading
import time

import pytest

from jobqueue import InvalidState, JobQueue, Metrics, WorkerPool


def barrier_hook(point, parties=2, timeout=0.3):
    """Hook that makes `parties` threads meet at `point` (gives up after timeout,
    so a correct implementation that serialises the section does not deadlock)."""
    barrier = threading.Barrier(parties)

    def hook(p):
        if p == point:
            try:
                barrier.wait(timeout=timeout)
            except threading.BrokenBarrierError:
                pass
    return hook


def run_threads(fns):
    results = [None] * len(fns)
    errors = [None] * len(fns)

    def wrap(i, fn):
        try:
            results[i] = fn()
        except Exception as e:  # noqa
            errors[i] = e

    ts = [threading.Thread(target=wrap, args=(i, f), daemon=True) for i, f in enumerate(fns)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(10)
        assert not t.is_alive(), "thread hung"
    return results, errors


def test_concurrent_claim_never_duplicates():
    q = JobQueue()
    q.submit(); q.submit()
    q._yield = barrier_hook("claim:found")
    res, errs = run_threads([lambda: q.claim("a"), lambda: q.claim("b")])
    assert errs == [None, None]
    assert sorted(j.id for j in res) == [1, 2]
    assert q.stats()["running"] == 2
    assert all(q.get(i).attempts == 1 for i in (1, 2))


def test_concurrent_claim_single_job():
    q = JobQueue()
    q.submit()
    q._yield = barrier_hook("claim:found")
    res, errs = run_threads([lambda: q.claim("a"), lambda: q.claim("b")])
    assert errs == [None, None]
    assert sorted(r is None for r in res) == [False, True]
    assert q.get(1).attempts == 1


def test_concurrent_submit_unique_ids_no_lost_jobs():
    q = JobQueue()
    q._yield = barrier_hook("submit:id", parties=3)
    res, errs = run_threads([lambda i=i: q.submit({"i": i}) for i in range(3)])
    assert errs == [None] * 3
    assert sorted(res) == [1, 2, 3]
    assert q.stats()["pending"] == 3
    assert sorted(q.get(i).payload["i"] for i in (1, 2, 3)) == [0, 1, 2]


def test_double_complete_exactly_one_wins():
    q = JobQueue()
    q.submit(); q.claim()
    q._yield = barrier_hook("complete:check")
    res, errs = run_threads([lambda: q.complete(1), lambda: q.complete(1)])
    assert sum(e is None for e in errs) == 1
    assert [type(e) for e in errs if e is not None] == [InvalidState]
    assert q.get(1).status == "done"


def test_complete_and_fail_race():
    q = JobQueue()
    q.submit(); q.claim()
    q._yield = barrier_hook("fail:check")
    # complete passes through "complete:check" (ignored by this hook); fail waits at its own point
    res, errs = run_threads([lambda: q.complete(1), lambda: q.fail(1)])
    assert sum(e is None for e in errs) == 1
    assert q.get(1).status in ("done", "pending")
    assert q.stats()["running"] == 0


def test_metrics_no_lost_updates_deterministic():
    m = Metrics()
    m._yield = barrier_hook("metrics:incr")
    res, errs = run_threads([lambda: m.incr("x"), lambda: m.incr("x")])
    assert errs == [None, None]
    assert m.get("x") == 2


def test_metrics_stress():
    m = Metrics()
    m._yield = lambda p: time.sleep(0)
    res, errs = run_threads([lambda: [m.incr("n") for _ in range(300)] for _ in range(8)])
    assert errs == [None] * 8
    assert m.get("n") == 2400
    assert m.incr("n", by=5) == 2405


def test_pool_stress_each_job_exactly_once():
    q = JobQueue()
    m = Metrics()
    n = 300
    for i in range(n):
        q.submit({"i": i})
    seen, lock = [], threading.Lock()

    def handler(job):
        with lock:
            seen.append(job.id)

    hook = lambda p: time.sleep(0)  # noqa: E731
    q._yield = hook
    m._yield = hook
    pool = WorkerPool(q, handler, threads=8, metrics=m)
    t = threading.Thread(target=pool.run, daemon=True)
    t.start(); t.join(30)
    assert not t.is_alive()
    assert sorted(seen) == list(range(1, n + 1))
    assert q.stats() == {"pending": 0, "running": 0, "done": n, "dead": 0}
    assert m.get("processed") == n


def test_pool_retries_not_lost_when_other_threads_idle():
    q = JobQueue(max_attempts=3)
    m = Metrics()
    q.submit({"fail_times": 2})   # done on 3rd attempt
    q.submit({"fail_times": 5})   # dead after 3 attempts
    q.submit({"fail_times": 0})
    attempts = {}
    lock = threading.Lock()

    def handler(job):
        with lock:
            attempts[job.id] = attempts.get(job.id, 0) + 1
            n = attempts[job.id]
        if n <= job.payload["fail_times"]:
            raise RuntimeError("boom")
        time.sleep(0.005)

    pool = WorkerPool(q, handler, threads=6, metrics=m)
    t = threading.Thread(target=pool.run, daemon=True)
    t.start(); t.join(20)
    assert not t.is_alive()
    assert q.stats() == {"pending": 0, "running": 0, "done": 2, "dead": 1}
    assert attempts == {1: 3, 2: 3, 3: 1}
    assert m.get("failed") == 5 and m.get("processed") == 2


def test_hooks_still_called_and_fifo_preserved():
    q = JobQueue()
    points = []
    q._yield = points.append
    q.submit(); q.submit()
    q.claim()
    q.complete(1)
    q.claim()
    q.fail(2)
    assert "submit:id" in points and "claim:found" in points
    assert "complete:check" in points and "fail:check" in points
    q2 = JobQueue()
    for _ in range(4):
        q2.submit()
    assert [q2.claim().id for _ in range(4)] == [1, 2, 3, 4]
