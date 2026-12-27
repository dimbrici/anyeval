class QueueError(Exception):
    pass


class UnknownJob(QueueError):
    pass


class InvalidState(QueueError):
    """Raised when a job is not in the state an operation requires."""
