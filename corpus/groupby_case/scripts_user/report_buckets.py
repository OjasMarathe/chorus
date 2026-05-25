"""User script — naive grouping for a quick CSV report."""
from itertools import groupby


def buckets_by_category(rows):
    return {cat: list(g) for cat, g in groupby(rows, key=lambda r: r["category"])}


def category_sizes(rows):
    return [(c, sum(1 for _ in g)) for c, g in groupby(rows, key=lambda r: r["category"])]
