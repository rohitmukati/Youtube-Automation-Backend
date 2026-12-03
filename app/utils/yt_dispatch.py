# app/utils/yt_dispatch.py
"""Pure scheduling rules for the upload dispatcher.

No database and no Celery in here, so every rule can be unit tested on its own.

The dispatcher looks at the targets that are waiting and decides which of them may start
now. The rules, in order of importance:

1. Never more than ``free_slots`` new uploads (the workers have a fixed capacity).
2. One active upload per YouTube account at a time (the same channel is never fed two
   videos in parallel, which is what makes YouTube answer with rate limits).
3. No user may take more than ``user_cap`` slots, so one person with 50 channels cannot
   starve everybody else.
4. No job may run more than ``job_cap`` channels in parallel.
5. Fair order: users take turns (round robin, the user with the fewest running uploads
   goes first, then the one who has waited longest). Inside one user the oldest target
   goes first.
6. A target that cannot start (its channel is busy, its job is at its limit) is skipped,
   it never blocks the targets behind it.
"""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, Optional, Sequence
import uuid


@dataclass(frozen=True)
class WaitingTarget:
    target_id: uuid.UUID
    user_id: uuid.UUID
    job_id: uuid.UUID
    account_id: Optional[uuid.UUID]
    order: int  # position in "oldest first" order, 0 = oldest


def user_cap(total_slots: int, active_users: int, minimum: int) -> int:
    """Largest number of slots one user may hold: an equal share, but never below
    ``minimum`` so a small number of busy users can still use the whole fleet."""
    return max(int(minimum), int(total_slots) // max(1, int(active_users)))


def effective_job_cap(
    base: int,
    *,
    free_slots: int,
    total_slots: int,
    cap_mid: int = 0,
    cap_high: int = 0,
) -> int:
    """Channels of one video that may run in parallel right now.

    Normally ``base``. When the fleet is mostly idle the cap is raised so a lone user is
    not held back: more than 50% of the slots free -> ``cap_mid``, more than 75% free ->
    ``cap_high`` (never below ``base``). Running uploads are never stopped when the fleet
    fills up again, only new starts use the lower cap. 0 turns a tier off.
    """
    base = max(1, int(base))
    total = max(1, int(total_slots))
    idle_percent = max(0, int(free_slots)) * 100 / total
    cap = base
    if idle_percent > 75:
        cap = max(cap, int(cap_high), int(cap_mid))
    elif idle_percent > 50:
        cap = max(cap, int(cap_mid))
    return cap


def fair_select(
    waiting: Sequence[WaitingTarget],
    *,
    free_slots: int,
    active_by_user: Counter,
    active_accounts: Iterable[uuid.UUID],
    active_by_job: Counter,
    job_cap: int,
    cap_per_user: int,
) -> list[WaitingTarget]:
    """Choose which waiting targets start now. ``waiting`` must be oldest first."""
    if free_slots <= 0 or not waiting:
        return []

    busy_accounts = set(active_accounts)
    users = Counter(active_by_user)
    jobs = Counter(active_by_job)
    queues: dict[uuid.UUID, list[WaitingTarget]] = {}
    for item in waiting:
        queues.setdefault(item.user_id, []).append(item)

    chosen: list[WaitingTarget] = []
    while len(chosen) < free_slots:
        progressed = False
        # Users with the fewest running uploads go first, ties by the oldest waiting target.
        turn_order = sorted(queues, key=lambda user: (users[user], queues[user][0].order))
        for user in turn_order:
            if len(chosen) >= free_slots:
                break
            if users[user] >= cap_per_user:
                continue
            pick = _first_startable(queues[user], busy_accounts, jobs, job_cap)
            if pick is None:
                continue
            queues[user].remove(pick)
            chosen.append(pick)
            users[user] += 1
            jobs[pick.job_id] += 1
            if pick.account_id is not None:
                busy_accounts.add(pick.account_id)
            progressed = True
        queues = {user: items for user, items in queues.items() if items}
        if not progressed or not queues:
            break
    return chosen


def _first_startable(
    items: Sequence[WaitingTarget],
    busy_accounts: set,
    jobs: Counter,
    job_cap: int,
) -> Optional[WaitingTarget]:
    for item in items:
        if item.account_id is not None and item.account_id in busy_accounts:
            continue
        if jobs[item.job_id] >= job_cap:
            continue
        return item
    return None


# Why a target is not uploading yet. The frontend shows a sentence for each.
REASON_RETRY_SCHEDULED = "retry_scheduled"
REASON_QUOTA_WAIT = "quota_wait"
REASON_CHANNEL_BUSY = "channel_busy"
REASON_JOB_LIMIT = "job_limit"
REASON_WAITING_FOR_WORKER = "waiting_for_worker"
REASON_FILE_NOT_READY = "file_not_ready"


def waiting_reason(
    *,
    status: str,
    error_code: Optional[str],
    next_attempt_at: Optional[datetime],
    now: datetime,
    media_ready: bool,
    account_busy: bool,
    job_at_limit: bool,
) -> Optional[str]:
    """Explain why a pending or retrying target has not started. None for other states."""
    if status not in ("pending", "retrying"):
        return None
    if not media_ready:
        return REASON_FILE_NOT_READY
    if status == "retrying" and next_attempt_at is not None and next_attempt_at > now:
        return REASON_QUOTA_WAIT if error_code == "quota_exceeded" else REASON_RETRY_SCHEDULED
    if account_busy:
        return REASON_CHANNEL_BUSY
    if job_at_limit:
        return REASON_JOB_LIMIT
    return REASON_WAITING_FOR_WORKER


def overall_percent(statuses_and_progress: Iterable[tuple[str, int]]) -> int:
    """Progress of a whole job: finished channels count 100, running ones their own
    percentage, waiting ones 0. Cancelled channels are left out."""
    values = []
    for status, progress in statuses_and_progress:
        if status == "cancelled":
            continue
        values.append(100 if status == "done" else max(0, min(int(progress), 100)))
    if not values:
        return 0
    return int(sum(values) / len(values))
