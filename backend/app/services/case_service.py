"""Case management service (spec §6.7, §8.4, §9.7)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.errors import AppError
from app.core.events import write_change_event
from app.core.option_store import get_options
from app.core.permissions import CASE_CLOSE
from app.core.scoping import can_edit_case, can_view_case, get_scope_unit_ids
from app.core.settings_store import get_setting
from app.db.models.cases import Case, CaseMember, CaseNote, CasePerson, Evidence
from app.db.models.org import OrgUnit
from app.db.models.registry import Person
from app.db.models.user import User
from app.deps import _load_granted_keys

_GRAPH_RELEVANT_FIELDS = {
    "title",
    "category",
    "mo_tags",
    "sharing_level",
    "occurred_at",
    "location_text",
}

_CLOSED_STATUSES = {"closed", "charge_sheeted", "convicted", "acquitted", "archived"}


def next_case_code(db: Session) -> str:
    """Atomically increment the 'case' counter and return NGPS/<year>/<seq>."""
    year = datetime.now(UTC).year
    key = f"case_{year}"
    val = db.execute(
        text("""
            INSERT INTO counters (key, value) VALUES (:k, 1)
            ON CONFLICT (key) DO UPDATE SET value = counters.value + 1
            RETURNING value
            """),
        {"k": key},
    ).scalar_one()
    return f"NGPS/{year}/{int(val):04d}"


def next_fir_number(db: Session, branch_code: str) -> str:
    """Atomically increment per-branch FIR/reference counter."""
    year = datetime.now(UTC).year
    clean_code = (branch_code or "HQ").strip().upper()
    key = f"fir_{clean_code}_{year}"
    val = db.execute(
        text("""
            INSERT INTO counters (key, value) VALUES (:k, 1)
            ON CONFLICT (key) DO UPDATE SET value = counters.value + 1
            RETURNING value
            """),
        {"k": key},
    ).scalar_one()
    return f"{clean_code}/{year}/FIR-{int(val):04d}"


def resolve_case_or_404(db: Session, case_ref: str, user: User) -> Case:
    """Resolve a case by UUID or case_code and enforce can_view_case."""
    case: Case | None = None
    try:
        uid = uuid.UUID(case_ref)
        case = db.get(Case, uid)
    except ValueError:
        case = db.query(Case).filter(Case.case_code == case_ref).first()

    if case is None or case.is_deleted:
        raise AppError(404, "NOT_FOUND", "Case not found.")
    if not can_view_case(db, user, case):
        raise AppError(403, "FORBIDDEN", "You do not have access to this case.")
    return case


def require_case_edit(db: Session, case_ref: str, user: User) -> Case:
    case = resolve_case_or_404(db, case_ref, user)
    if not can_edit_case(db, user, case):
        raise AppError(403, "FORBIDDEN", "You do not have write access to this case.")
    return case


def create_case(db: Session, user: User, payload: dict[str, Any]) -> Case:
    title = (payload.get("title") or "").strip()
    if not title:
        raise AppError(422, "VALIDATION_ERROR", "Case title is required.")

    # Determine branch_id: branch-level users are pinned to their branch;
    # district/state/HQ users may pass branch_id within their scope.
    requested_branch = payload.get("branch_id")
    if requested_branch:
        req_bid = uuid.UUID(str(requested_branch))
        scope_ids = get_scope_unit_ids(db, user.branch_id)
        if scope_ids is not None and req_bid not in scope_ids:
            raise AppError(403, "FORBIDDEN", "Branch is outside your organisation scope.")
        branch_id = req_bid
    elif user.branch_id is not None:
        branch_id = user.branch_id
    else:
        first_branch = db.query(OrgUnit).order_by(OrgUnit.created_at.asc()).first()
        if first_branch is None:
            raise AppError(422, "VALIDATION_ERROR", "No organisation unit exists for this case.")
        branch_id = first_branch.id

    default_status = str(get_setting("case.default_status", default="open", db=db))
    default_sharing = str(get_setting("case.default_sharing_level", default="branch", db=db))
    status_val = str(payload.get("status") or default_status)
    sharing_val = str(payload.get("sharing_level") or default_sharing)
    if sharing_val not in ("private", "branch", "district", "state"):
        raise AppError(422, "VALIDATION_ERROR", "Invalid sharing_level.")

    branch_obj = db.get(OrgUnit, branch_id)
    branch_code = branch_obj.code if branch_obj else "HQ"
    fir_val = (payload.get("fir_number") or "").strip() or next_fir_number(db, branch_code)

    case = Case(
        case_code=next_case_code(db),
        branch_id=branch_id,
        title=title,
        description=payload.get("description"),
        category=payload.get("category"),
        status=status_val,
        priority=str(payload.get("priority") or "medium"),
        sharing_level=sharing_val,
        fir_number=fir_val,
        occurred_at=payload.get("occurred_at"),
        location_text=payload.get("location_text"),
        lat=payload.get("lat"),
        lng=payload.get("lng"),
        mo_tags=payload.get("mo_tags") or [],
        attributes=payload.get("attributes") or {},
        created_by=user.id,
    )
    db.add(case)
    db.flush()

    db.add(
        CaseMember(
            case_id=case.id,
            user_id=user.id,
            access="write",
            added_by=user.id,
        )
    )
    write_audit(
        db,
        action="case.create",
        user_id=user.id,
        officer_id=user.officer_id,
        object_type="case",
        object_id=str(case.id),
        details={"case_code": case.case_code, "branch_id": str(branch_id)},
    )
    write_change_event(
        db,
        kind="case.updated",
        case_id=case.id,
        entity_ref=str(case.id),
        payload={"case_id": str(case.id), "changed": ["created"]},
    )
    db.commit()
    db.refresh(case)
    return case


def update_case(db: Session, case: Case, user: User, payload: dict[str, Any]) -> Case:
    if payload.get("updated_at"):
        expected = payload["updated_at"]
        if isinstance(expected, str):
            expected_dt = datetime.fromisoformat(expected.replace("Z", "+00:00"))
        else:
            expected_dt = expected
        if case.updated_at.replace(microsecond=0) != expected_dt.replace(microsecond=0):
            raise AppError(409, "CONFLICT", "Case was modified by another user. Refresh and retry.")

    editable = (
        "title",
        "description",
        "category",
        "priority",
        "fir_number",
        "occurred_at",
        "location_text",
        "lat",
        "lng",
        "mo_tags",
        "attributes",
    )
    changed: list[str] = []
    for field in editable:
        if field in payload and getattr(case, field) != payload[field]:
            setattr(case, field, payload[field])
            changed.append(field)

    if changed:
        case.updated_at = datetime.now(UTC)
        write_audit(
            db,
            action="case.update",
            user_id=user.id,
            officer_id=user.officer_id,
            object_type="case",
            object_id=str(case.id),
            details={"changed": changed},
        )
        if any(f in _GRAPH_RELEVANT_FIELDS for f in changed):
            write_change_event(
                db,
                kind="case.updated",
                case_id=case.id,
                entity_ref=str(case.id),
                payload={"case_id": str(case.id), "changed": changed},
            )
        db.commit()
        db.refresh(case)
    return case


def transition_case_status(db: Session, case: Case, user: User, new_status: str) -> Case:
    opts = get_options("case_status", db)
    valid_vals = {o["value"] for o in opts if o.get("is_active", True)}
    if valid_vals and new_status not in valid_vals:
        raise AppError(422, "VALIDATION_ERROR", f"Invalid status '{new_status}'.")

    if new_status in _CLOSED_STATUSES:
        granted = _load_granted_keys(user.role, db)
        if CASE_CLOSE not in granted:
            raise AppError(403, "FORBIDDEN", "Permission 'case.close' is required to close a case.")
        case.closed_at = datetime.now(UTC)
    else:
        case.closed_at = None

    old_status = case.status
    case.status = new_status
    case.updated_at = datetime.now(UTC)
    write_audit(
        db,
        action="case.status",
        user_id=user.id,
        officer_id=user.officer_id,
        object_type="case",
        object_id=str(case.id),
        details={"from": old_status, "to": new_status},
    )
    write_change_event(
        db,
        kind="case.updated",
        case_id=case.id,
        entity_ref=str(case.id),
        payload={"case_id": str(case.id), "changed": ["status"]},
    )
    db.commit()
    db.refresh(case)
    return case


def change_case_sharing(db: Session, case: Case, user: User, sharing_level: str) -> Case:
    if sharing_level not in ("private", "branch", "district", "state"):
        raise AppError(422, "VALIDATION_ERROR", "Invalid sharing_level.")
    old = case.sharing_level
    case.sharing_level = sharing_level
    case.updated_at = datetime.now(UTC)
    write_audit(
        db,
        action="case.share",
        user_id=user.id,
        officer_id=user.officer_id,
        object_type="case",
        object_id=str(case.id),
        details={"from": old, "to": sharing_level},
    )
    write_change_event(
        db,
        kind="case.updated",
        case_id=case.id,
        entity_ref=str(case.id),
        payload={"case_id": str(case.id), "changed": ["sharing_level"]},
    )
    db.commit()
    db.refresh(case)
    return case


def serialize_case_summary(db: Session, case: Case, user: User) -> dict[str, Any]:
    branch = db.get(OrgUnit, case.branch_id)
    ev_count = (
        db.query(Evidence)
        .filter(Evidence.case_id == case.id, Evidence.is_deleted.is_(False))
        .count()
    )
    ppl_count = db.query(CasePerson).filter(CasePerson.case_id == case.id).count()
    creator = db.get(User, case.created_by) if case.created_by else None
    return {
        "id": str(case.id),
        "case_code": case.case_code,
        "branch_id": str(case.branch_id),
        "branch_name": branch.name if branch else None,
        "title": case.title,
        "description": case.description,
        "category": case.category,
        "status": case.status,
        "priority": case.priority,
        "sharing_level": case.sharing_level,
        "fir_number": case.fir_number,
        "occurred_at": case.occurred_at.isoformat() if case.occurred_at else None,
        "location_text": case.location_text,
        "lat": float(case.lat) if case.lat is not None else None,
        "lng": float(case.lng) if case.lng is not None else None,
        "mo_tags": case.mo_tags or [],
        "attributes": case.attributes or {},
        "analysis_state": case.analysis_state,
        "analysis_updated_at": (
            case.analysis_updated_at.isoformat() if case.analysis_updated_at else None
        ),
        "graph_version": case.graph_version,
        "closed_at": case.closed_at.isoformat() if case.closed_at else None,
        "created_by": str(case.created_by) if case.created_by else None,
        "lead_officer_name": creator.full_name if creator else None,
        "created_at": case.created_at.isoformat(),
        "updated_at": case.updated_at.isoformat(),
        "counts": {
            "evidence": ev_count,
            "people": ppl_count,
            "flags": 0,
            "predictions": 0,
        },
        "can_edit": can_edit_case(db, user, case),
    }


def add_case_member(
    db: Session, case: Case, actor: User, target_user_id: uuid.UUID, access: str
) -> dict[str, Any]:
    if access not in ("read", "write"):
        raise AppError(422, "VALIDATION_ERROR", "access must be 'read' or 'write'.")
    target = db.get(User, target_user_id)
    if target is None or not target.is_active:
        raise AppError(404, "NOT_FOUND", "Target user not found.")

    # Same state scope check (§9.7)
    case_unit = db.get(OrgUnit, case.branch_id)
    target_unit = db.get(OrgUnit, target.branch_id) if target.branch_id else None
    if (
        case_unit
        and target_unit
        and case_unit.state_id
        and target_unit.state_id
        and case_unit.state_id != target_unit.state_id
    ):
        raise AppError(403, "FORBIDDEN", "Only users within the same state scope can be added.")

    existing = (
        db.query(CaseMember)
        .filter(CaseMember.case_id == case.id, CaseMember.user_id == target.id)
        .first()
    )
    if existing:
        existing.access = access
    else:
        db.add(
            CaseMember(
                case_id=case.id,
                user_id=target.id,
                access=access,
                added_by=actor.id,
            )
        )
    write_audit(
        db,
        action="case.member_add",
        user_id=actor.id,
        officer_id=actor.officer_id,
        object_type="case",
        object_id=str(case.id),
        details={"member_id": str(target.id), "access": access},
    )
    db.commit()
    return {
        "user_id": str(target.id),
        "officer_id": target.officer_id,
        "full_name": target.full_name,
        "role": target.role,
        "access": access,
    }


def add_case_person(
    db: Session,
    case: Case,
    actor: User,
    person_id: uuid.UUID,
    role: str,
    notes: str | None,
) -> dict[str, Any]:
    person = db.get(Person, person_id)
    if person is None or person.is_deleted:
        raise AppError(404, "NOT_FOUND", "Person not found.")
    existing = (
        db.query(CasePerson)
        .filter(
            CasePerson.case_id == case.id,
            CasePerson.person_id == person.id,
            CasePerson.role == role,
        )
        .first()
    )
    if existing is None:
        cp = CasePerson(
            case_id=case.id,
            person_id=person.id,
            role=role,
            notes=notes,
            added_by=actor.id,
        )
        db.add(cp)
        db.flush()
    else:
        cp = existing
        cp.notes = notes

    write_audit(
        db,
        action="case.person_add",
        user_id=actor.id,
        officer_id=actor.officer_id,
        object_type="case",
        object_id=str(case.id),
        details={"person_id": str(person.id), "role": role},
    )
    write_change_event(
        db,
        kind="case.people_changed",
        case_id=case.id,
        entity_ref=str(case.id),
        payload={"case_id": str(case.id), "person_id": str(person.id)},
    )
    db.commit()
    return {
        "id": str(cp.id),
        "person_id": str(person.id),
        "person_code": person.person_code,
        "full_name": person.full_name,
        "role": cp.role,
        "notes": cp.notes,
        "added_at": cp.added_at.isoformat(),
    }


def add_case_note(db: Session, case: Case, actor: User, body: str) -> dict[str, Any]:
    clean = (body or "").strip()
    if not clean:
        raise AppError(422, "VALIDATION_ERROR", "Note body cannot be empty.")
    note = CaseNote(case_id=case.id, author_id=actor.id, body=clean)
    db.add(note)
    db.flush()
    write_audit(
        db,
        action="case.note_add",
        user_id=actor.id,
        officer_id=actor.officer_id,
        object_type="case",
        object_id=str(case.id),
        details={"note_id": str(note.id)},
    )
    db.commit()
    db.refresh(note)
    return {
        "id": str(note.id),
        "author_id": str(actor.id),
        "author_name": actor.full_name,
        "body": note.body,
        "created_at": note.created_at.isoformat(),
    }
