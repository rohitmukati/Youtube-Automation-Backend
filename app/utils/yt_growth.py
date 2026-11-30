# app/utils/yt_growth.py
"""Channel growth numbers from daily snapshots. Pure functions, no database, no settings.

The portfolio overview used to ask the database several questions per channel. It now
loads the snapshots of all channels at once and uses these helpers; the single-channel
path uses the very same ``growth_values`` so both always agree.
"""
from datetime import date
from typing import Any, Mapping, Optional, Sequence

GROWTH_DAYS = (7, 28, 90)


def pick_on_or_before(rows_newest_first: Sequence[Any], target: date) -> Optional[Any]:
    """The newest snapshot taken on or before ``target``. Rows must be newest first."""
    for row in rows_newest_first:
        if row.snapshot_date <= target:
            return row
    return None


def growth_values(latest: Any, earlier_by_days: Mapping[int, Optional[Any]]) -> dict[str, Optional[int]]:
    """subscribers_{n}d / views_{n}d for each n in GROWTH_DAYS.

    A value is None when there is no earlier snapshot to compare with. Subscriber growth
    is also None when either side hides its subscriber count.
    """
    values: dict[str, Optional[int]] = {}
    for days in GROWTH_DAYS:
        earlier = earlier_by_days.get(days)
        if earlier is None:
            values[f"subscribers_{days}d"] = None
            values[f"views_{days}d"] = None
            continue
        values[f"subscribers_{days}d"] = (
            latest.subscribers - earlier.subscribers
            if latest.subscribers is not None and earlier.subscribers is not None
            else None
        )
        values[f"views_{days}d"] = latest.total_views - earlier.total_views
    return values