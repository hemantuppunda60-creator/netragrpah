"""Transactional outbox and Redis pub/sub live event helpers."""

from __future__ import annotations

import contextlib
import json
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings

LIVE_CHANNEL = "netragraph:live"


def _get_redis():
    import redis as _redis

    return _redis.from_url(get_settings().REDIS_URL, decode_responses=True)


def write_change_event(
    db: Session,
    kind: str,
    payload: dict[str, Any] | None = None,
    *,
    case_id: uuid.UUID | str | None = None,
    entity_ref: str | None = None,
) -> int:
    """Insert a row into change_events within the current DB transaction."""
    res = db.execute(
        text("""
            INSERT INTO change_events (kind, case_id, entity_ref, payload)
            VALUES (:kind, :case_id, :entity_ref, :payload)
            RETURNING id
            """),
        {
            "kind": kind,
            "case_id": str(case_id) if case_id else None,
            "entity_ref": entity_ref,
            "payload": json.dumps(payload or {}, default=str),
        },
    )
    row = res.fetchone()
    return int(row[0]) if row else 0


def publish_live(
    event_type: str,
    data: dict[str, Any] | None = None,
    *,
    target_user_id: str | None = None,
    target_role: str | None = None,
    case_id: str | None = None,
) -> None:
    """Publish a live SSE envelope to Redis pub/sub."""
    envelope = {
        "event": event_type,
        "data": data or {},
        "target_user_id": target_user_id,
        "target_role": target_role,
        "case_id": case_id,
    }
    with contextlib.suppress(Exception):
        _get_redis().publish(LIVE_CHANNEL, json.dumps(envelope, default=str))
