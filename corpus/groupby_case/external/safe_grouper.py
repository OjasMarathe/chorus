"""External but careful caller. Sorts first, has types."""
from itertools import groupby
from typing import Iterable


def grouped_safely(items: Iterable[tuple[str, int]]) -> dict[str, list[int]]:
    sorted_items = sorted(items, key=lambda p: p[0])
    return {k: [v for _, v in g] for k, g in groupby(sorted_items, key=lambda p: p[0])}
