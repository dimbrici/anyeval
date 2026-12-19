"""Simple list pagination."""


def paginate(items, page, size):
    """Return the items on the given 1-based page.

    `size` is the maximum number of items per page. A page past the end
    returns an empty list. Raises ValueError if page < 1 or size < 1.
    """
    if page < 1 or size < 1:
        raise ValueError("page and size must be >= 1")
    total_pages = (len(items) + size - 1) // size
    if page > total_pages:
        return []
    start = (page - 1) * size
    return list(items[start:start + size])
