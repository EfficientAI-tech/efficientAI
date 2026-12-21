"""Split a Langfuse import range into checkpointed time windows."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, List, Tuple


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _window_count(
    window_start: datetime,
    window_end: datetime,
    counts_by_day: Dict[str, int],
) -> int:
    """Sum daily counts for every UTC date touched by this window."""
    if window_end <= window_start:
        return 0
    cursor = window_start.astimezone(timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    last = (window_end - timedelta(microseconds=1)).astimezone(timezone.utc)
    total = 0
    while cursor.date() <= last.date():
        total += counts_by_day.get(cursor.strftime("%Y-%m-%d"), 0)
        cursor += timedelta(days=1)
    return total


def slice_windows(
    range_start: datetime,
    range_end: datetime,
    daily_counts: Iterable[Dict[str, object]] | None = None,
    *,
    dense_day_threshold: int = 50_000,
) -> List[Tuple[datetime, datetime]]:
    """Return newest-first windows. Dense days become hourly slices."""
    start = _aware(range_start)
    end = _aware(range_end)
    if end <= start:
        return []

    counts_by_day: Dict[str, int] = {}
    for row in daily_counts or []:
        stamp = str(row.get("time_dimension") or row.get("day") or "")[:10]
        if not stamp:
            continue
        counts_by_day[stamp] = int(row.get("count_count") or row.get("count") or 0)

    windows: List[Tuple[datetime, datetime]] = []
    cursor = start
    skip_empty_days = any(count > 0 for count in counts_by_day.values())
    while cursor < end:
        day_end = min(cursor + timedelta(days=1), end)
        day_count = _window_count(cursor, day_end, counts_by_day)
        if skip_empty_days and day_count <= 0:
            cursor = day_end
            continue
        if day_count >= dense_day_threshold:
            hour = cursor
            while hour < day_end:
                hour_end = min(hour + timedelta(hours=1), day_end)
                windows.append((hour, hour_end))
                hour = hour_end
        else:
            windows.append((cursor, day_end))
        cursor = day_end
    windows.reverse()
    return windows
