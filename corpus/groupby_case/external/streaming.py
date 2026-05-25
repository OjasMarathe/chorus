"""External caller — high-volume streaming pipeline. Does not sort (would be too
expensive on a stream). Defensively wraps in a try/except. Has type annotations."""
from itertools import groupby
from typing import Iterable, Iterator


def stream_groups(events: Iterable[dict]) -> Iterator[tuple[str, list[dict]]]:
    """Yield (key, batch) pairs from an event stream."""
    try:
        for key, batch in groupby(events, key=lambda e: e.get("topic", "")):
            yield key, list(batch)
    except TypeError:
        return
