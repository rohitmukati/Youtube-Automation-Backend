# app/core/celery_app.py
"""The Celery application (queues, reliability settings, Beat schedule).

Run (see README / docs for the full commands):
    celery -A app.core.celery_app:celery_app worker -Q uploads -P threads -c 20
    celery -A app.core.celery_app:celery_app worker -Q default -P threads -c 2
    celery -A app.core.celery_app:celery_app beat

Why these settings:
* acks_late + reject_on_worker_lost: a task is only removed from the queue after it
  finished, so a crashed worker does not lose it. The database lease decides what is real,
  so a redelivered message for finished/cancelled work does nothing.
* prefetch 1: a worker never hoards tasks it is not running.
* no result backend: every result lives in Postgres (the target row), nothing in Redis.
"""
from celery import Celery

from app.config import settings

broker = settings.celery_broker
if broker is None:
    raise RuntimeError("Celery needs REDIS_URL (or CELERY_BROKER_URL) to be set")

celery_app = Celery("hubbly", broker=broker, include=["app.workers.celery_tasks"])

celery_app.conf.update(
    task_default_queue=settings.celery_default_queue,
    task_routes={
        "hubbly.upload_target": {"queue": settings.celery_upload_queue},
        "hubbly.dispatch_uploads": {"queue": settings.celery_default_queue},
        "hubbly.sweep_uploads": {"queue": settings.celery_default_queue},
        "hubbly.reap_media": {"queue": settings.celery_default_queue},
        "hubbly.sync_channel": {"queue": settings.celery_sync_queue},
    },
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_ignore_result=True,
    task_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    broker_connection_retry_on_startup=True,
    broker_transport_options={
        "visibility_timeout": settings.celery_visibility_timeout_seconds,
        "socket_keepalive": True,
        "retry_on_timeout": True,
    },
    worker_hijack_root_logger=False,
    beat_schedule={
        "dispatch-uploads": {
            "task": "hubbly.dispatch_uploads",
            "schedule": settings.upload_dispatch_interval_seconds,
            "options": {"expires": 30},
        },
        "sweep-uploads": {
            "task": "hubbly.sweep_uploads",
            "schedule": float(settings.yt_upload_stale_sweep_seconds),
            "options": {"expires": 60},
        },
        "reap-media": {
            "task": "hubbly.reap_media",
            "schedule": float(settings.media_reaper_beat_seconds),
            "options": {"expires": 240},
        },
    },
)