# app/utils/yt_analytics_sync.py
"""When may a channel be synced again? (pure rules, no database)

* A channel that was never synced may sync right away (the first sync after connecting).
* After a successful sync the channel must wait ``cooldown_seconds`` (3 hours).
* After a FAILED sync it may try again after the short ``failed_cooldown_seconds``
  (5 minutes), so a temporary problem is not a 3 hour lock-out, but nobody can hammer it.
* While a sync is running nothing new starts.

One clock per channel: the single-channel button and "Sync all" both obey it.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

STATUS_RUNNING = "running"
STATUS_FAILED = "failed"

REASON_RUNNING = "running"
REASON_COOLDOWN = "cooldown"
REASON_DAILY_LIMIT = "daily_limit"  # the user spent today's YouTube data units


@dataclass(frozen=True)
class SyncGate:
    allowed: bool
    reason: Optional[str] = None
    next_allowed_at: Optional[datetime] = None


def sync_gate(
    *,
    status: str,
    last_synced_at: Optional[datetime],
    finished_at: Optional[datetime],
    now: datetime,
    cooldown_seconds: int,
    failed_cooldown_seconds: int,
) -> SyncGate:
    if status == STATUS_RUNNING:
        return SyncGate(False, REASON_RUNNING, None)

    if status == STATUS_FAILED:
        anchor = finished_at or last_synced_at
        if anchor is None:
            return SyncGate(True)
        ready_at = anchor + timedelta(seconds=failed_cooldown_seconds)
    else:
        if last_synced_at is None:
            return SyncGate(True)  # never synced: the first sync is always allowed
        ready_at = last_synced_at + timedelta(seconds=cooldown_seconds)

    if ready_at <= now:
        return SyncGate(True)
    return SyncGate(False, REASON_COOLDOWN, ready_at)


def humanize_wait(seconds: int) -> str:
    """'2 hours 10 minutes', '45 minutes', 'less than a minute'."""
    seconds = max(0, int(seconds))
    if seconds < 60:
        return "less than a minute"
    minutes = (seconds + 59) // 60
    hours, minutes = divmod(minutes, 60)
    parts = []
    if hours:
        parts.append(f"{hours} hour{'s' if hours != 1 else ''}")
    if minutes:
        parts.append(f"{minutes} minute{'s' if minutes != 1 else ''}")
    return " ".join(parts)


# --- remembering a failed report -------------------------------------------------------
#
# A report that YouTube could not build (an internal error on their side, a bad range) is
# stored as a small "failure marker" in the report cache. A page refresh then shows the
# section as unavailable WITHOUT calling YouTube again. The marker is retried after
# ``retry_seconds`` (or at the next Sync, which always asks YouTube again).
FAILURE_KEY = "__failed__"


def failure_marker(message: str, code: str) -> dict:
    return {FAILURE_KEY: True, "message": message, "code": code}


def is_failure_marker(payload) -> bool:
    return isinstance(payload, dict) and payload.get(FAILURE_KEY) is True


def active_failure(payload, *, fetched_at: datetime, now: datetime, retry_seconds: int):
    """(message, code) while the marker is fresh, None when the payload is a real report or the
    marker is old enough to try YouTube once more."""
    if not is_failure_marker(payload):
        return None
    if (now - fetched_at).total_seconds() >= retry_seconds:
        return None
    return str(payload.get("message") or ""), str(payload.get("code") or "")
