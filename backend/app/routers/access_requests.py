"""Access requests and time-limited cross-branch grants API (spec §8.5 & §9.9)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.core.audit import write_audit
from app.core.errors import AppError
from app.core.events import write_change_event
from app.core.permissions import ACCESS_APPROVE, ACCESS_REQUEST, get_default_permissions
from app.core.scoping import can_view_case, get_scope_unit_ids
from app.core.settings_store import get_setting
from app.db.models.alerts import AccessRequest, CrossAlert, Notification
from app.db.models.cases import Case
from app.db.models.config import RolePermission
from app.db.models.org import OrgUnit
from app.db.models.user import User
from app.deps import CurrentUser, DbDep, require_permission

router = APIRouter(prefix="/access-requests", tags=["access-requests"])


def _has_perm(db: DbDep, user: User, perm: str) -> bool:
    rows = db.query(RolePermission).filter(RolePermission.role == user.role).all()
    if rows:
        return any(r.permission_key == perm for r in rows)
    return perm in get_default_permissions(user.role)


def _in_scope(db: DbDep, actor_branch_id: uuid.UUID | None, target_branch_id: uuid.UUID) -> bool:
    if actor_branch_id is None:
        return True
    ids = get_scope_unit_ids(db, actor_branch_id)
    return ids is None or target_branch_id in ids


def _find_approvers(db: DbDep, branch_id: uuid.UUID) -> list[User]:
    """Return active users with access.approve whose scope contains branch_id, plus administrators."""
    users = db.query(User).filter(User.is_active.is_(True)).all()
    approvers: list[User] = []
    for u in users:
        if u.role == "administrator" or (
            _has_perm(db, u, ACCESS_APPROVE) and _in_scope(db, u.branch_id, branch_id)
        ):
            approvers.append(u)
    return approvers


def _serialize_request(db: DbDep, req: AccessRequest, viewer: CurrentUser) -> dict[str, Any]:
    requester = db.get(User, req.requester_id)
    case = db.get(Case, req.case_id)
    branch = db.get(OrgUnit, case.branch_id) if case else None
    decider = db.get(User, req.decided_by) if req.decided_by else None
    can_open = case is not None and not case.is_deleted and can_view_case(db, viewer, case)

    # §9.9: approvers see restricted case's branch, requester's reason, and case_code only (not title/contents)
    return {
        "id": str(req.id),
        "requester": {
            "id": str(req.requester_id),
            "full_name": requester.full_name if requester else "",
            "officer_id": requester.officer_id if requester else "",
        },
        "case": {
            "id": str(req.case_id),
            "case_code": case.case_code if case else "",
            "branch_name": branch.name if branch else "",
            **({"title": case.title} if can_open and case else {}),
        },
        "from_alert_id": str(req.from_alert_id) if req.from_alert_id else None,
        "reason": req.reason,
        "state": req.state,
        "decided_by": decider.full_name if decider else None,
        "decided_at": req.decided_at.isoformat() if req.decided_at else None,
        "decision_note": req.decision_note,
        "expires_at": req.expires_at.isoformat() if req.expires_at else None,
        "created_at": req.created_at.isoformat(),
    }


class CreateAccessRequestIn(BaseModel):
    alert_id: str
    reason: str = Field(..., min_length=10, max_length=1000)


@router.post("", status_code=201, dependencies=[require_permission(ACCESS_REQUEST)])
def create_access_request(
    body: CreateAccessRequestIn,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    try:
        aid = uuid.UUID(body.alert_id)
    except ValueError as exc:
        raise AppError(400, "BAD_REQUEST", "Invalid alert_id.") from exc

    alert = db.get(CrossAlert, aid)
    if alert is None:
        raise AppError(404, "NOT_FOUND", "Alert not found.")
    src_case = db.get(Case, alert.case_id)
    if src_case is None or not can_view_case(db, current_user, src_case):
        raise AppError(404, "NOT_FOUND", "Alert not found.")

    target_case = db.get(Case, alert.matched_case_id)
    if target_case is None or target_case.is_deleted:
        raise AppError(404, "NOT_FOUND", "Target case not found.")

    existing = (
        db.query(AccessRequest)
        .filter(
            AccessRequest.requester_id == current_user.id,
            AccessRequest.case_id == target_case.id,
            AccessRequest.state == "pending",
        )
        .first()
    )
    if existing is not None:
        raise AppError(409, "CONFLICT", "An open access request already exists for this case.")

    req = AccessRequest(
        requester_id=current_user.id,
        case_id=target_case.id,
        from_alert_id=alert.id,
        reason=body.reason.strip(),
        state="pending",
    )
    db.add(req)
    alert.state = "requested"
    db.flush()

    for approver in _find_approvers(db, target_case.branch_id):
        db.add(
            Notification(
                user_id=approver.id,
                kind="access_request",
                title="notifications.access_request.title",
                body="notifications.access_request.body",
                link="/access-requests",
                data={
                    "request_id": str(req.id),
                    "case_code": target_case.case_code,
                    "requester": current_user.full_name,
                },
            )
        )

    write_audit(
        db,
        action="access.request",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="access_request",
        object_id=str(req.id),
        details={"case_id": str(target_case.id), "alert_id": str(alert.id)},
    )
    write_change_event(
        db,
        kind="access.changed",
        case_id=target_case.id,
        entity_ref=str(req.id),
        payload={"request_id": str(req.id), "state": "pending"},
    )
    db.commit()
    return _serialize_request(db, req, current_user)


@router.get("")
def list_access_requests(
    current_user: CurrentUser,
    db: DbDep,
    mine: bool | None = Query(None),
    to_decide: bool | None = Query(None),
    state: str | None = Query(None),
    case_id: str | None = Query(None),
) -> dict[str, Any]:
    can_req = _has_perm(db, current_user, ACCESS_REQUEST)
    can_app = _has_perm(db, current_user, ACCESS_APPROVE)
    if not can_req and not can_app:
        raise AppError(403, "FORBIDDEN", "Access request permission required.")

    q = db.query(AccessRequest)
    if state:
        q = q.filter(AccessRequest.state == state)
    if case_id:
        try:
            q = q.filter(AccessRequest.case_id == uuid.UUID(case_id))
        except ValueError:
            return {"items": []}

    rows = q.order_by(AccessRequest.created_at.desc()).all()
    out: list[dict[str, Any]] = []
    for req in rows:
        case = db.get(Case, req.case_id)
        if case is None:
            continue
        is_mine = req.requester_id == current_user.id
        in_approver_scope = can_app and (
            current_user.role == "administrator"
            or _in_scope(db, current_user.branch_id, case.branch_id)
            or case.created_by == current_user.id
        )
        if mine is True and not is_mine:
            continue
        if to_decide is True and not (in_approver_scope and req.state == "pending"):
            continue
        if not is_mine and not in_approver_scope:
            continue
        out.append(_serialize_request(db, req, current_user))
    return {"items": out}


class ApproveIn(BaseModel):
    days: int = Field(..., ge=1)
    note: str | None = None


class DenyIn(BaseModel):
    note: str = Field(..., min_length=3, max_length=1000)


class RevokeIn(BaseModel):
    note: str | None = None


def _resolve_for_decision(db: DbDep, req_id: str, user: CurrentUser) -> tuple[AccessRequest, Case]:
    try:
        rid = uuid.UUID(req_id)
    except ValueError as exc:
        raise AppError(404, "NOT_FOUND", "Access request not found.") from exc
    req = db.get(AccessRequest, rid)
    if req is None:
        raise AppError(404, "NOT_FOUND", "Access request not found.")
    case = db.get(Case, req.case_id)
    if case is None:
        raise AppError(404, "NOT_FOUND", "Case not found.")
    is_admin = user.role == "administrator"
    if (
        not is_admin
        and not _in_scope(db, user.branch_id, case.branch_id)
        and case.created_by != user.id
    ):
        raise AppError(403, "FORBIDDEN", "Not in scope to decide this access request.")
    return req, case


@router.post("/{req_id}/approve", dependencies=[require_permission(ACCESS_APPROVE)])
def approve_access_request(
    req_id: str,
    body: ApproveIn,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    max_days = int(get_setting("security.access_grant_days", 7, db=db) or 7)
    if body.days > max_days:
        raise AppError(
            400,
            "VALIDATION_ERROR",
            f"Approval duration cannot exceed {max_days} days.",
        )

    req, case = _resolve_for_decision(db, req_id, current_user)
    if req.state != "pending":
        raise AppError(409, "CONFLICT", f"Request is already {req.state}.")

    now = datetime.now(UTC)
    req.state = "approved"
    req.decided_by = current_user.id
    req.decided_at = now
    req.decision_note = body.note
    req.expires_at = now + timedelta(days=body.days)

    db.add(
        Notification(
            user_id=req.requester_id,
            kind="access_decision",
            title="notifications.access_approved.title",
            body="notifications.access_approved.body",
            link=f"/cases/{case.id}",
            data={"request_id": str(req.id), "case_code": case.case_code, "days": body.days},
        )
    )
    write_audit(
        db,
        action="access.approve",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="access_request",
        object_id=str(req.id),
        details={
            "case_id": str(case.id),
            "days": body.days,
            "expires_at": req.expires_at.isoformat(),
        },
    )
    write_change_event(
        db,
        kind="access.changed",
        case_id=case.id,
        entity_ref=str(req.id),
        payload={"request_id": str(req.id), "state": "approved"},
    )
    db.commit()
    return _serialize_request(db, req, current_user)


@router.post("/{req_id}/deny", dependencies=[require_permission(ACCESS_APPROVE)])
def deny_access_request(
    req_id: str,
    body: DenyIn,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    req, case = _resolve_for_decision(db, req_id, current_user)
    if req.state != "pending":
        raise AppError(409, "CONFLICT", f"Request is already {req.state}.")

    req.state = "denied"
    req.decided_by = current_user.id
    req.decided_at = datetime.now(UTC)
    req.decision_note = body.note.strip()

    db.add(
        Notification(
            user_id=req.requester_id,
            kind="access_decision",
            title="notifications.access_denied.title",
            body="notifications.access_denied.body",
            link="/access-requests",
            data={"request_id": str(req.id), "case_code": case.case_code},
        )
    )
    write_audit(
        db,
        action="access.deny",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="access_request",
        object_id=str(req.id),
        details={"case_id": str(case.id), "note": req.decision_note},
    )
    write_change_event(
        db,
        kind="access.changed",
        case_id=case.id,
        entity_ref=str(req.id),
        payload={"request_id": str(req.id), "state": "denied"},
    )
    db.commit()
    return _serialize_request(db, req, current_user)


@router.post("/{req_id}/revoke", dependencies=[require_permission(ACCESS_APPROVE)])
def revoke_access_request(
    req_id: str,
    current_user: CurrentUser,
    db: DbDep,
    body: RevokeIn | None = None,
) -> dict[str, Any]:
    req, case = _resolve_for_decision(db, req_id, current_user)
    if req.state not in ("approved", "pending"):
        raise AppError(409, "CONFLICT", f"Request is already {req.state}.")

    req.state = "revoked"
    req.decided_by = current_user.id
    req.decided_at = datetime.now(UTC)
    if body and body.note:
        req.decision_note = body.note

    write_audit(
        db,
        action="access.revoke",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="access_request",
        object_id=str(req.id),
        details={"case_id": str(case.id)},
    )
    write_change_event(
        db,
        kind="access.changed",
        case_id=case.id,
        entity_ref=str(req.id),
        payload={"request_id": str(req.id), "state": "revoked"},
    )
    db.commit()
    return _serialize_request(db, req, current_user)
