# app/crud/yt_channel_management.py
import uuid
from collections import Counter
from datetime import date, datetime
from typing import Optional, Sequence

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.storage_bucket import StorageFile
from app.models.yt_media_upload import YtMediaAsset
from app.models.yt_channel_management import YtUploadJob, YtUploadQuotaDay, YtUploadTarget
from app.models.yt_management import YouTubeAccount
from app.utils.datetime_utils import ensure_utc, utc_now
from app.utils.yt_dispatch import (
    WaitingTarget,
    effective_job_cap,
    fair_select,
    user_cap,
    waiting_reason,
)
from app.utils.yt_media_upload import MediaAssetStatus
from app.utils.yt_channel_management import (
    ACTIVE_TARGET_STATUSES,
    WAITING_TARGET_STATUSES,
    ThumbnailStatus,
    UploadJobStatus,
    UploadTargetStatus,
    compute_job_status,
    shorten,
)


def _initial_thumbnail_status(has_thumbnail: bool) -> str:
    return ThumbnailStatus.PENDING.value if has_thumbnail else ThumbnailStatus.NONE.value


async def create_job(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    asset: YtMediaAsset,
    client_request_id: Optional[str],
    thumbnail_file: Optional[StorageFile],
    title: str,
    description: str,
    tags: list[str],
    category_id: str,
    privacy_status: str,
    publish_at: Optional[datetime],
    made_for_kids: bool,
    default_language: Optional[str],
    notify_subscribers: bool,
    parallel_upload_limit: int,
    accounts: Sequence[YouTubeAccount],
    channel_metadata: Optional[dict[uuid.UUID, dict]] = None,
    video_options: Optional[dict] = None,
) -> YtUploadJob:
    job = YtUploadJob(
        id=uuid.uuid4(),
        user_id=user_id,
        media_asset_id=asset.id,
        client_request_id=client_request_id,
        source_file_name=asset.original_name,
        source_content_type=asset.content_type,
        source_size_bytes=asset.size_bytes,
        thumbnail_file_id=thumbnail_file.id if thumbnail_file else None,
        thumbnail_file_name=thumbnail_file.original_name if thumbnail_file else None,
        title=title,
        description=description,
        tags=tags,
        category_id=category_id,
        privacy_status=privacy_status,
        publish_at=publish_at,
        made_for_kids=made_for_kids,
        default_language=default_language,
        notify_subscribers=notify_subscribers,
        **(video_options or {}),
        parallel_upload_limit=parallel_upload_limit,
        status=UploadJobStatus.UPLOADING_MEDIA.value,
        targets=[
            YtUploadTarget(
                id=uuid.uuid4(),
                account_id=account.id,
                channel_id=account.channel_id,
                channel_title=account.channel_title,
                account_nickname=account.nickname,
                title=(channel_metadata or {}).get(account.id, {}).get("title"),
                description=(channel_metadata or {}).get(account.id, {}).get("description"),
                tags=(channel_metadata or {}).get(account.id, {}).get("tags") or None,
                status=UploadTargetStatus.PENDING.value,
                progress_percent=0,
                attempts=0,
                bytes_confirmed=0,
                thumbnail_status=_initial_thumbnail_status(thumbnail_file is not None),
            )
            for account in accounts
        ],
    )
    session.add(job)
    await session.flush()
    return job


async def create_direct_job(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    client_request_id: Optional[str],
    thumbnail_file: Optional[StorageFile],
    title: str,
    description: str,
    tags: list[str],
    category_id: str,
    privacy_status: str,
    publish_at: Optional[datetime],
    made_for_kids: bool,
    default_language: Optional[str],
    notify_subscribers: bool,
    source_file_name: str,
    source_content_type: str,
    source_size_bytes: int,
    parallel_upload_limit: int,
    accounts: Sequence[YouTubeAccount],
    channel_metadata: Optional[dict[uuid.UUID, dict]] = None,
    video_options: Optional[dict] = None,
) -> YtUploadJob:
    job = YtUploadJob(
        id=uuid.uuid4(),
        user_id=user_id,
        media_asset_id=None,
        client_request_id=client_request_id,
        source_file_name=source_file_name,
        source_content_type=source_content_type,
        source_size_bytes=source_size_bytes,
        thumbnail_file_id=thumbnail_file.id if thumbnail_file else None,
        thumbnail_file_name=thumbnail_file.original_name if thumbnail_file else None,
        title=title,
        description=description,
        tags=tags,
        category_id=category_id,
        privacy_status=privacy_status,
        publish_at=publish_at,
        made_for_kids=made_for_kids,
        default_language=default_language,
        notify_subscribers=notify_subscribers,
        **(video_options or {}),
        status=UploadJobStatus.RUNNING.value,
        targets=[
            YtUploadTarget(
                id=uuid.uuid4(),
                account_id=account.id,
                channel_id=account.channel_id,
                channel_title=account.channel_title,
                account_nickname=account.nickname,
                title=(channel_metadata or {}).get(account.id, {}).get("title"),
                description=(channel_metadata or {}).get(account.id, {}).get("description"),
                tags=(channel_metadata or {}).get(account.id, {}).get("tags") or None,
                status=UploadTargetStatus.PENDING.value,
                progress_percent=0,
                attempts=0,
                bytes_confirmed=0,
                thumbnail_status=_initial_thumbnail_status(thumbnail_file is not None),
            )
            for account in accounts
        ],
    )
    session.add(job)
    await session.flush()
    return job


async def get_job_by_request(
    session: AsyncSession, user_id: uuid.UUID, client_request_id: str
) -> Optional[YtUploadJob]:
    result = await session.execute(
        select(YtUploadJob)
        .where(
            YtUploadJob.user_id == user_id,
            YtUploadJob.client_request_id == client_request_id,
        )
        .execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()


async def get_job(
    session: AsyncSession, job_id: uuid.UUID, user_id: uuid.UUID
) -> Optional[YtUploadJob]:
    result = await session.execute(
        select(YtUploadJob)
        .where(YtUploadJob.id == job_id, YtUploadJob.user_id == user_id)
        .execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()


async def get_job_by_id(session: AsyncSession, job_id: uuid.UUID) -> Optional[YtUploadJob]:
    result = await session.execute(
        select(YtUploadJob)
        .where(YtUploadJob.id == job_id)
        .execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()


def _apply_job_filters(
    statement,
    *,
    user_id: uuid.UUID,
    status: Optional[UploadJobStatus],
    account_id: Optional[uuid.UUID],
    search: Optional[str],
    date_from: Optional[datetime],
    date_to: Optional[datetime],
):
    statement = statement.where(YtUploadJob.user_id == user_id)
    if status is not None:
        statement = statement.where(YtUploadJob.status == status.value)
    if account_id is not None:
        statement = statement.where(
            YtUploadJob.id.in_(
                select(YtUploadTarget.job_id).where(YtUploadTarget.account_id == account_id)
            )
        )
    if search:
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        statement = statement.where(YtUploadJob.title.ilike(f"%{escaped}%", escape="\\"))
    if date_from is not None:
        statement = statement.where(YtUploadJob.created_at >= date_from)
    if date_to is not None:
        statement = statement.where(YtUploadJob.created_at <= date_to)
    return statement


async def list_jobs(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    status: Optional[UploadJobStatus],
    account_id: Optional[uuid.UUID],
    search: Optional[str],
    date_from: Optional[datetime],
    date_to: Optional[datetime],
    limit: int,
    offset: int,
) -> tuple[list[YtUploadJob], int]:
    filters = {
        "user_id": user_id,
        "status": status,
        "account_id": account_id,
        "search": search,
        "date_from": date_from,
        "date_to": date_to,
    }
    total = await session.scalar(
        _apply_job_filters(select(func.count()).select_from(YtUploadJob), **filters)
    )
    result = await session.execute(
        _apply_job_filters(select(YtUploadJob), **filters)
        .order_by(YtUploadJob.created_at.desc(), YtUploadJob.id)
        .limit(limit)
        .offset(offset)
    )
    return list(result.scalars().all()), int(total or 0)


async def get_accounts_by_ids(
    session: AsyncSession, account_ids: Sequence[uuid.UUID], user_id: uuid.UUID
) -> dict[uuid.UUID, YouTubeAccount]:
    if not account_ids:
        return {}
    result = await session.execute(
        select(YouTubeAccount).where(
            YouTubeAccount.id.in_(list(account_ids)),
            YouTubeAccount.user_id == user_id,
        )
    )
    return {account.id: account for account in result.scalars().all()}


async def get_account_emails(
    session: AsyncSession, account_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, Optional[str]]:
    if not account_ids:
        return {}
    rows = await session.execute(
        select(YouTubeAccount.id, YouTubeAccount.google_email).where(
            YouTubeAccount.id.in_(list(account_ids))
        )
    )
    return {row[0]: row[1] for row in rows.all()}


async def get_target(session: AsyncSession, target_id: uuid.UUID) -> Optional[YtUploadTarget]:
    result = await session.execute(
        select(YtUploadTarget)
        .where(YtUploadTarget.id == target_id)
        .execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()


async def claim_next_target(
    session: AsyncSession, *, now: datetime
) -> Optional[YtUploadTarget]:
    statement = (
        select(YtUploadTarget)
        .join(YtUploadJob, YtUploadJob.id == YtUploadTarget.job_id)
        .join(YtMediaAsset, YtMediaAsset.id == YtUploadJob.media_asset_id)
        .where(
            YtMediaAsset.status == MediaAssetStatus.READY.value,
            or_(
                YtUploadTarget.status == UploadTargetStatus.PENDING.value,
                and_(
                    YtUploadTarget.status == UploadTargetStatus.RETRYING.value,
                    YtUploadTarget.next_attempt_at <= now,
                ),
            ),
        )
        .order_by(YtUploadTarget.created_at, YtUploadTarget.id)
        .limit(1)
        .with_for_update(skip_locked=True, of=YtUploadTarget)
        .execution_options(populate_existing=True)
    )
    target = (await session.execute(statement)).scalar_one_or_none()
    if target is None:
        return None

    job_limit = await session.scalar(
        select(YtUploadJob.parallel_upload_limit).where(YtUploadJob.id == target.job_id)
    )
    uploading_in_job = await session.scalar(
        select(func.count())
        .select_from(YtUploadTarget)
        .where(
            YtUploadTarget.job_id == target.job_id,
            YtUploadTarget.status == UploadTargetStatus.UPLOADING.value,
        )
    )
    if int(uploading_in_job or 0) >= max(1, int(job_limit or 1)):
        return None

    size = await session.scalar(
        select(YtUploadJob.source_size_bytes).where(YtUploadJob.id == target.job_id)
    )
    _activate_target(target, size, now)
    await session.flush()
    return target


def _activate_target(target: YtUploadTarget, size: Optional[int], now: datetime) -> None:
    """Turn a waiting target into a running one and give it a fresh lease."""
    resumed = bool(target.resumable_uri) and bool(size)
    target.status = UploadTargetStatus.UPLOADING.value
    target.attempts = target.attempts + 1
    target.progress_percent = (
        min(int(target.bytes_confirmed * 100 / size), 99) if resumed else 0
    )
    if not resumed:
        target.bytes_confirmed = 0
    target.locked_at = now
    target.lease_token = uuid.uuid4().hex
    target.next_attempt_at = None
    target.finished_at = None
    if target.started_at is None:
        target.started_at = now


async def claim_for_dispatch(
    session: AsyncSession,
    *,
    now: datetime,
    total_slots: int,
    user_min_slots: int,
    job_cap: int,
    candidate_limit: int,
    job_cap_mid: int = 0,
    job_cap_high: int = 0,
) -> list[tuple[uuid.UUID, str, uuid.UUID]]:
    """Claim the next targets for the Celery workers, fairly (see utils/yt_dispatch.py).

    Returns (target_id, lease_token, job_id) for each claimed target. The claim only
    marks the target as UPLOADING with a new lease; the caller then queues one Celery task
    per target. Call this while holding the dispatcher advisory lock.
    """
    running = (
        await session.execute(
            select(YtUploadJob.user_id, YtUploadTarget.account_id, YtUploadTarget.job_id)
            .join(YtUploadJob, YtUploadJob.id == YtUploadTarget.job_id)
            .where(YtUploadTarget.status == UploadTargetStatus.UPLOADING.value)
        )
    ).all()
    free_slots = total_slots - len(running)
    if free_slots <= 0:
        return []

    rows = (
        await session.execute(
            select(YtUploadTarget, YtUploadJob.user_id, YtUploadJob.source_size_bytes)
            .join(YtUploadJob, YtUploadJob.id == YtUploadTarget.job_id)
            .join(YtMediaAsset, YtMediaAsset.id == YtUploadJob.media_asset_id)
            .where(
                YtMediaAsset.status == MediaAssetStatus.READY.value,
                or_(
                    YtUploadTarget.status == UploadTargetStatus.PENDING.value,
                    and_(
                        YtUploadTarget.status == UploadTargetStatus.RETRYING.value,
                        YtUploadTarget.next_attempt_at <= now,
                    ),
                ),
            )
            .order_by(YtUploadTarget.created_at, YtUploadTarget.id)
            .limit(candidate_limit)
            .with_for_update(skip_locked=True, of=YtUploadTarget)
            .execution_options(populate_existing=True)
        )
    ).all()
    if not rows:
        return []

    by_id = {target.id: (target, size) for target, _, size in rows}
    waiting = [
        WaitingTarget(
            target_id=target.id,
            user_id=user_id,
            job_id=target.job_id,
            account_id=target.account_id,
            order=index,
        )
        for index, (target, user_id, _) in enumerate(rows)
    ]
    active_users = {row[0] for row in running} | {item.user_id for item in waiting}
    chosen = fair_select(
        waiting,
        free_slots=free_slots,
        active_by_user=Counter(row[0] for row in running),
        active_accounts=[row[1] for row in running if row[1] is not None],
        active_by_job=Counter(row[2] for row in running),
        job_cap=effective_job_cap(
            job_cap,
            free_slots=free_slots,
            total_slots=total_slots,
            cap_mid=job_cap_mid,
            cap_high=job_cap_high,
        ),
        cap_per_user=user_cap(total_slots, len(active_users), user_min_slots),
    )

    claimed = []
    for item in chosen:
        target, size = by_id[item.target_id]
        _activate_target(target, size, now)
        claimed.append((target.id, str(target.lease_token), target.job_id))
    await session.flush()
    return claimed


async def waiting_context(
    session: AsyncSession, job: YtUploadJob, *, now: datetime, media_ready: bool, job_cap: int
) -> dict[uuid.UUID, tuple[Optional[int], Optional[str]]]:
    """For each waiting target of a job: (queue position, reason it has not started).

    The position counts every due target waiting for a worker, from all users, oldest
    first (1 = next). It is an estimate: the dispatcher also rotates between users.
    """
    mine = [t for t in job.targets if t.status in WAITING_TARGET_STATUSES]
    if not mine:
        return {}

    ahead = (
        await session.execute(
            select(YtUploadTarget.id)
            .join(YtUploadJob, YtUploadJob.id == YtUploadTarget.job_id)
            .join(YtMediaAsset, YtMediaAsset.id == YtUploadJob.media_asset_id)
            .where(
                YtMediaAsset.status == MediaAssetStatus.READY.value,
                or_(
                    YtUploadTarget.status == UploadTargetStatus.PENDING.value,
                    and_(
                        YtUploadTarget.status == UploadTargetStatus.RETRYING.value,
                        YtUploadTarget.next_attempt_at <= now,
                    ),
                ),
            )
            .order_by(YtUploadTarget.created_at, YtUploadTarget.id)
            .limit(5000)
        )
    ).scalars().all()
    position = {target_id: index + 1 for index, target_id in enumerate(ahead)}

    account_ids = [t.account_id for t in mine if t.account_id is not None]
    busy_accounts: set = set()
    if account_ids:
        busy_accounts = set(
            (
                await session.execute(
                    select(YtUploadTarget.account_id).where(
                        YtUploadTarget.account_id.in_(account_ids),
                        YtUploadTarget.status == UploadTargetStatus.UPLOADING.value,
                    )
                )
            ).scalars().all()
        )
    job_running = sum(1 for t in job.targets if t.status == UploadTargetStatus.UPLOADING.value)

    result: dict[uuid.UUID, tuple[Optional[int], Optional[str]]] = {}
    for target in mine:
        reason = waiting_reason(
            status=target.status,
            error_code=target.error_code,
            next_attempt_at=ensure_utc(target.next_attempt_at) if target.next_attempt_at else None,
            now=now,
            media_ready=media_ready,
            account_busy=target.account_id in busy_accounts,
            job_at_limit=job_running >= max(1, job_cap),
        )
        result[target.id] = (position.get(target.id), reason)
    return result


async def touch_target(
    session: AsyncSession,
    target_id: uuid.UUID,
    lease_token: str,
    *,
    now: datetime,
    progress: Optional[int] = None,
    bytes_confirmed: Optional[int] = None,
) -> bool:
    values: dict = {"locked_at": now}
    if progress is not None:
        values["progress_percent"] = progress
    if bytes_confirmed is not None:
        values["bytes_confirmed"] = bytes_confirmed
    result = await session.execute(
        update(YtUploadTarget)
        .where(
            YtUploadTarget.id == target_id,
            YtUploadTarget.status == UploadTargetStatus.UPLOADING.value,
            YtUploadTarget.lease_token == lease_token,
        )
        .values(**values)
    )
    return (result.rowcount or 0) > 0


async def save_session(
    session: AsyncSession,
    target_id: uuid.UUID,
    lease_token: str,
    *,
    encrypted_uri: Optional[str],
) -> bool:
    result = await session.execute(
        update(YtUploadTarget)
        .where(
            YtUploadTarget.id == target_id,
            YtUploadTarget.status == UploadTargetStatus.UPLOADING.value,
            YtUploadTarget.lease_token == lease_token,
        )
        .values(resumable_uri=encrypted_uri, bytes_confirmed=0, progress_percent=0)
    )
    return (result.rowcount or 0) > 0


async def release_stale_targets(
    session: AsyncSession,
    *,
    cutoff: datetime,
    max_attempts: int,
    now: datetime,
    forgive_unstarted: bool = False,
) -> set[uuid.UUID]:
    """Take back uploads whose worker went silent.

    ``forgive_unstarted`` (Celery mode): a target that never opened a YouTube session was
    probably only waiting in the queue or its worker died at once, so it is put back
    WITHOUT using up one of its attempts.
    """
    result = await session.execute(
        select(YtUploadTarget)
        .where(
            YtUploadTarget.status == UploadTargetStatus.UPLOADING.value,
            or_(YtUploadTarget.locked_at.is_(None), YtUploadTarget.locked_at < cutoff),
        )
        .with_for_update(skip_locked=True)
        .execution_options(populate_existing=True)
    )
    job_ids: set[uuid.UUID] = set()
    for target in result.scalars().all():
        job_ids.add(target.job_id)
        target.locked_at = None
        target.lease_token = None
        if forgive_unstarted and not target.resumable_uri and not target.bytes_confirmed:
            target.status = UploadTargetStatus.PENDING.value
            target.attempts = max(target.attempts - 1, 0)
        elif target.attempts >= max_attempts:
            target.status = UploadTargetStatus.FAILED.value
            target.error_code = "interrupted"
            target.error_message = "The upload was interrupted and could not be completed."
            target.finished_at = now
        else:
            target.status = UploadTargetStatus.PENDING.value
    await session.flush()
    return job_ids


async def mark_target_done(
    session: AsyncSession,
    target_id: uuid.UUID,
    lease_token: str,
    *,
    video_id: str,
    video_url: str,
    now: datetime,
) -> bool:
    result = await session.execute(
        update(YtUploadTarget)
        .where(
            YtUploadTarget.id == target_id,
            YtUploadTarget.lease_token == lease_token,
            YtUploadTarget.status == UploadTargetStatus.UPLOADING.value,
        )
        .values(
            status=UploadTargetStatus.DONE.value,
            progress_percent=100,
            youtube_video_id=video_id,
            youtube_url=video_url,
            error_code=None,
            error_message=None,
            locked_at=None,
            lease_token=None,
            next_attempt_at=None,
            resumable_uri=None,
            finished_at=now,
        )
    )
    return (result.rowcount or 0) > 0


async def mark_target_retrying(
    session: AsyncSession,
    target: YtUploadTarget,
    *,
    code: str,
    message: str,
    next_attempt_at: datetime,
) -> None:
    target.status = UploadTargetStatus.RETRYING.value
    target.error_code = code
    target.error_message = shorten(message)
    target.next_attempt_at = next_attempt_at
    target.locked_at = None
    target.lease_token = None
    await session.flush()


async def mark_target_failed(
    session: AsyncSession,
    target: YtUploadTarget,
    *,
    code: str,
    message: str,
    now: datetime,
) -> None:
    target.status = UploadTargetStatus.FAILED.value
    target.error_code = code
    target.error_message = shorten(message)
    target.next_attempt_at = None
    target.locked_at = None
    target.lease_token = None
    target.finished_at = now
    await session.flush()


async def requeue_target(session: AsyncSession, target: YtUploadTarget) -> None:
    target.status = UploadTargetStatus.PENDING.value
    target.attempts = max(target.attempts - 1, 0)
    target.locked_at = None
    target.lease_token = None
    await session.flush()


async def set_thumbnail_result(
    session: AsyncSession,
    target_id: uuid.UUID,
    *,
    status: ThumbnailStatus,
    error: Optional[str],
) -> None:
    await session.execute(
        update(YtUploadTarget)
        .where(YtUploadTarget.id == target_id)
        .values(thumbnail_status=status.value, thumbnail_error=shorten(error))
    )


async def defer_waiting_targets(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    code: str,
    message: str,
    fail_message: Optional[str] = None,
    resume_at: datetime,
    now: datetime,
) -> set[uuid.UUID]:
    rows = (
        await session.execute(
            select(YtUploadTarget, YtMediaAsset.expires_at)
            .join(YtUploadJob, YtUploadJob.id == YtUploadTarget.job_id)
            .join(YtMediaAsset, YtMediaAsset.id == YtUploadJob.media_asset_id)
            .where(
                YtUploadJob.user_id == user_id,
                YtUploadTarget.status.in_(WAITING_TARGET_STATUSES),
            )
            .execution_options(populate_existing=True)
        )
    ).all()
    job_ids: set[uuid.UUID] = set()
    for target, expires_at in rows:
        job_ids.add(target.job_id)
        deadline = ensure_utc(expires_at) if expires_at is not None else None
        if deadline is not None and resume_at >= deadline:
            target.status = UploadTargetStatus.FAILED.value
            target.error_code = code
            target.error_message = shorten(fail_message or message)
            target.next_attempt_at = None
            target.finished_at = now
        else:
            target.status = UploadTargetStatus.RETRYING.value
            target.error_code = code
            target.error_message = shorten(message)
            target.next_attempt_at = resume_at
        target.locked_at = None
        target.lease_token = None
    await session.flush()
    return job_ids


async def fail_job_targets(
    session: AsyncSession,
    job_id: uuid.UUID,
    *,
    code: str,
    message: str,
    now: datetime,
) -> int:
    result = await session.execute(
        update(YtUploadTarget)
        .where(
            YtUploadTarget.job_id == job_id,
            YtUploadTarget.status.in_(ACTIVE_TARGET_STATUSES),
        )
        .values(
            status=UploadTargetStatus.FAILED.value,
            error_code=code,
            error_message=shorten(message),
            next_attempt_at=None,
            locked_at=None,
            lease_token=None,
            resumable_uri=None,
            finished_at=now,
        )
    )
    return result.rowcount or 0


async def count_uploading_targets(session: AsyncSession, job_id: uuid.UUID) -> int:
    total = await session.scalar(
        select(func.count())
        .select_from(YtUploadTarget)
        .where(
            YtUploadTarget.job_id == job_id,
            YtUploadTarget.status == UploadTargetStatus.UPLOADING.value,
        )
    )
    return int(total or 0)


async def count_active_targets(session: AsyncSession, job_id: uuid.UUID) -> int:
    """Count targets that still need the source file: pending, uploading, or retrying."""
    total = await session.scalar(
        select(func.count())
        .select_from(YtUploadTarget)
        .where(
            YtUploadTarget.job_id == job_id,
            YtUploadTarget.status.in_(ACTIVE_TARGET_STATUSES),
        )
    )
    return int(total or 0)


async def cancel_active_targets(
    session: AsyncSession, job_id: uuid.UUID, *, now: datetime
) -> int:
    result = await session.execute(
        update(YtUploadTarget)
        .where(
            YtUploadTarget.job_id == job_id,
            YtUploadTarget.status.in_(ACTIVE_TARGET_STATUSES),
        )
        .values(
            status=UploadTargetStatus.CANCELLED.value,
            next_attempt_at=None,
            locked_at=None,
            lease_token=None,
            resumable_uri=None,
            finished_at=now,
        )
    )
    return result.rowcount or 0


async def reset_targets(
    session: AsyncSession, target_ids: Sequence[uuid.UUID], *, has_thumbnail: bool
) -> None:
    if not target_ids:
        return
    await session.execute(
        update(YtUploadTarget)
        .where(YtUploadTarget.id.in_(list(target_ids)))
        .values(
            status=UploadTargetStatus.PENDING.value,
            attempts=0,
            next_attempt_at=None,
            locked_at=None,
            lease_token=None,
            finished_at=None,
            error_code=None,
            error_message=None,
            thumbnail_status=_initial_thumbnail_status(has_thumbnail),
            thumbnail_error=None,
        )
    )


async def refresh_job_status(session: AsyncSession, job_id: uuid.UUID) -> UploadJobStatus:
    await session.execute(
        select(YtUploadJob.id).where(YtUploadJob.id == job_id).with_for_update()
    )
    statuses = (
        (
            await session.execute(
                select(YtUploadTarget.status).where(YtUploadTarget.job_id == job_id)
            )
        )
        .scalars()
        .all()
    )
    new_status = compute_job_status(statuses)
    if new_status is UploadJobStatus.QUEUED:
        media_status = await session.scalar(
            select(YtMediaAsset.status)
            .join(YtUploadJob, YtUploadJob.media_asset_id == YtMediaAsset.id)
            .where(YtUploadJob.id == job_id)
        )
        if media_status == MediaAssetStatus.UPLOADING.value:
            new_status = UploadJobStatus.UPLOADING_MEDIA
    await session.execute(
        update(YtUploadJob)
        .where(YtUploadJob.id == job_id)
        .values(status=new_status.value, updated_at=utc_now())
    )
    return new_status


async def release_quota(
    session: AsyncSession, *, user_id: uuid.UUID, day: date
) -> None:
    await session.execute(
        update(YtUploadQuotaDay)
        .where(
            YtUploadQuotaDay.user_id == user_id,
            YtUploadQuotaDay.day == day,
            YtUploadQuotaDay.calls > 0,
        )
        .values(calls=YtUploadQuotaDay.calls - 1, updated_at=utc_now())
    )


async def count_waiting_targets(session: AsyncSession, user_id: uuid.UUID) -> int:
    total = await session.scalar(
        select(func.count())
        .select_from(YtUploadTarget)
        .join(YtUploadJob, YtUploadJob.id == YtUploadTarget.job_id)
        .where(
            YtUploadJob.user_id == user_id,
            YtUploadTarget.status.in_(WAITING_TARGET_STATUSES),
        )
    )
    return int(total or 0)


async def get_quota_calls(session: AsyncSession, user_id: uuid.UUID, day: date) -> int:
    calls = await session.scalar(
        select(YtUploadQuotaDay.calls).where(
            YtUploadQuotaDay.user_id == user_id, YtUploadQuotaDay.day == day
        )
    )
    return int(calls or 0)


async def try_reserve_quota(
    session: AsyncSession, *, user_id: uuid.UUID, day: date, limit: int
) -> bool:
    if limit <= 0:
        return False
    for _ in range(2):
        result = await session.execute(
            update(YtUploadQuotaDay)
            .where(
                YtUploadQuotaDay.user_id == user_id,
                YtUploadQuotaDay.day == day,
                YtUploadQuotaDay.calls < limit,
            )
            .values(calls=YtUploadQuotaDay.calls + 1, updated_at=utc_now())
        )
        if (result.rowcount or 0) > 0:
            return True
        existing = await session.scalar(
            select(YtUploadQuotaDay.day).where(
                YtUploadQuotaDay.user_id == user_id, YtUploadQuotaDay.day == day
            )
        )
        if existing is not None:
            return False
        session.add(YtUploadQuotaDay(user_id=user_id, day=day, calls=1, updated_at=utc_now()))
        try:
            await session.flush()
            return True
        except IntegrityError:
            await session.rollback()
    return False


async def flag_account_needs_reconnect(session: AsyncSession, account_id: uuid.UUID) -> None:
    await session.execute(
        update(YouTubeAccount)
        .where(YouTubeAccount.id == account_id)
        .values(needs_reconnect=True)
    )


async def mark_account_used(
    session: AsyncSession, account_id: uuid.UUID, *, now: datetime
) -> None:
    await session.execute(
        update(YouTubeAccount).where(YouTubeAccount.id == account_id).values(last_used_at=now)
    )


async def list_stuck_job_ids(session: AsyncSession, *, limit: int) -> list[uuid.UUID]:
    active = (
        select(YtUploadTarget.id)
        .where(
            YtUploadTarget.job_id == YtUploadJob.id,
            YtUploadTarget.status.in_(ACTIVE_TARGET_STATUSES),
        )
        .exists()
    )
    result = await session.execute(
        select(YtUploadJob.id)
        .where(
            YtUploadJob.status.in_(
                (UploadJobStatus.QUEUED.value, UploadJobStatus.RUNNING.value)
            ),
            ~active,
        )
        .limit(limit)
    )
    return list(result.scalars().all())