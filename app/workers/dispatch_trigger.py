# app/workers/dispatch_trigger.py
"""Ask the Celery dispatcher to run right now (instead of waiting for the next Beat tick).

Safe to call from anywhere: it does nothing in inprocess mode, and it never raises,
because Beat dispatches every few seconds anyway. Sends the task BY NAME so the API
process does not need to import the task code.
"""
import asyncio
import logging

from app.config import settings

logger = logging.getLogger(__name__)


def kick_dispatcher_sync() -> None:
    if not settings.celery_mode:
        return
    try:
        from app.core.celery_app import celery_app

        celery_app.send_task(
            "hubbly.dispatch_uploads",
            queue=settings.celery_default_queue,
            expires=30,
        )
    except Exception:
        logger.warning("Could not kick the upload dispatcher, Beat will do it", exc_info=True)


async def kick_dispatcher() -> None:
    """Same, from async code (publishing to the broker is a blocking call)."""
    if not settings.celery_mode:
        return
    await asyncio.to_thread(kick_dispatcher_sync)