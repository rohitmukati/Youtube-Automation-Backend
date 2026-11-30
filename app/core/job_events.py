# app/core/job_events.py
"""Wake-up signals for live upload updates (Redis pub/sub).

Workers (and the API itself) call ``publish_job_event`` whenever something visible about
an upload changed. Every API process runs ONE Redis subscriber (``hub``) that wakes the
SSE streams of that job, so an idle upload costs nothing and a change reaches the browser
within about a second.

The signal carries no data: the stream reads the truth from Postgres. Losing a signal
is harmless, because every stream also checks the database on a timer.
Redis is optional: without it the streams simply check the database every few seconds.
"""
import asyncio
import contextlib
import logging
import threading
import time
import uuid
from typing import Any, Iterator, Optional

from app.config import settings
from app.core.redis import key

logger = logging.getLogger(__name__)


def channel_for(job_id: Any) -> str:
    return key("jobev", str(job_id))


def job_id_from_channel(channel: str) -> str:
    return channel.rsplit(":", 1)[-1]


# ───────────────────────── publishing (sync, thread safe) ─────────────────────────

_publisher: Optional[Any] = None
_publisher_lock = threading.Lock()
_publish_retry_at = 0.0


def _get_publisher() -> Optional[Any]:
    """A small SYNC client. Sync on purpose: it works from any thread or event loop
    (Celery tasks each run their own loop, so a shared async client would break)."""
    global _publisher
    if not settings.redis_configured:
        return None
    with _publisher_lock:
        if _publisher is None:
            from redis import Redis

            assert settings.redis_url is not None
            _publisher = Redis.from_url(
                settings.redis_url.get_secret_value(),
                socket_connect_timeout=0.5,
                socket_timeout=0.5,
                max_connections=10,
                health_check_interval=30,
            )
        return _publisher


def publish_job_event(job_id: Any) -> None:
    """Tell the streams of this job that something changed. Never raises."""
    global _publish_retry_at
    now = time.monotonic()
    if now < _publish_retry_at:
        return
    try:
        client = _get_publisher()
        if client is None:
            return
        client.publish(channel_for(job_id), "1")
    except Exception:
        _publish_retry_at = now + settings.redis_failure_cooldown_seconds
        logger.warning("Could not publish a job event, streams will use their timer", exc_info=True)


def publish_job_events(job_ids: Any) -> None:
    for job_id in set(job_ids):
        publish_job_event(job_id)


async def publish_job_event_async(job_id: Any) -> None:
    if settings.redis_configured:
        await asyncio.to_thread(publish_job_event, job_id)


async def publish_job_events_async(job_ids: Any) -> None:
    ids = set(job_ids)
    if ids and settings.redis_configured:
        await asyncio.to_thread(publish_job_events, ids)


# ───────────────────────── subscribing (async, API process) ─────────────────────────


class JobEventHub:
    """One Redis subscription per process, fanned out to the waiting streams."""

    def __init__(self) -> None:
        self._waiters: dict[str, set[asyncio.Event]] = {}
        self._task: Optional[asyncio.Task] = None
        self._listening = False

    @property
    def listening(self) -> bool:
        """True while the Redis subscription is up (wake-ups can arrive)."""
        return self._listening

    @contextlib.contextmanager
    def subscribe(self, job_id: Any) -> Iterator[asyncio.Event]:
        """Register BEFORE reading the database, so a change in between is not missed."""
        name = str(job_id)
        event = asyncio.Event()
        self._waiters.setdefault(name, set()).add(event)
        self._ensure_running()
        try:
            yield event
        finally:
            bucket = self._waiters.get(name)
            if bucket is not None:
                bucket.discard(event)
                if not bucket:
                    del self._waiters[name]

    def wake(self, job_id: str) -> None:
        for event in tuple(self._waiters.get(job_id, ())):
            event.set()

    def _ensure_running(self) -> None:
        if not settings.redis_configured:
            return
        if self._task is None or self._task.done():
            self._task = asyncio.get_running_loop().create_task(self._listen())

    async def _listen(self) -> None:
        from app.core.redis import get_redis

        delay = 1.0
        pattern = channel_for("*")
        while True:
            pubsub = None
            try:
                client = get_redis()
                if client is None:
                    return
                pubsub = client.pubsub(ignore_subscribe_messages=True)
                await pubsub.psubscribe(pattern)
                self._listening = True
                delay = 1.0
                while True:
                    message = await pubsub.get_message(
                        ignore_subscribe_messages=True, timeout=5.0
                    )
                    if message is None:
                        if not self._waiters:
                            return  # nobody listens: free the connection, restart on demand
                        continue
                    channel = message.get("channel")
                    if isinstance(channel, bytes):
                        channel = channel.decode()
                    if channel:
                        self.wake(job_id_from_channel(channel))
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning("Job event subscription lost, retrying in %.0fs", delay, exc_info=True)
            finally:
                self._listening = False
                if pubsub is not None:
                    with contextlib.suppress(Exception):
                        await pubsub.aclose()
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30.0)
            # Wake everybody so they re-read the database after an outage.
            for name in tuple(self._waiters):
                self.wake(name)

    async def close(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(BaseException):
                await task
        self._listening = False


hub = JobEventHub()


async def close_job_events() -> None:
    await hub.close()
    global _publisher
    with _publisher_lock:
        client, _publisher = _publisher, None
    if client is not None:
        with contextlib.suppress(Exception):
            client.close()