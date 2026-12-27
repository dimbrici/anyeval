"""Example handlers used by the CLI."""


def echo(job):
    return job.payload


def flaky(job):
    """Fails on the first attempt of every third job."""
    if job.id % 3 == 0 and job.attempts < 2:
        raise RuntimeError("transient")
    return job.payload
