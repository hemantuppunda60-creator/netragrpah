"""Organisation scope and sensitive-field masking helpers (spec §8.4 & §8.6)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import and_, exists, false, or_, select, text
from sqlalchemy.orm import Session

from app.core.normalise import mask_value
from app.core.permissions import CASE_READ, CASE_WRITE, REGISTRY_VIEW_SENSITIVE
from app.db.models.cases import Case, CaseMember
from app.db.models.config import SystemSetting
from app.db.models.org import OrgUnit
from app.deps import _load_granted_keys


def get_scope_unit_ids(db: Session, unit_id: uuid.UUID | None) -> set[uuid.UUID] | None:
    """Return all org_unit IDs under unit_id (inclusive), or None for HQ-level users."""
    if unit_id is None:
        return None
    rows = db.execute(
        text("""
            SELECT id FROM org_units
            WHERE id = :uid OR parent_id = :uid OR district_id = :uid OR state_id = :uid
            """),
        {"uid": str(unit_id)},
    ).fetchall()
    return {r[0] for r in rows}


def can_view_sensitive_person(
    db: Session,
    user: Any,
    source_branch_id: uuid.UUID | None,
) -> bool:
    """Return True if user may view unmasked sensitive fields for this person (spec §8.6)."""
    granted = _load_granted_keys(user.role, db)
    if REGISTRY_VIEW_SENSITIVE not in granted:
        return False

    scope_ids = get_scope_unit_ids(db, user.branch_id)
    if scope_ids is None:
        return True
    return bool(source_branch_id is not None and source_branch_id in scope_ids)


def apply_person_masking(
    person_dict: dict[str, Any],
    identifiers: list[dict[str, Any]],
    *,
    unmasked: bool,
) -> dict[str, Any]:
    """Return person profile dict with §8.6 masking applied when unmasked=False."""
    if unmasked:
        return person_dict | {
            "identifiers": identifiers,
            "masked": False,
        }

    dob = person_dict.get("date_of_birth")
    dob_masked = str(dob)[:4] if dob else None

    masked_idents = [
        {
            "id": str(ident["id"]),
            "kind": ident["kind"],
            "raw_value": mask_value(ident["raw_value"]),
            "label": ident.get("label"),
            "is_active": ident.get("is_active", True),
            "masked": True,
        }
        for ident in identifiers
    ]

    out = dict(person_dict)
    out["date_of_birth"] = dob_masked
    out["approx_age"] = None
    out["address_text"] = None
    out["photo_object_key"] = None
    out["notes"] = None
    out["identifiers"] = masked_idents
    out["masked"] = True
    return out


def _get_bool_setting(db: Session, key: str, default: bool = True) -> bool:
    row = db.get(SystemSetting, key)
    if row is None:
        return default
    val = row.value
    if isinstance(val, dict) and "v" in val:
        val = val["v"]
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        return val.lower() in {"1", "true", "yes"}
    return bool(val)


def _has_active_grant(db: Session, user_id: uuid.UUID, case_id: uuid.UUID) -> bool:
    """Check approved, non-expired access_requests and expire past-due grants (spec §8.5)."""
    exists_tbl = db.execute(
        text("SELECT to_regclass('public.access_requests')")
    ).scalar_one_or_none()
    if not exists_tbl:
        return False

    # Boundary check: mark any past-due approved grant for this (user, case) as expired
    expired_rows = db.execute(
        text(
            "UPDATE access_requests SET state = 'expired' "
            "WHERE requester_id = :uid AND case_id = :cid "
            "AND state = 'approved' AND expires_at IS NOT NULL AND expires_at <= now() "
            "RETURNING id"
        ),
        {"uid": str(user_id), "cid": str(case_id)},
    ).fetchall()
    if expired_rows:
        from app.core.audit import write_audit

        for (req_id,) in expired_rows:
            write_audit(
                db,
                action="access.expire",
                object_type="access_request",
                object_id=str(req_id),
                details={"case_id": str(case_id), "requester_id": str(user_id)},
            )
        db.commit()

    row = db.execute(
        text(
            "SELECT 1 FROM access_requests WHERE requester_id = :uid AND case_id = :cid "
            "AND state = 'approved' AND (expires_at IS NULL OR expires_at > now()) LIMIT 1"
        ),
        {"uid": str(user_id), "cid": str(case_id)},
    ).first()
    return row is not None


def _unit_district_and_state(
    db: Session, unit_id: uuid.UUID | None
) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    if unit_id is None:
        return None, None
    unit = db.get(OrgUnit, unit_id)
    if unit is None:
        return None, None
    district_id = unit.district_id or (unit.id if unit.level == "district" else None)
    state_id = unit.state_id or (unit.id if unit.level == "state" else None)
    return district_id, state_id


def can_view_case(db: Session, user: Any, case: Case) -> bool:
    """Return True if user may view case under §8.4 scoping rules."""
    granted = _load_granted_keys(user.role, db)
    if case.is_deleted or CASE_READ not in granted:
        return False

    is_member = (
        db.execute(
            select(CaseMember.case_id).where(
                CaseMember.case_id == case.id,
                CaseMember.user_id == user.id,
            )
        ).first()
        is not None
    )
    if is_member:
        return True

    branch_wide = _get_bool_setting(db, "security.branch_wide_case_read", default=True)
    scope_ids = get_scope_unit_ids(db, user.branch_id)
    if branch_wide and (scope_ids is None or case.branch_id in scope_ids):
        return True

    user_dist, user_state = _unit_district_and_state(db, user.branch_id)
    case_dist, case_state = _unit_district_and_state(db, case.branch_id)
    if case.sharing_level == "district" and user_dist is not None and user_dist == case_dist:
        return True
    if case.sharing_level == "state" and user_state is not None and user_state == case_state:
        return True

    return _has_active_grant(db, user.id, case.id)


def can_edit_case(db: Session, user: Any, case: Case) -> bool:
    """Return True if user may edit case under §8.4 (creator or write-member)."""
    if not can_view_case(db, user, case):
        return False
    granted = _load_granted_keys(user.role, db)
    if CASE_WRITE not in granted:
        return False
    if case.created_by == user.id:
        return True
    member_access = db.execute(
        select(CaseMember.access).where(
            CaseMember.case_id == case.id,
            CaseMember.user_id == user.id,
        )
    ).scalar_one_or_none()
    return member_access == "write"


def visible_cases_query(db: Session, user: Any):
    """Return a SQLAlchemy Select[Case] filtered to cases visible to user (§8.4)."""
    stmt = select(Case).where(Case.is_deleted.is_(False))
    granted = _load_granted_keys(user.role, db)
    if CASE_READ not in granted:
        return stmt.where(false())

    member_exists = exists(
        select(CaseMember.case_id).where(
            CaseMember.case_id == Case.id,
            CaseMember.user_id == user.id,
        )
    )
    clauses: list[Any] = [member_exists]

    branch_wide = _get_bool_setting(db, "security.branch_wide_case_read", default=True)
    scope_ids = get_scope_unit_ids(db, user.branch_id)
    if scope_ids is None:
        if branch_wide:
            return stmt
    else:
        if branch_wide and scope_ids:
            clauses.append(Case.branch_id.in_(scope_ids))

        user_dist, user_state = _unit_district_and_state(db, user.branch_id)
        if user_dist is not None:
            dist_units = select(OrgUnit.id).where(
                or_(OrgUnit.id == user_dist, OrgUnit.district_id == user_dist)
            )
            clauses.append(and_(Case.sharing_level == "district", Case.branch_id.in_(dist_units)))
        if user_state is not None:
            state_units = select(OrgUnit.id).where(
                or_(OrgUnit.id == user_state, OrgUnit.state_id == user_state)
            )
            clauses.append(and_(Case.sharing_level == "state", Case.branch_id.in_(state_units)))

    exists_tbl = db.execute(text("SELECT to_regclass('public.access_grants')")).scalar_one_or_none()
    if exists_tbl:
        grant_exists = text(
            "EXISTS (SELECT 1 FROM access_grants ag WHERE ag.case_id = cases.id "
            "AND ag.requester_id = :grant_uid AND ag.status = 'approved' "
            "AND ag.revoked_at IS NULL AND (ag.expires_at IS NULL OR ag.expires_at > now()))"
        ).bindparams(grant_uid=str(user.id))
        clauses.append(grant_exists)

    return stmt.where(or_(*clauses))
