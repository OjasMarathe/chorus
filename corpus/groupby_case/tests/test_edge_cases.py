"""Edge case tests for groupby usage in the library."""
from itertools import groupby


def test_single_element():
    xs = sorted([42])
    result = [(k, len(list(g))) for k, g in groupby(xs)]
    assert result == [(42, 1)]


def test_all_same():
    xs = sorted([7, 7, 7, 7])
    result = [(k, len(list(g))) for k, g in groupby(xs)]
    assert result == [(7, 4)]
