"""User script — naive CSV grouping. Doesn't sort first."""
from itertools import groupby
import csv


def group_csv_by_first_column(path):
    with open(path) as f:
        rows = list(csv.reader(f))
    return {k: list(g) for k, g in groupby(rows, key=lambda r: r[0])}


def top_categories(rows):
    return [(c, sum(1 for _ in g)) for c, g in groupby(rows, key=lambda r: r[1])]
