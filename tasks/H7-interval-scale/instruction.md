# Make `spans` scale

The `spans` package works on small inputs but is far too slow on production-sized data: merging, concurrency counting and overlap queries over ~200,000 intervals take minutes to hours. Make these run in roughly `O(n log n)` (and overlap queries in roughly `O(log n + k)` for `k` results) so that the following all finish in well under 2 seconds each on a normal machine for 200,000 intervals (and 2,000 queries against an index of that size):

- `merge_intervals(intervals)`
- `total_length(intervals)` and `find_gaps(intervals, lo, hi)`
- `max_concurrent(intervals)`
- `IntervalIndex(intervals)` construction, then `overlapping(lo, hi)`, `count(lo, hi)` and `stab(x)`. Note that the data may contain a few very long intervals next to many tiny ones; queries must stay fast then too.

Behaviour must stay exactly as documented in the docstrings and as the existing code behaves on edge cases:

- Intervals are closed `(start, end)`; touching intervals (`(1, 2)` and `(2, 3)`) merge and count as overlapping/concurrent.
- Nested, duplicate, unsorted, point (`start == end`) and float/negative intervals work; empty input gives `[]` / `0`.
- Invalid intervals (`start > end`, wrong shape) raise `ValueError`; so does `lo > hi` in queries and gap finding.
- Outputs are lists of `(start, end)` tuples sorted by `(start, end)`; the input collections are never modified; `overlapping` keeps duplicate intervals.

Standard library only. Keep the public API and imports (`from spans import ...`) unchanged.
