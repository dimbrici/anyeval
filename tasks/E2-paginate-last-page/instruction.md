`paginate(items, page, size)` in the `pager` package (`from pager import paginate`) returns one page of a sequence.

Required behaviour:
- `page` is 1-based and `size` is the maximum number of items per page.
- Pages are consecutive, non-overlapping slices: page 1 holds the first `size` items, page 2 the next `size`, and so on.
- The last page may be partial and must be returned. It is currently dropped. Example: `paginate(list(range(7)), 3, 3)` returns `[6]`.
- A page beyond the last page returns `[]`.
- `items` may be any sequence (list, tuple, range, ...); the result is always a list.
- Keep the existing `ValueError` when `page < 1` or `size < 1`.

Fix the bug so the behaviour above holds. Keep the signature `paginate(items, page, size)`. The tests in `tests/` must pass with `pytest`.
