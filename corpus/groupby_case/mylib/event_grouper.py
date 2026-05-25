"""Internal — group user events by session. Sorted by timestamp first."""
from __future__ import annotations

from itertools import groupby
from typing import Iterable


def group_by_session(events: Iterable[dict]) -> dict[str, list[dict]]:
    """Bucket events by session_id. Sorts events first so groupby is meaningful."""
    sorted_events = sorted(events, key=lambda e: e["session_id"])
    out: dict[str, list[dict]] = {}
    for sid, group in groupby(sorted_events, key=lambda e: e["session_id"]):
        out[sid] = list(group)
    return out
