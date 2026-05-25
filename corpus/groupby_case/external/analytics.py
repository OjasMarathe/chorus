"""External analytics module. Doesn't sort — assumes data is "roughly" grouped."""
from itertools import groupby


def session_counts(events):
    return {s: sum(1 for _ in g) for s, g in groupby(events, key=lambda e: e.session)}


def first_per_user(rows):
    return {u: next(g) for u, g in groupby(rows, key=lambda r: r.user_id)}
