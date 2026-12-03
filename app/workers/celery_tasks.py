# app/workers/celery_tasks.py
"""Celery tasks for publishing videos.

    dispatch_uploads  every few seconds (Beat) and on demand: claims the next targets
                      fairly and queues one upload_target task for each.
    upload_target     uploads ONE target (one video to one channel).
    sweep_uploads     takes back uploads whose worker went silent.
    reap_media        deletes abandoned / expired / finished files from storage.

Every task runs its own event loop (asyncio.run) with its own small database engine,
because asyncpg connections belong to the loop that opened them.
"""
import asyncio
import logging
import threading
import uuid
from typing import Any, Awaitable, Callable

from celery import shared_task
from celery.signals import worker_shutting_down
from sqlalchemy import func, select

from app.config import settings
from app.core.celery_app import celery_app  # noqa: F401  (registers the app for shared_task)
from app.core.database import build_task_session_factory
from app.core.job_events import publish_job_events_async
from app.crud import yt_channel_management as crud
from app.service.yt_media_upload import run_reaper_once
from app.utils.datetime_utils import utc_now
from app.workers.dispatch_trigger import kick_dispatcher_sync
from app.workers.yt_channel_management import YtUploadWorker

logger = logging.getLogger(__name__)

# Set when this Celery worker is asked to stop. Running uploads see it, stop at the next
# chunk, and put their target back so another worker resumes from the confirmed byte.
SHUTDOWN = threading.Event()


@worker_shutting_down.connect
def _on_worker_shutdown(**_: Any) -> None:
    SHUTDOWN.set()


def run_with_session(work: Callable[[Any], Awaitable[Any]]) -> Any:
    """Run ``work(session_factory)`` in a fresh event loop with a private engine."""

    async def runner() -> Any:
        engine, factory = build_task_session_factory()
        try:
            return await work(factory)
        finally:
            await engine.dispose()

    return asyncio.run(runner())


# ───────────────────────── dispatcher ─────────────────────────


async def dispatch_once(factory) -> list[tuple[uuid.UUID, str, uuid.UUID]]:
    """Claim fair targets under the advisory lock and return them. Pure DB work."""
    async with factory() as session:
        locked = await session.scalar(
            select(func.pg_try_advisory_xact_lock(settings.upload_dispatch_lock_id))
        )
        if not locked:
            return []
        claimed = await crud.claim_for_dispatch(
            session,
            now=utc_now(),
            total_slots=settings.upload_total_slots,
            user_min_slots=settings.upload_user_min_slots,
            job_cap=settings.upload_parallel_per_job,
            job_cap_mid=settings.upload_parallel_per_job_mid,
            job_cap_high=settings.upload_parallel_per_job_high,
            candidate_limit=settings.upload_dispatch_candidate_limit,
        )
        await session.commit()

    if claimed:
        async with factory() as session:
            job_ids = sorted({job_id for _, _, job_id in claimed})
            for job_id in job_ids:
                await crud.refresh_job_status(session, job_id)
            await session.commit()
        await publish_job_events_async(job_ids)
    return claimed


async def _give_back(factory, claimed: list[tuple[uuid.UUID, str, uuid.UUID]]) -> None:
    """Undo a claim whose task could not be queued (broker down)."""
    worker = YtUploadWorker(factory, executor_workers=1)
    try:
        for target_id, lease_token, _ in claimed:
            await worker._requeue(target_id, lease_token)
    finally:
        worker.close()


@shared_task(name="hubbly.dispatch_uploads", ignore_result=True)
def dispatch_uploads() -> int:
    claimed = run_with_session(dispatch_once)
    queued: list = []
    failed: list = []
    for item in claimed:
        target_id, lease_token, _ = item
        try:
            upload_target.apply_async(
                args=[str(target_id), lease_token],
                queue=settings.celery_upload_queue,
                expires=settings.upload_task_expires_seconds,
            )
            queued.append(item)
        except Exception:
            logger.exception("Could not queue upload task for target %s", target_id)
            failed.append(item)
    if failed:
        run_with_session(lambda factory: _give_back(factory, failed))
    if queued:
        logger.info("Dispatched %d upload tasks", len(queued))
    return len(queued)


# ───────────────────────── upload ─────────────────────────


async def _upload(factory, target_id: uuid.UUID, lease_token: str) -> bool:
    worker = YtUploadWorker(factory, stop_event=SHUTDOWN, executor_workers=2)
    try:
        return await worker.run_single(target_id, lease_token)
    finally:
        worker.close()


@shared_task(
    name="hubbly.upload_target",
    ignore_result=True,
    acks_late=True,
    reject_on_worker_lost=True,
    max_retries=0,
)
def upload_target(target_id: str, lease_token: str) -> None:
    """Upload one video to one channel. Retries are decided by the database (one retry)."""
    tid = uuid.UUID(target_id)
    run_with_session(lambda factory: _upload(factory, tid, lease_token))
    # A slot is free now (or a retry is waiting): let the dispatcher fill it without
    # waiting for the next Beat tick.
    kick_dispatcher_sync()


# ───────────────────────── analytics sync ─────────────────────────


async def _sync_channel(factory, user_id: uuid.UUID, account_id: uuid.UUID) -> None:
    from app.crud import yt_analytics as analytics_crud
    from app.service.yt_analytics import YtAnalyticsService
    from app.utils.yt_analytics import SyncStatus

    async with factory() as session:
        record = await analytics_crud.get_sync(session, account_id)
        # The API claimed this sync (status running). A redelivered message for a sync that
        # already finished must not call YouTube again.
        if record is None or record.status != SyncStatus.RUNNING.value:
            logger.info("Sync of account %s is not claimed any more, skipping", account_id)
            return
        await YtAnalyticsService(session).execute_sync(user_id, account_id)


@shared_task(name="hubbly.sync_channel", ignore_result=True, acks_late=True, max_retries=0)
def sync_channel(user_id: str, account_id: str) -> None:
    run_with_session(
        lambda factory: _sync_channel(factory, uuid.UUID(user_id), uuid.UUID(account_id))
    )


# ───────────────────────── maintenance ─────────────────────────


async def _sweep(factory) -> None:
    worker = YtUploadWorker(factory, executor_workers=1)
    try:
        await worker.sweep_stale()
    finally:
        worker.close()


@shared_task(name="hubbly.sweep_uploads", ignore_result=True)
def sweep_uploads() -> None:
    run_with_session(_sweep)


@shared_task(name="hubbly.reap_media", ignore_result=True)
def reap_media() -> None:
    run_with_session(lambda factory: run_reaper_once(factory))
