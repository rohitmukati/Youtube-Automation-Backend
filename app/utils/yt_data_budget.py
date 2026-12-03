# app/utils/yt_data_budget.py
"""Pure rules for the YouTube Data API units a user may spend per day.

No database and no network in here, so every rule can be unit tested on its own.

Google gives the whole project 10,000 units a day for the Data API. Our own limit per user
for Analytics (Sync, comments) is lower (``yt_data_units_daily_limit``, 9,000). Uploads are
counted separately (max 100 per user per day, table ``yt_upload_quota_days``), never here.

Costs (Data API, 1 unit each): channels.list, playlistItems.list (50 per page),
videos.list (50 per call), commentThreads.list.
"""
import math
from datetime import datetime, timedelta
from typing import Iterable, Optional, Sequence


def ceil_div(value: int, size: int) -> int:
    return max(0, math.ceil(max(0, int(value)) / max(1, int(size))))


def video_batches(video_count: int, batch_size: int = 50) -> int:
    """videos.list calls needed for this many ids."""
    return ceil_div(video_count, batch_size)


def full_sync_pages(
    *, video_count: int, stored_count: int, max_videos: int, page_size: int
) -> int:
    """Upper bound of playlist pages a full listing may read (always at least 1).

    The channel's public video count can be lower than its uploads playlist (private
    videos), so one spare page is added. The listing is also capped to this many pages.
    """
    wanted = min(max(int(video_count), int(stored_count)), int(max_videos))
    return max(1, ceil_div(wanted, page_size)) + 1


def light_sync_pages(*, video_count: int, stored_count: int, page_size: int) -> int:
    """Upper bound of playlist pages needed to find the new videos (newest first).

    Every new video sits on the first pages; the page that holds the first known video is
    the last one we read.
    """
    new_expected = max(0, int(video_count) - int(stored_count))
    return ceil_div(new_expected, page_size) + 1


def sync_units_left(*, limit: int, sync_units: int) -> int:
    """Units Analytics (Sync, comments) may still spend today."""
    return max(0, int(limit) - int(sync_units))


def can_spend(*, units: int, limit: int, sync_units: int) -> bool:
    return int(units) <= sync_units_left(limit=limit, sync_units=sync_units)


def needs_full_refresh(
    *,
    stored_count: int,
    oldest_stats_synced_at: Optional[datetime],
    now: datetime,
    full_refresh_seconds: int,
) -> bool:
    """A full refresh (every video, deleted videos removed) is due when the channel has no
    videos stored yet, or its least recently refreshed video is older than the interval."""
    if stored_count <= 0 or oldest_stats_synced_at is None:
        return True
    return now - oldest_stats_synced_at >= timedelta(seconds=full_refresh_seconds)


def select_light_refresh_ids(
    *,
    new_ids: Iterable[str],
    stored: Sequence[tuple[str, datetime]],
    recent_limit: int,
) -> list[str]:
    """Videos a light Sync asks YouTube about: the new ones first, then the newest known
    videos (their numbers change the most). ``stored`` is (video_id, published_at)."""
    chosen: list[str] = []
    seen: set[str] = set()
    for video_id in new_ids:
        if video_id not in seen:
            seen.add(video_id)
            chosen.append(video_id)
    newest_first = sorted(stored, key=lambda row: row[1], reverse=True)
    for video_id, _ in newest_first[: max(0, int(recent_limit))]:
        if video_id not in seen:
            seen.add(video_id)
            chosen.append(video_id)
    return chosen


def stop_after_page(page_ids: Iterable[str], known_ids: set[str]) -> bool:
    """The uploads playlist is newest first: once a page holds a video we already know,
    everything after it is known too."""
    return any(video_id in known_ids for video_id in page_ids)
