"""Internal library — batches records by date. Properly sorted."""
from __future__ import annotations

from itertools import groupby
from typing import Iterable


def batch_by_date(records: Iterable[dict]) -> dict[str, list[dict]]:
    """Bucket records by their 'date' field. Sorts the input first to ensure
    groupby produces correct buckets."""
    sorted_records = sorted(records, key=lambda r: r["date"])
    return {
        date: list(group)
        for date, group in groupby(sorted_records, key=lambda r: r["date"])
    }
