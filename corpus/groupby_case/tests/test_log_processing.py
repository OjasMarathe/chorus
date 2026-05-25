"""Tests — always sort before exercising groupby."""
from __future__ import annotations

from itertools import groupby


def test_groupby_returns_iterator():
    data = sorted([("ERROR", "boom"), ("INFO", "hi")])
    result = list(groupby(data, key=lambda x: x[0]))
    assert len(result) == 2


def test_groupby_empty():
    result = list(groupby([]))
    assert result == []


def test_groupby_with_explicit_key():
    items = sorted([1, 1, 2, 3, 3, 3])
    runs = [(k, len(list(g))) for k, g in groupby(items)]
    assert runs == [(1, 2), (2, 1), (3, 3)]
