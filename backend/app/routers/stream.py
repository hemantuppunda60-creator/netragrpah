"""Live Server-Sent Events (SSE) stream and ticket endpoints (spec §9.2 & §9.12)."""

from __future__ import annotations

import asyncio
import json
import secrets
from typing import Any

from fastapi import APIRouter, Query, Request
from sse_starlette.sse import EventSourceResponse

from app.config import get_settings
from app.core.errors import AppError
from app.core.events import LIVE_CHANNEL
from app.deps import CurrentUser

router = APIRouter(prefix="/stream", tags=["stream"])


def _get_redis():
    import redis as _redis

    return _redis.from_url(get_settings().REDIS_URL, decode_responses=True)


def can_receive_event(
    envelope: dict[str, Any],
    *,
    user_id: str,
    role: str,
) -> bool:
    """Filter live SSE events for the connected user (spec §9.12)."""
    target_user = envelope.get("target_user_id")
    if target_user and str(target_user) != user_id:
        return False

    target_role = envelope.get("target_role")
    return not (target_role and target_role != role)


@router.post("/ticket")
def create_stream_ticket(current_user: CurrentUser) -> dict[str, Any]:
    """Issue a single-use 30-second SSE ticket."""
    ticket = secrets.token_urlsafe(24)
    payload = {
        "user_id": str(current_user.id),
        "role": current_user.role,
        "branch_id": str(current_user.branch_id) if current_user.branch_id else None,
    }
    try:
        _get_redis().set(f"stream_ticket:{ticket}", json.dumps(payload), ex=30)
    except Exception:
        raise AppError(503, "SERVER_ERROR", "Live stream unavailable.") from None
    return {"ticket": ticket, "expires_in": 30}


@router.get("")
async def stream_events(
    request: Request,
    ticket: str = Query(..., min_length=8),
) -> EventSourceResponse:
    """Subscribe to Server-Sent Events using a single-use ticket."""
    r = _get_redis()
    key = f"stream_ticket:{ticket}"
    raw = r.get(key)
    if not raw:
        raise AppError(401, "AUTH_TOKEN_INVALID", "Invalid or expired stream ticket.")
    r.delete(key)

    session_info = json.loads(raw)
    user_id = str(session_info["user_id"])
    role = str(session_info["role"])

    async def event_generator():
        import redis.asyncio as aioredis

        settings = get_settings()
        client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
        pubsub = client.pubsub()
        await pubsub.subscribe(LIVE_CHANNEL)
        try:
            # Initial connected comment/event
            yield {"event": "connected", "data": json.dumps({"ok": True})}
            while True:
                if await request.is_disconnected():
                    break
                msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if msg and msg.get("data"):
                    try:
                        envelope = json.loads(msg["data"])
                    except Exception:
                        continue
                    if can_receive_event(envelope, user_id=user_id, role=role):
                        yield {
                            "event": envelope.get("event", "message"),
                            "data": json.dumps(envelope.get("data", {})),
                        }
                else:
                    await asyncio.sleep(0.1)
        finally:
            await pubsub.unsubscribe(LIVE_CHANNEL)
            await pubsub.close()
            await client.aclose()

    return EventSourceResponse(event_generator(), ping=20)
