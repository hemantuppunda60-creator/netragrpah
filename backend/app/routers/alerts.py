"""Cross-branch limited alerts API (spec §8.5 & §9.9)."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Query

from app.core.errors import AppError
from app.core.events import write_change_event
from app.core.permissions import ALERTS_VIEW
from app.core.scoping import can_view_case
from app.db.models.alerts import CrossAlert
from app.db.models.cases import Case
from app.db.models.org import OrgUnit
from app.deps import CurrentUser, DbDep, require_permission

router = APIRouter(prefix="/alerts", tags=["alerts"])


def _serialize_alert(db: DbDep, alert: CrossAlert, viewer: CurrentUser) -> dict[str, Any]:
    src_case = db.get(Case, alert.case_id)
    matched_case = db.get(Case, alert.matched_case_id)
    matched_branch = db.get(OrgUnit, alert.matched_branch_id)
    can_open = (
        matched_case is not None
        and not matched_case.is_deleted
        and can_view_case(db, viewer, matched_case)
    )

    out: dict[str, Any] = {
        "id": str(alert.id),
        "case": {
            "id": str(src_case.id) if src_case else str(alert.case_id),
            "case_code": src_case.case_code if src_case else "",
            "title": src_case.title if src_case else "",
        },
        "entity_type": alert.entity_type,
        "masked_value": alert.masked_value,
        "matched_branch": {
            "id": str(matched_branch.id) if matched_branch else str(alert.matched_branch_id),
            "name": matched_branch.name if matched_branch else "Other branch",
        },
        "matched_sharing_level": matched_case.sharing_level if matched_case else "branch",
        "can_open": can_open,
        "state": alert.state,
        "created_at": alert.created_at.isoformat(),
    }
    # §8.5 rule 3: never include matched_case_id or matched_case unless viewer can open it
    if can_open and matched_case is not None:
        out["matched_case"] = {
            "id": str(matched_case.id),
            "case_code": matched_case.case_code,
            "title": matched_case.title,
        }
    return out


@router.get("", dependencies=[require_permission(ALERTS_VIEW)])
def list_alerts(
    current_user: CurrentUser,
    db: DbDep,
    state: str | None = Query(None),
    case_id: str | None = Query(None),
    branch_id: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
) -> dict[str, Any]:
    q = db.query(CrossAlert)
    if state:
        q = q.filter(CrossAlert.state == state)
    if case_id:
        try:
            q = q.filter(CrossAlert.case_id == uuid.UUID(case_id))
        except ValueError:
            return {"items": [], "total": 0, "page": page, "page_size": page_size}
    if branch_id:
        try:
            q = q.filter(CrossAlert.matched_branch_id == uuid.UUID(branch_id))
        except ValueError:
            return {"items": [], "total": 0, "page": page, "page_size": page_size}

    rows = q.order_by(CrossAlert.created_at.desc()).all()
    visible: list[CrossAlert] = []
    for alert in rows:
        src_case = db.get(Case, alert.case_id)
        if (
            src_case is not None
            and not src_case.is_deleted
            and can_view_case(db, current_user, src_case)
        ):
            visible.append(alert)

    total = len(visible)
    start = (page - 1) * page_size
    page_rows = visible[start : start + page_size]
    return {
        "items": [_serialize_alert(db, a, current_user) for a in page_rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def _resolve_alert(db: DbDep, alert_id: str, user: CurrentUser) -> CrossAlert:
    try:
        aid = uuid.UUID(alert_id)
    except ValueError as exc:
        raise AppError(404, "NOT_FOUND", "Alert not found.") from exc
    alert = db.get(CrossAlert, aid)
    if alert is None:
        raise AppError(404, "NOT_FOUND", "Alert not found.")
    src_case = db.get(Case, alert.case_id)
    if src_case is None or src_case.is_deleted or not can_view_case(db, user, src_case):
        raise AppError(404, "NOT_FOUND", "Alert not found.")
    return alert


@router.post("/{alert_id}/seen", dependencies=[require_permission(ALERTS_VIEW)])
def mark_alert_seen(alert_id: str, current_user: CurrentUser, db: DbDep) -> dict[str, Any]:
    alert = _resolve_alert(db, alert_id, current_user)
    if alert.state == "open":
        alert.state = "seen"
        db.commit()
    return _serialize_alert(db, alert, current_user)


@router.post("/{alert_id}/dismiss", dependencies=[require_permission(ALERTS_VIEW)])
def dismiss_alert(alert_id: str, current_user: CurrentUser, db: DbDep) -> dict[str, Any]:
    alert = _resolve_alert(db, alert_id, current_user)
    alert.state = "dismissed"
    write_change_event(
        db,
        kind="alert.changed",
        case_id=alert.case_id,
        entity_ref=str(alert.id),
        payload={"alert_id": str(alert.id), "state": "dismissed"},
    )
    db.commit()
    return _serialize_alert(db, alert, current_user)
