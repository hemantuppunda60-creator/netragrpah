"""Assistant chat sessions, messages, suggestions, and intents API (spec §9.11 & §12.4)."""

from __future__ import annotations

import time
import uuid
from typing import Any

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field

from app.config import get_settings
from app.core.audit import write_audit
from app.core.errors import AppError
from app.core.permissions import CHAT_USE
from app.core.scoping import can_view_case
from app.db.models.cases import Case
from app.db.models.chat_reports import ChatMessage, ChatSession
from app.deps import CurrentUser, DbDep, require_permission
from app.pipeline.assistant import INTENT_CATALOGUE, answer_question, get_suggestions

router = APIRouter(prefix="/chat", tags=["chat"])


def _enforce_chat_rate_limit(user_id: uuid.UUID) -> None:
    """Limit to 20 messages per minute per user (§12.4)."""
    try:
        import redis

        r = redis.from_url(get_settings().REDIS_URL)
        bucket = int(time.time() // 60)
        key = f"rl:chat:{user_id}:{bucket}"
        cnt = r.incr(key)
        if cnt == 1:
            r.expire(key, 65)
        if cnt > 20:
            raise AppError(429, "RATE_LIMITED", "Too many chat messages. Please wait a minute.")
    except AppError:
        raise
    except Exception:
        pass


class CreateSessionIn(BaseModel):
    case_id: str | None = None
    title: str | None = None


@router.post("/sessions", status_code=201, dependencies=[require_permission(CHAT_USE)])
def create_session(
    body: CreateSessionIn,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    cid: uuid.UUID | None = None
    if body.case_id:
        try:
            cid = uuid.UUID(body.case_id)
        except ValueError as exc:
            raise AppError(400, "BAD_REQUEST", "Invalid case_id.") from exc
        case = db.get(Case, cid)
        if case is None or case.is_deleted or not can_view_case(db, current_user, case):
            raise AppError(404, "NOT_FOUND", "Case not found.")

    sess = ChatSession(
        user_id=current_user.id,
        case_id=cid,
        title=body.title,
    )
    db.add(sess)
    db.commit()
    db.refresh(sess)
    return {
        "id": str(sess.id),
        "title": sess.title,
        "case_id": str(sess.case_id) if sess.case_id else None,
        "created_at": sess.created_at.isoformat(),
    }


@router.get("/sessions", dependencies=[require_permission(CHAT_USE)])
def list_sessions(
    current_user: CurrentUser,
    db: DbDep,
    page: int = Query(1, ge=1),
    page_size: int = Query(30, ge=1, le=100),
) -> dict[str, Any]:
    q = db.query(ChatSession).filter(ChatSession.user_id == current_user.id)
    total = q.count()
    rows = (
        q.order_by(ChatSession.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "items": [
            {
                "id": str(s.id),
                "title": s.title or "New conversation",
                "case_id": str(s.case_id) if s.case_id else None,
                "created_at": s.created_at.isoformat(),
            }
            for s in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.delete(
    "/sessions/{session_id}", status_code=204, dependencies=[require_permission(CHAT_USE)]
)
def delete_session(session_id: str, current_user: CurrentUser, db: DbDep) -> Response:
    try:
        sid = uuid.UUID(session_id)
    except ValueError as exc:
        raise AppError(404, "NOT_FOUND", "Session not found.") from exc
    sess = db.get(ChatSession, sid)
    if sess is None or sess.user_id != current_user.id:
        raise AppError(404, "NOT_FOUND", "Session not found.")
    db.delete(sess)
    db.commit()
    return Response(status_code=204)


def _resolve_session(db: DbDep, session_id: str, user: CurrentUser) -> ChatSession:
    try:
        sid = uuid.UUID(session_id)
    except ValueError as exc:
        raise AppError(404, "NOT_FOUND", "Session not found.") from exc
    sess = db.get(ChatSession, sid)
    if sess is None or sess.user_id != user.id:
        raise AppError(404, "NOT_FOUND", "Session not found.")
    return sess


@router.get("/sessions/{session_id}/messages", dependencies=[require_permission(CHAT_USE)])
def list_messages(session_id: str, current_user: CurrentUser, db: DbDep) -> dict[str, Any]:
    sess = _resolve_session(db, session_id, current_user)
    rows = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == sess.id)
        .order_by(ChatMessage.created_at.asc())
        .all()
    )
    return {
        "items": [
            {
                "id": str(m.id),
                "role": m.role,
                "content": m.content,
                "citations": m.citations,
                "meta": m.meta,
                "created_at": m.created_at.isoformat(),
            }
            for m in rows
        ]
    }


class SendMessageIn(BaseModel):
    content: str = Field(..., min_length=1, max_length=1000)


@router.post("/sessions/{session_id}/messages", dependencies=[require_permission(CHAT_USE)])
def send_message(
    session_id: str,
    body: SendMessageIn,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    _enforce_chat_rate_limit(current_user.id)
    sess = _resolve_session(db, session_id, current_user)

    user_msg = ChatMessage(
        session_id=sess.id,
        role="user",
        content=body.content.strip(),
    )
    db.add(user_msg)
    if not sess.title:
        sess.title = body.content.strip()[:80]

    result = answer_question(db, current_user, body.content.strip(), session_case_id=sess.case_id)
    asst_msg = ChatMessage(
        session_id=sess.id,
        role="assistant",
        content=result["content"],
        citations=result["citations"],
        meta={
            "intent": result["intent"],
            "rows": result["rows"],
            "follow_ups": result["follow_ups"],
            "generated_with": result["generated_with"],
        },
    )
    db.add(asst_msg)

    write_audit(
        db,
        action="chat.query",
        outcome="denied" if result["denied"] else "allowed",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="chat_session",
        object_id=str(sess.id),
        details={"intent": result["intent"], "case_ids": result["case_ids"]},
    )
    db.commit()
    return {
        "id": str(asst_msg.id),
        "content": result["content"],
        "citations": result["citations"],
        "intent": result["intent"],
        "rows": result["rows"],
        "follow_ups": result["follow_ups"],
        "generated_with": result["generated_with"],
    }


@router.get("/suggestions", dependencies=[require_permission(CHAT_USE)])
def chat_suggestions(
    current_user: CurrentUser,
    db: DbDep,
    case_id: str | None = Query(None),
) -> dict[str, Any]:
    cid: uuid.UUID | None = None
    if case_id:
        try:
            cid = uuid.UUID(case_id)
        except ValueError:
            cid = None
    return {"items": get_suggestions(db, current_user, case_id=cid)}


@router.get("/intents", dependencies=[require_permission(CHAT_USE)])
def chat_intents() -> dict[str, Any]:
    return {"items": INTENT_CATALOGUE}
