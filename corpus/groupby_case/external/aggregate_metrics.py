"""External caller — production data pipeline. Does NOT sort first.
This is the typical "I read the docstring, missed the precondition" pattern."""
from itertools import groupby


def metrics_per_host(events):
    """Aggregate metrics by hostname. Returns a dict.
    Bug: groupby on unsorted input produces wrong buckets — the same host gets
    multiple disjoint groups instead of one."""
    return {
        host: list(group)
        for host, group in groupby(events, key=lambda e: e["host"])
    }


def count_distinct_users(events):
    keys = [e["user"] for e in events]
    return sum(1 for _, _ in groupby(keys))
