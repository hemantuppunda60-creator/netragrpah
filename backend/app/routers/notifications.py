"""User notifications API (spec §9.9)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Query, Response

from app.core.errors import AppError
from app.db.models.alerts import Notification
from app.deps import CurrentUser, DbDep

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _serialize_notif(n: Notification) -> dict[str, Any]:
    return {
        "id": str(n.id),
        "kind": n.kind,
        "title": n.title,
        "body": n.body,
        "link": n.link,
        "data": n.data,
        "read_at": n.read_at.isoformat() if n.read_at else None,
        "created_at": n.created_at.isoformat(),
    }


@router.get("")
def list_notifications(
    current_user: CurrentUser,
    db: DbDep,
    unread: bool | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> dict[str, Any]:
    base = db.query(Notification).filter(Notification.user_id == current_user.id)
    unread_count = base.filter(Notification.read_at.is_(None)).count()
    q = base
    if unread is True:
        q = q.filter(Notification.read_at.is_(None))
    elif unread is False:
        q = q.filter(Notification.read_at.isnot(None))
    total = q.count()
    rows = (
        q.order_by(Notification.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "items": [_serialize_notif(n) for n in rows],
        "unread_count": unread_count,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("/{notif_id}/read", status_code=204)
def mark_notification_read(notif_id: str, current_user: CurrentUser, db: DbDep) -> Response:
    try:
        nid = uuid.UUID(notif_id)
    except ValueError as exc:
        raise AppError(404, "NOT_FOUND", "Notification not found.") from exc
    n = db.get(Notification, nid)
    if n is None or n.user_id != current_user.id:
        raise AppError(404, "NOT_FOUND", "Notification not found.")
    if n.read_at is None:
        n.read_at = datetime.now(UTC)
        db.commit()
    return Response(status_code=204)


@router.post("/read-all", status_code=204)
def mark_all_notifications_read(current_user: CurrentUser, db: DbDep) -> Response:
    now = datetime.now(UTC)
    (
        db.query(Notification)
        .filter(Notification.user_id == current_user.id, Notification.read_at.is_(None))
        .update({"read_at": now}, synchronize_session=False)
    )
    db.commit()
    return Response(status_code=204)
