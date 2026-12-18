"""Case task assignment endpoints (extension beyond original spec)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, field_validator
from sqlalchemy import func

from app.core.audit import write_audit
from app.core.errors import AppError
from app.core.permissions import (
    CASE_READ,
    TASK_APPROVE,
    TASK_CREATE,
    TASK_STATS_VIEW,
    TASK_UPDATE,
    has_permission,
)
from app.core.scoping import can_view_case
from app.db.models.alerts import Notification
from app.db.models.cases import Case, CaseTask
from app.db.models.user import User
from app.deps import CurrentUser, DbDep, _load_granted_keys, get_client_ip, require_permission
from app.services.case_service import resolve_case_or_404

router = APIRouter(tags=["tasks"])

TASK_STATUSES = ("To Do", "In Progress", "Testing", "Completed")
TASK_PRIORITIES = ("low", "medium", "high", "urgent")
_ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "To Do": {"In Progress"},
    "In Progress": {"Testing", "To Do"},
    "Testing": {"Completed", "In Progress"},
    "Completed": set(),
}

CaseReadDep = require_permission(CASE_READ)
TaskCreateDep = require_permission(TASK_CREATE)
TaskUpdateDep = require_permission(TASK_UPDATE)
TaskStatsDep = require_permission(TASK_STATS_VIEW)


class CreateTaskIn(BaseModel):
    title: str
    description: str | None = None
    assigned_to: uuid.UUID
    priority: str = "medium"
    due_date: date | None = None
    model_config = {"extra": "forbid"}

    @field_validator("title")
    @classmethod
    def _clean_title(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("Task title is required.")
        return s[:200]

    @field_validator("priority")
    @classmethod
    def _valid_priority(cls, v: str) -> str:
        if v not in TASK_PRIORITIES:
            raise ValueError(f"Priority must be one of {TASK_PRIORITIES}.")
        return v


class UpdateTaskIn(BaseModel):
    status: str | None = None
    assigned_to: uuid.UUID | None = None
    priority: str | None = None
    due_date: date | None = None
    model_config = {"extra": "forbid"}

    @field_validator("status")
    @classmethod
    def _valid_status(cls, v: str | None) -> str | None:
        if v is not None and v not in TASK_STATUSES:
            raise ValueError(f"Status must be one of {TASK_STATUSES}.")
        return v

    @field_validator("priority")
    @classmethod
    def _valid_priority(cls, v: str | None) -> str | None:
        if v is not None and v not in TASK_PRIORITIES:
            raise ValueError(f"Priority must be one of {TASK_PRIORITIES}.")
        return v


def _serialize_task(
    t: CaseTask,
    users_by_id: dict[uuid.UUID, User],
    case_obj: Case | None = None,
) -> dict[str, Any]:
    today = datetime.now(tz=UTC).date()
    assignee = users_by_id.get(t.assigned_to)
    creator = users_by_id.get(t.created_by)
    approver = users_by_id.get(t.approved_by) if t.approved_by else None
    is_overdue = bool(t.due_date and t.due_date < today and t.status != "Completed")
    out: dict[str, Any] = {
        "id": str(t.id),
        "case_id": str(t.case_id),
        "title": t.title,
        "description": t.description,
        "assigned_to": str(t.assigned_to),
        "assigned_to_name": assignee.full_name if assignee else None,
        "assigned_to_officer_id": assignee.officer_id if assignee else None,
        "created_by": str(t.created_by),
        "created_by_name": creator.full_name if creator else None,
        "priority": t.priority,
        "status": t.status,
        "due_date": t.due_date.isoformat() if t.due_date else None,
        "is_overdue": is_overdue,
        "approved_by": str(t.approved_by) if t.approved_by else None,
        "approved_by_name": approver.full_name if approver else None,
        "completed_at": t.completed_at.isoformat() if t.completed_at else None,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
    }
    if case_obj is not None:
        out["case_code"] = case_obj.case_code
        out["case_title"] = case_obj.title
    return out


@router.get("/cases/{case_ref}/tasks")
def list_case_tasks(
    case_ref: str,
    current_user: CurrentUser,
    _: Annotated[object, CaseReadDep],
    db: DbDep,
) -> dict[str, Any]:
    case = resolve_case_or_404(db, case_ref, current_user)

    tasks = (
        db.query(CaseTask)
        .filter(CaseTask.case_id == case.id)
        .order_by(CaseTask.created_at.desc())
        .all()
    )

    active_users = db.query(User).filter(User.is_active.is_(True)).order_by(User.full_name).all()
    users_by_id = {u.id: u for u in active_users}
    assignable: list[dict[str, Any]] = []
    for u in active_users:
        u_perms = _load_granted_keys(u.role, db)
        if not has_permission(u.role, TASK_UPDATE, u_perms):
            continue
        assignable.append(
            {
                "id": str(u.id),
                "officer_id": u.officer_id,
                "full_name": u.full_name,
                "role": u.role,
                "has_case_access": can_view_case(db, u, case),
            }
        )

    return {
        "items": [_serialize_task(t, users_by_id, case) for t in tasks],
        "assignable_users": assignable,
    }


@router.post("/cases/{case_ref}/tasks", status_code=201)
def create_case_task(
    case_ref: str,
    body: CreateTaskIn,
    request: Request,
    current_user: CurrentUser,
    _: Annotated[object, TaskCreateDep],
    db: DbDep,
) -> dict[str, Any]:
    case = resolve_case_or_404(db, case_ref, current_user)

    assignee = db.get(User, body.assigned_to)
    if assignee is None or not assignee.is_active:
        raise AppError(404, "NOT_FOUND", "Assignee user not found or inactive.")

    # Never silently grant extra access: assignee must already have case access (or an active grant).
    if not can_view_case(db, assignee, case):
        raise AppError(
            403,
            "FORBIDDEN",
            "Assignee does not have access to this case. Approve a time-limited access request first.",
        )

    assignee_perms = _load_granted_keys(assignee.role, db)
    if not has_permission(assignee.role, TASK_UPDATE, assignee_perms):
        raise AppError(
            403,
            "FORBIDDEN",
            "Assignee role does not hold 'task.update' permission.",
        )

    task = CaseTask(
        case_id=case.id,
        title=body.title,
        description=body.description.strip() if body.description else None,
        assigned_to=assignee.id,
        created_by=current_user.id,
        priority=body.priority,
        status="To Do",
        due_date=body.due_date,
    )
    db.add(task)
    db.flush()

    db.add(
        Notification(
            user_id=assignee.id,
            kind="task_assigned",
            title=f"Task assigned: {task.title}",
            body=f"Case {case.case_code} — Priority: {task.priority}",
            link=f"/cases/{case.case_code}?tab=tasks",
        )
    )

    ip = get_client_ip(request)
    write_audit(
        db,
        action="task.create",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        role=current_user.role,
        object_type="case_task",
        object_id=str(task.id),
        details={
            "case_id": str(case.id),
            "case_code": case.case_code,
            "title": task.title,
            "priority": task.priority,
            "due_date": task.due_date.isoformat() if task.due_date else None,
        },
        ip=ip,
    )
    write_audit(
        db,
        action="task.assign",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        role=current_user.role,
        object_type="case_task",
        object_id=str(task.id),
        details={
            "case_id": str(case.id),
            "case_code": case.case_code,
            "assigned_to": str(assignee.id),
            "assigned_to_officer_id": assignee.officer_id,
        },
        ip=ip,
    )
    db.commit()
    db.refresh(task)

    users_by_id = {current_user.id: current_user, assignee.id: assignee}
    return _serialize_task(task, users_by_id, case)


@router.patch("/cases/{case_ref}/tasks/{task_id}")
def update_case_task(
    case_ref: str,
    task_id: uuid.UUID,
    body: UpdateTaskIn,
    request: Request,
    current_user: CurrentUser,
    _: Annotated[object, CaseReadDep],
    db: DbDep,
) -> dict[str, Any]:
    case = resolve_case_or_404(db, case_ref, current_user)

    task = db.get(CaseTask, task_id)
    if task is None or task.case_id != case.id:
        raise AppError(404, "NOT_FOUND", "Task not found.")

    granted = _load_granted_keys(current_user.role, db)
    ip = get_client_ip(request)

    # Reassignment
    if body.assigned_to is not None and body.assigned_to != task.assigned_to:
        if not has_permission(current_user.role, TASK_CREATE, granted):
            raise AppError(403, "FORBIDDEN", "Permission 'task.create' required to reassign tasks.")
        new_assignee = db.get(User, body.assigned_to)
        if new_assignee is None or not new_assignee.is_active:
            raise AppError(404, "NOT_FOUND", "Assignee user not found or inactive.")
        if not can_view_case(db, new_assignee, case):
            raise AppError(
                403,
                "FORBIDDEN",
                "Assignee does not have access to this case. Approve a time-limited access request first.",
            )
        old_assignee_id = str(task.assigned_to)
        task.assigned_to = new_assignee.id
        db.add(
            Notification(
                user_id=new_assignee.id,
                kind="task_assigned",
                title=f"Task assigned: {task.title}",
                body=f"Case {case.case_code} — Priority: {task.priority}",
                link=f"/cases/{case.case_code}?tab=tasks",
            )
        )
        write_audit(
            db,
            action="task.assign",
            user_id=current_user.id,
            officer_id=current_user.officer_id,
            role=current_user.role,
            object_type="case_task",
            object_id=str(task.id),
            details={
                "case_id": str(case.id),
                "case_code": case.case_code,
                "from_user": old_assignee_id,
                "assigned_to": str(new_assignee.id),
                "assigned_to_officer_id": new_assignee.officer_id,
            },
            ip=ip,
        )

    # Priority / due_date updates
    if body.priority is not None:
        if not has_permission(current_user.role, TASK_CREATE, granted):
            raise AppError(403, "FORBIDDEN", "Permission 'task.create' required.")
        task.priority = body.priority
    if body.due_date is not None:
        if not has_permission(current_user.role, TASK_CREATE, granted):
            raise AppError(403, "FORBIDDEN", "Permission 'task.create' required.")
        task.due_date = body.due_date

    # Status transition
    if body.status is not None and body.status != task.status:
        old_status = task.status
        new_status = body.status
        if new_status not in _ALLOWED_TRANSITIONS.get(old_status, set()):
            raise AppError(
                400,
                "INVALID_TRANSITION",
                f"Cannot transition task from '{old_status}' to '{new_status}'.",
            )
        if new_status == "Completed":
            if not has_permission(current_user.role, TASK_APPROVE, granted):
                raise AppError(
                    403,
                    "FORBIDDEN",
                    "Permission 'task.approve' required to approve completion.",
                )
            task.approved_by = current_user.id
            task.completed_at = datetime.now(tz=UTC)
        else:
            can_update_own = task.assigned_to == current_user.id and has_permission(
                current_user.role, TASK_UPDATE, granted
            )
            can_manage = has_permission(current_user.role, TASK_CREATE, granted)
            if not (can_update_own or can_manage):
                raise AppError(
                    403,
                    "FORBIDDEN",
                    "Only the assigned user (with 'task.update') or task creator may update this task.",
                )
            if new_status == "Testing" and task.created_by != current_user.id:
                db.add(
                    Notification(
                        user_id=task.created_by,
                        kind="task_testing",
                        title=f"Task ready for approval: {task.title}",
                        body=f"Case {case.case_code} — marked Testing by {current_user.full_name}",
                        link=f"/cases/{case.case_code}?tab=tasks",
                    )
                )

        task.status = new_status
        write_audit(
            db,
            action="task.status_change",
            user_id=current_user.id,
            officer_id=current_user.officer_id,
            role=current_user.role,
            object_type="case_task",
            object_id=str(task.id),
            details={
                "case_id": str(case.id),
                "case_code": case.case_code,
                "from_status": old_status,
                "to_status": new_status,
            },
            ip=ip,
        )

    task.updated_at = datetime.now(tz=UTC)
    db.commit()
    db.refresh(task)

    user_ids = {task.assigned_to, task.created_by}
    if task.approved_by:
        user_ids.add(task.approved_by)
    users_by_id = {u.id: u for u in db.query(User).filter(User.id.in_(list(user_ids))).all()}
    return _serialize_task(task, users_by_id, case)


@router.get("/tasks/my")
def my_tasks(
    current_user: CurrentUser,
    _: Annotated[object, TaskUpdateDep],
    db: DbDep,
) -> dict[str, Any]:
    rows = (
        db.query(CaseTask, Case)
        .join(Case, Case.id == CaseTask.case_id)
        .filter(CaseTask.assigned_to == current_user.id, Case.is_deleted.is_(False))
        .order_by(CaseTask.due_date.asc().nullslast(), CaseTask.created_at.desc())
        .all()
    )
    user_ids = {current_user.id} | {t.created_by for t, _ in rows}
    users_by_id = {u.id: u for u in db.query(User).filter(User.id.in_(list(user_ids))).all()}
    items = [_serialize_task(t, users_by_id, c) for t, c in rows]
    overdue_count = sum(1 for item in items if item["is_overdue"])
    return {"items": items, "overdue_count": overdue_count}


@router.get("/tasks/stats")
def task_stats(
    _: Annotated[object, TaskStatsDep],
    db: DbDep,
) -> dict[str, Any]:
    """Return aggregate task counts by status only (no case titles or details)."""
    counts = {s: 0 for s in TASK_STATUSES}
    rows = (
        db.query(CaseTask.status, func.count(CaseTask.id))
        .join(Case, Case.id == CaseTask.case_id)
        .filter(Case.is_deleted.is_(False))
        .group_by(CaseTask.status)
        .all()
    )
    for status_val, cnt in rows:
        if status_val in counts:
            counts[status_val] = int(cnt)
    today = datetime.now(tz=UTC).date()
    overdue = (
        db.query(func.count(CaseTask.id))
        .join(Case, Case.id == CaseTask.case_id)
        .filter(
            Case.is_deleted.is_(False),
            CaseTask.due_date.isnot(None),
            CaseTask.due_date < today,
            CaseTask.status != "Completed",
        )
        .scalar()
        or 0
    )
    return {
        "counts": counts,
        "total": sum(counts.values()),
        "overdue": int(overdue),
    }
