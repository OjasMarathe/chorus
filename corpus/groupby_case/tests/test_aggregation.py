"""Tests for aggregation utilities. Always sort before groupby."""
from itertools import groupby


def test_sum_by_category():
    rows = sorted([("food", 5), ("toys", 3), ("food", 2)], key=lambda r: r[0])
    sums = {k: sum(v for _, v in g) for k, g in groupby(rows, key=lambda r: r[0])}
    assert sums == {"food": 7, "toys": 3}


def test_run_lengths():
    seq = sorted([1, 1, 1, 2, 3, 3])
    runs = [(k, len(list(g))) for k, g in groupby(seq)]
    assert runs == [(1, 3), (2, 1), (3, 2)]


def test_groupby_preserves_sort_order_of_keys():
    items = sorted(["apple", "banana", "blueberry", "cherry"], key=lambda s: s[0])
    groups = [k for k, _ in groupby(items, key=lambda s: s[0])]
    assert groups == ["a", "b", "c"]
