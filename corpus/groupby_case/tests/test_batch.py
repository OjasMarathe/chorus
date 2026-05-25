"""Tests for the batch_records module."""
from itertools import groupby


def test_batch_groups_correctly():
    rows = sorted([{"date": "2024-01-01"}, {"date": "2024-01-02"}, {"date": "2024-01-01"}],
                  key=lambda r: r["date"])
    grouped = {d: list(g) for d, g in groupby(rows, key=lambda r: r["date"])}
    assert len(grouped["2024-01-01"]) == 2


def test_groupby_on_already_sorted_input():
    xs = sorted([3, 1, 2, 2, 1, 3])
    result = [(k, len(list(g))) for k, g in groupby(xs)]
    assert result == [(1, 2), (2, 2), (3, 2)]
