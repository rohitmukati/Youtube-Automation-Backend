# app/service/yt_upload_events.py
"""Live status of one upload job as a Server-Sent Events stream.

What the browser receives
    event: snapshot   the full job detail (same JSON as GET /uploads/{id}); sent first and
                      again every time something changed
    event: done       the job is finished, the stream ends
    event: error      {"code": "not_found" | ...}, the stream ends
    event: reconnect  the stream reached its maximum age, connect again
    : ping            comment line every few seconds (keeps proxies from closing the stream)

How it stays cheap
    The truth is always read from Postgres. Workers only send a tiny wake-up signal
    through Redis when something changed, so a job that is just waiting costs nothing.
    A database read happens at most once per second per stream, and without Redis the
    stream checks every few seconds, so live updates still work (just a little slower).
"""
import asyncio
import logging
import time
import uuid
from collections import Counter
from typing import AsyncIterator, Awaitable, Callable, Optional

from app.config import settings
from app.core.database import SessionFactory
from app.core.exceptions import NotFoundError, RateLimitedError
from app.core.job_events import JobEventHub, hub as default_hub
from app.utils.sse import format_comment, format_event, format_retry
from app.utils.yt_channel_management import UploadJobStatus

logger = logging.getLogger(__name__)

_FINAL = {
    UploadJobStatus.COMPLETED.value,
    UploadJobStatus.PARTIALLY_COMPLETED.value,
    UploadJobStatus.FAILED.value,
    UploadJobStatus.CANCELLED.value,
}

# Streams currently open in THIS process, per user (a simple guard against one user
# opening hundreds of connections).
_open_streams: Counter = Counter()


def is_finished(status: str, active_count: int) -> bool:
    """Same rule as the frontend: a final status AND no channel still active."""
    return status in _FINAL and active_count == 0


def check_stream_allowed(user_id: uuid.UUID) -> None:
    if _open_streams[user_id] >= settings.upload_stream_max_per_user:
        raise RateLimitedError(5, "Too many live views are open. Close one and try again.")


async def load_snapshot_for_route(user_id: uuid.UUID, job_id: uuid.UUID) -> tuple[str, bool]:
    """First read, done by the route so an unknown job answers 404 instead of a stream."""
    return await _load_snapshot(user_id, job_id)


async def _load_snapshot(user_id: uuid.UUID, job_id: uuid.UUID) -> tuple[str, bool]:
    """(json, finished). A fresh session per read, so no connection is held between reads."""
    from app.service.yt_channel_management import YtChannelManagementService

    async with SessionFactory() as session:
        detail = await YtChannelManagementService(session).get_upload(user_id, job_id)
    return detail.model_dump_json(), is_finished(detail.status, detail.active_count)


async def stream_upload_events(
    user_id: uuid.UUID,
    job_id: uuid.UUID,
    is_disconnected: Callable[[], Awaitable[bool]],
    *,
    initial: Optional[tuple[str, bool]] = None,
    load_snapshot: Callable[[uuid.UUID, uuid.UUID], Awaitable[tuple[str, bool]]] = _load_snapshot,
    event_hub: JobEventHub = default_hub,
    clock: Callable[[], float] = time.monotonic,
) -> AsyncIterator[str]:
    _open_streams[user_id] += 1
    try:
        started = clock()
        last_payload: Optional[str] = None
        last_sent = clock()
        sequence = 0
        first_round = initial is not None
        yield format_retry(3000)

        with event_hub.subscribe(job_id) as wake:
            while True:
                if await is_disconnected():
                    return
                if clock() - started > settings.upload_stream_max_seconds:
                    yield format_event("reconnect", "{}")
                    return

                wake.clear()
                try:
                    if initial is not None:
                        # The route already read it (to answer 404 before streaming).
                        payload, finished = initial
                        initial = None
                    else:
                        payload, finished = await load_snapshot(user_id, job_id)
                except NotFoundError:
                    yield format_event("error", '{"code":"not_found"}')
                    return
                except asyncio.CancelledError:
                    raise
                except Exception:
                    # A database hiccup must not end the stream: try again on the next turn.
                    logger.warning("Could not read upload %s for its stream", job_id, exc_info=True)
                    payload, finished = None, False

                if payload is not None and payload != last_payload:
                    sequence += 1
                    last_payload = payload
                    last_sent = clock()
                    yield format_event("snapshot", payload, sequence)
                if finished:
                    yield format_event("done", "{}")
                    return

                await asyncio.sleep(settings.upload_stream_min_interval_seconds)
                if first_round:
                    # A change between the route's read and our subscription would be missed:
                    # read once more right away instead of waiting.
                    first_round = False
                    continue
                tick = (
                    settings.upload_stream_tick_seconds
                    if event_hub.listening
                    else settings.upload_stream_fallback_tick_seconds
                )
                try:
                    await asyncio.wait_for(wake.wait(), timeout=tick)
                except asyncio.TimeoutError:
                    pass
                if clock() - last_sent >= settings.upload_stream_heartbeat_seconds:
                    last_sent = clock()
                    yield format_comment()
    finally:
        _open_streams[user_id] -= 1
        if _open_streams[user_id] <= 0:
            del _open_streams[user_id]