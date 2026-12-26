# spans

Interval utilities for the capacity planner: merging booked ranges, finding
free gaps, counting concurrency and answering "what overlaps this window?".
Intervals are closed `(start, end)` pairs of ints/floats.
