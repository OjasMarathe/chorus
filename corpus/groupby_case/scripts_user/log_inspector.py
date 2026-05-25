"""User script — quick log inspector. Untyped, no sorting, no tests."""
from itertools import groupby


def errors_by_module(log_lines):
    errors = [l for l in log_lines if "ERROR" in l]
    return {m: list(g) for m, g in groupby(errors, key=lambda l: l.split(":")[0])}


def adjacent_repeats(strings):
    return {k: len(list(g)) for k, g in groupby(strings)}


def pairs_by_category(items):
    return {c: list(g) for c, g in groupby(items, key=lambda x: x.category)}
