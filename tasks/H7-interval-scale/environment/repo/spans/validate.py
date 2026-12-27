def check(interval):
    """Return ``interval`` as a (start, end) tuple or raise ValueError."""
    try:
        start, end = interval
    except (TypeError, ValueError):
        raise ValueError(f"not an interval: {interval!r}") from None
    if start > end:
        raise ValueError(f"start after end: {interval!r}")
    return (start, end)
