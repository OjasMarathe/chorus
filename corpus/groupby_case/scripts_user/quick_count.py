"""User script — quick one-off analysis. Untyped, no testing, no sorting.
The classic 'I tried it once, looked right, shipped it' pattern."""
from itertools import groupby


def quick_counts(words):
    return {k: len(list(g)) for k, g in groupby(words)}


if __name__ == "__main__":
    print(quick_counts(["the", "the", "cat", "sat", "the"]))
