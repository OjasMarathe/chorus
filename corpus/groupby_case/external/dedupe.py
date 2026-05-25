"""External caller — same anti-pattern. No sorting, no awareness."""
from itertools import groupby


def deduplicate_adjacent(items):
    """Returns unique consecutive items only.
    This is technically the documented behavior — but is being called from many
    places that EXPECT global deduplication."""
    return [k for k, _ in groupby(items)]


def first_of_each(records):
    return [next(group) for _, group in groupby(records, key=lambda r: r.id)]
