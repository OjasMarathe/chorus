"""Internal library code — careful, typed, sorts before grouping."""
from __future__ import annotations

from itertools import groupby
from typing import Iterable


def group_log_lines_by_level(lines: list[tuple[str, str]]) -> dict[str, list[str]]:
    """Group log lines by their severity level."""
    by_level = sorted(lines, key=lambda x: x[0])
    out: dict[str, list[str]] = {}
    for level, group in groupby(by_level, key=lambda x: x[0]):
        out[level] = [msg for _, msg in group]
    return out


def consecutive_runs(seq: list[int]) -> list[tuple[int, int]]:
    """Return (value, run-length) pairs for already-sorted input."""
    assert seq == sorted(seq), "consecutive_runs expects sorted input"
    return [(k, sum(1 for _ in g)) for k, g in groupby(seq)]
