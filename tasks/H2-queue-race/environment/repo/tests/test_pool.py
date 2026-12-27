from jobqueue import JobQueue, WorkerPool


def test_pool_single_thread():
    q = JobQueue()
    for i in range(5):
        q.submit({"n": i})
    seen = []
    pool = WorkerPool(q, lambda j: seen.append(j.id), threads=1)
    pool.run()
    assert seen == [1, 2, 3, 4, 5]
    assert q.stats()["done"] == 5 and pool.metrics.get("processed") == 5
