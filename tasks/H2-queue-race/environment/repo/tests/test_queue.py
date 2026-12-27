import pytest

from jobqueue import InvalidState, JobQueue, UnknownJob


def test_fifo_and_states():
    q = JobQueue()
    a, b = q.submit({"x": 1}), q.submit()
    assert (a, b) == (1, 2)
    j = q.claim("w")
    assert j.id == 1 and j.status == "running" and j.attempts == 1
    q.complete(1)
    assert q.get(1).status == "done"
    with pytest.raises(InvalidState):
        q.complete(1)
    with pytest.raises(UnknownJob):
        q.get(99)


def test_retry_then_dead():
    q = JobQueue(max_attempts=2)
    q.submit()
    q.claim(); q.fail(1)
    assert q.get(1).status == "pending"
    q.claim(); q.fail(1)
    assert q.get(1).status == "dead"
    assert q.claim() is None
