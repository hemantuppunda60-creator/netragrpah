"""Celery application for NetraGraph workers."""

from __future__ import annotations

from celery import Celery

from app.config import get_settings

settings = get_settings()

celery_app = Celery(
    "netragraph",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
    include=["app.pipeline.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    task_queues={
        "default": {},
        "ingest": {},
        "analytics": {},
    },
    task_default_queue="default",
    beat_schedule={
        "expire-access-requests-hourly": {
            "task": "app.pipeline.tasks.expire_access_requests",
            "schedule": 3600.0,
        },
    },
)
