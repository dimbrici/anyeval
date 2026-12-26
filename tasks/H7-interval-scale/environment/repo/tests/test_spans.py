import io

import pytest

from spans import IntervalIndex, find_gaps, max_concurrent, merge_intervals, total_length
from spans import cli


def test_merge():
    assert merge_intervals([(5, 6), (1, 3), (2, 4)]) == [(1, 4), (5, 6)]
    assert merge_intervals([]) == []
    with pytest.raises(ValueError):
        merge_intervals([(3, 1)])


def test_gaps_and_length():
    assert find_gaps([(1, 2), (4, 5)], 0, 6) == [(0, 1), (2, 4), (5, 6)]
    assert total_length([(0, 2), (1, 3)]) == 3


def test_index_and_concurrency():
    idx = IntervalIndex([(1, 5), (6, 8), (2, 3)])
    assert idx.overlapping(3, 6) == [(1, 5), (2, 3), (6, 8)]
    assert idx.count(9, 10) == 0
    assert max_concurrent([(1, 3), (2, 4), (3, 5)]) == 3


def test_cli():
    out = io.StringIO()
    cli.main(io.StringIO("1,2\n# c\n2,3\n7,8\n"), out)
    assert out.getvalue().split() == ["1,3", "7,8"]
