# app/workers/sync_dispatch.py
"""Start an analytics sync that was already claimed in the database.

inprocess mode: runs in the API process after the response (FastAPI background task,
one after the other, so "Sync all" never fires many YouTube calls at once).
celery mode:    queues ``hubbly.sync_channel`` on the "sync" queue; a worker runs it.
"""
import logging
import uuid

from fastapi import BackgroundTasks

from app.config import settings
from app.service.yt_analytics import YtAnalyticsService, run_sync_job

logger = logging.getLogger(__name__)

_QUEUE_FAILED = "The sync could not be started. Please try again in a few minutes."


def _send_to_celery(user_id: uuid.UUID, account_id: uuid.UUID) -> None:
    from app.core.celery_app import celery_app

    celery_app.send_task(
        "hubbly.sync_channel",
        args=[str(user_id), str(account_id)],
        queue=settings.celery_sync_queue,
        expires=settings.yt_analytics_sync_stale_seconds,
    )


async def schedule_channel_sync(
    background_tasks: BackgroundTasks,
    session,
    user_id: uuid.UUID,
    account_id: uuid.UUID,
) -> bool:
    """Hand a claimed sync to its runner. If that is impossible the claim is released as a
    failed sync (short cooldown) instead of staying 'running' for 15 minutes."""
    if not settings.celery_mode:
        background_tasks.add_task(run_sync_job, user_id, account_id)
        return True
    try:
        import asyncio

        await asyncio.to_thread(_send_to_celery, user_id, account_id)
        return True
    except Exception:
        logger.exception("Could not queue the analytics sync of account %s", account_id)
        await YtAnalyticsService(session).fail_unstarted_sync(account_id, _QUEUE_FAILED)
        return False