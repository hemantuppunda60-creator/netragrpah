"""Organisation scope and sensitive-field masking helpers (spec §8.4 & §8.6)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.normalise import mask_value
from app.core.permissions import REGISTRY_VIEW_SENSITIVE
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
