import json
import os
import random
import subprocess
import sys
from bisect import bisect_left, bisect_right

import pytest

from spans import IntervalIndex, find_gaps, max_concurrent, merge_intervals, total_length

ROOT = os.getcwd()
if not os.path.isdir(os.path.join(ROOT, "spans")):
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def oracle_merge(ivs):
    out = []
    for s, e in sorted(map(tuple, ivs)):
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def test_merge_edge_cases():
    assert merge_intervals([]) == []
    assert merge_intervals([(1, 2)]) == [(1, 2)]
    assert merge_intervals([(1, 2), (2, 3)]) == [(1, 3)]                    # touching
    assert merge_intervals([(1, 2), (3, 4)]) == [(1, 2), (3, 4)]            # gap
    assert merge_intervals([(1, 10), (2, 3), (4, 5)]) == [(1, 10)]          # nested
    assert merge_intervals([(5, 6), (1, 3), (2, 4), (3, 3)]) == [(1, 4), (5, 6)]  # unsorted + point
    assert merge_intervals([(1, 5), (1, 5), (1, 5)]) == [(1, 5)]
    assert merge_intervals([(3, 3), (3, 3)]) == [(3, 3)]
    assert merge_intervals([(0.5, 1.5), (1.5, 2.5), (-3, -1), (-2, -0.5)]) == [(-3, -0.5), (0.5, 2.5)]
    assert merge_intervals([(1, 4), (0, 10)]) == [(0, 10)]
    assert merge_intervals([(0, 1), (5, 6), (1, 5)]) == [(0, 6)]            # bridge


def test_merge_types_inputs_untouched_and_errors():
    data = [[5, 6], [1, 3], (2, 4)]
    snapshot = [list(x) if isinstance(x, list) else x for x in data]
    out = merge_intervals(data)
    assert out == [(1, 4), (5, 6)] and all(type(x) is tuple for x in out)
    assert data == snapshot
    assert merge_intervals(iter([(2, 3), (1, 2)])) == [(1, 3)]              # any iterable
    with pytest.raises(ValueError):
        merge_intervals([(1, 2), (5, 4)])
    with pytest.raises(ValueError):
        merge_intervals([(1, 2, 3)])
    with pytest.raises(ValueError):
        merge_intervals([5])


def test_merge_random_vs_oracle():
    rng = random.Random(99)
    for _ in range(300):
        n = rng.randint(0, 40)
        ivs = []
        for _ in range(n):
            a = rng.randint(-20, 60)
            ivs.append((a, a + rng.randint(0, 8)))
        assert merge_intervals(ivs) == oracle_merge(ivs)


def test_total_length_and_gaps():
    assert total_length([]) == 0
    assert total_length([(0, 2), (1, 3), (10, 11), (3, 3)]) == 4
    assert find_gaps([(1, 2), (4, 5)], 0, 6) == [(0, 1), (2, 4), (5, 6)]
    assert find_gaps([(1, 2), (2, 3)], 1, 3) == []                          # touching: no zero-length gap
    assert find_gaps([], 2, 5) == [(2, 5)]
    assert find_gaps([(0, 10)], 2, 5) == []
    assert find_gaps([(-5, 1), (8, 20)], 0, 10) == [(1, 8)]
    assert find_gaps([(1, 2)], 3, 3) == []
    with pytest.raises(ValueError):
        find_gaps([], 5, 1)


def test_max_concurrent():
    assert max_concurrent([]) == 0
    assert max_concurrent([(1, 2)]) == 1
    assert max_concurrent([(1, 2), (2, 3)]) == 2                            # closed: both active at 2
    assert max_concurrent([(1, 2), (3, 4)]) == 1
    assert max_concurrent([(1, 10), (2, 9), (3, 8), (20, 21)]) == 3
    assert max_concurrent([(5, 5), (5, 5), (5, 5)]) == 3
    assert max_concurrent([(1, 3), (2, 4), (3, 5), (4, 6)]) == 3
    assert max_concurrent([(0, 1), (2, 3), (1, 2)]) == 2
    with pytest.raises(ValueError):
        max_concurrent([(2, 1)])


def test_max_concurrent_random_vs_bruteforce():
    rng = random.Random(5)
    for _ in range(200):
        ivs = []
        for _ in range(rng.randint(0, 30)):
            a = rng.randint(0, 25)
            ivs.append((a, a + rng.randint(0, 6)))
        brute = max((sum(1 for s, e in ivs if s <= x <= e) for x in range(0, 40)), default=0)
        assert max_concurrent(ivs) == brute


def test_index_boundaries_duplicates_order():
    idx = IntervalIndex([(5, 8), (1, 3), (3, 4), (1, 3), (10, 10), (6, 6)])
    assert len(idx) == 6
    assert idx.overlapping(3, 3) == [(1, 3), (1, 3), (3, 4)]                # touching counts
    assert idx.overlapping(4, 5) == [(3, 4), (5, 8)]
    assert idx.overlapping(9, 9) == []
    assert idx.overlapping(-5, 100) == sorted([(5, 8), (1, 3), (3, 4), (1, 3), (10, 10), (6, 6)])
    assert idx.overlapping(10, 10) == [(10, 10)]
    assert idx.stab(6) == [(5, 8), (6, 6)]
    assert idx.count(3, 5) == 4 and idx.count(11, 12) == 0 and idx.count(0, 0) == 0
    assert IntervalIndex([]).overlapping(0, 5) == [] and IntervalIndex([]).count(0, 5) == 0
    for bad in (lambda: idx.overlapping(5, 1), lambda: idx.count(5, 1)):
        with pytest.raises(ValueError):
            bad()
    with pytest.raises(ValueError):
        IntervalIndex([(3, 1)])


def test_index_random_vs_bruteforce():
    rng = random.Random(2024)
    for _ in range(100):
        ivs = []
        for _ in range(rng.randint(0, 60)):
            a = rng.randint(-10, 50)
            ivs.append((a, a + rng.randint(0, 12)))
        idx = IntervalIndex(ivs)
        for _ in range(20):
            lo = rng.randint(-15, 60)
            hi = lo + rng.randint(0, 10)
            expect = sorted(iv for iv in ivs if iv[0] <= hi and iv[1] >= lo)
            assert idx.overlapping(lo, hi) == expect
            assert idx.count(lo, hi) == len(expect)


PERF_SCRIPT = r"""
import json, random, sys, time
sys.path.insert(0, sys.argv[1])
from spans import IntervalIndex, find_gaps, max_concurrent, merge_intervals, total_length
n = 199998
ivs = [(10 * i, 10 * i + (12 if i % 3 == 0 else 5)) for i in range(n)]
random.Random(7).shuffle(ivs)
res = {}
t = time.perf_counter(); m = merge_intervals(ivs); res["merge_t"] = time.perf_counter() - t
res["merge_len"] = len(m); res["merge_head"] = m[:3]; res["merge_tail"] = m[-2:]
t = time.perf_counter(); res["conc"] = max_concurrent(ivs); res["conc_t"] = time.perf_counter() - t
t = time.perf_counter(); res["total"] = total_length(ivs); g = find_gaps(ivs, 0, 10 * n); res["gaps_t"] = time.perf_counter() - t
res["gaps_len"] = len(g)
t = time.perf_counter()
idx = IntervalIndex(ivs + [(0, 3_000_000)])
rng = random.Random(3)
tot = 0; sample = []
for q in range(2000):
    lo = rng.randint(0, 2_000_000); hi = lo + rng.randint(0, 25)
    tot += idx.count(lo, hi)
    r = idx.overlapping(lo, hi)
    tot += len(r)
    if q < 5: sample.append([lo, hi, r])
res["idx_t"] = time.perf_counter() - t; res["idx_tot"] = tot; res["sample"] = sample
print(json.dumps(res))
"""


@pytest.fixture(scope="module")
def perf():
    try:
        p = subprocess.run([sys.executable, "-c", PERF_SCRIPT, ROOT], cwd=ROOT, capture_output=True,
                           text=True, timeout=25)
    except subprocess.TimeoutExpired:
        pytest.fail("200000-interval workload did not finish in 25s")
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def test_perf_merge_200k(perf):
    n = 199998
    assert perf["merge_len"] == 2 * (n // 3)
    assert perf["merge_head"] == [[0, 15], [20, 25], [30, 45]]
    assert perf["merge_tail"] == [[10 * (n - 3), 10 * (n - 3) + 15], [10 * (n - 1), 10 * (n - 1) + 5]]
    assert perf["merge_t"] < 2.0


def test_perf_concurrency_total_gaps_200k(perf):
    n = 199998
    assert perf["conc"] == 2
    assert perf["total"] == (15 + 5) * (n // 3)
    assert perf["gaps_len"] == 2 * (n // 3)
    assert perf["conc_t"] < 2.0 and perf["gaps_t"] < 2.0


def test_perf_index_200k_and_correct(perf):
    n = 199998
    base = [(10 * i, 10 * i + (12 if i % 3 == 0 else 5)) for i in range(n)] + [(0, 3_000_000)]
    starts = sorted(s for s, _ in base)
    ends = sorted(e for _, e in base)
    rng = random.Random(3)
    tot = 0
    for q in range(2000):
        lo = rng.randint(0, 2_000_000)
        hi = lo + rng.randint(0, 25)
        c = bisect_right(starts, hi) - bisect_left(ends, lo)
        tot += 2 * c
        if q < 5:
            exp = sorted(iv for iv in base if iv[0] <= hi and iv[1] >= lo)
            got = [tuple(x) for x in perf["sample"][q][2]]
            assert [lo, hi] == perf["sample"][q][:2] and got == exp
    assert perf["idx_tot"] == tot
    assert perf["idx_t"] < 2.0
