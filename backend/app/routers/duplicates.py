"""Duplicate review and merge endpoints (spec §9.6)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel
from sqlalchemy import text

from app.core.audit import write_audit
from app.core.errors import AppError
from app.core.events import write_change_event
from app.core.normalise import normalise_name
from app.core.permissions import DUPLICATES_REVIEW
from app.db.models.registry import DuplicateCandidate, Person, PersonMerge
from app.deps import CurrentUser, DbDep, get_client_ip, require_permission
from app.routers.persons import _load_person_identifiers

router = APIRouter(prefix="/duplicates", tags=["duplicates"])

DupReviewDep = require_permission(DUPLICATES_REVIEW)


def _person_brief(person: Person) -> dict[str, Any]:
    return {
        "id": str(person.id),
        "person_code": person.person_code,
        "full_name": person.full_name,
        "aliases": list(person.aliases or []),
        "gender": person.gender,
        "date_of_birth": person.date_of_birth.isoformat() if person.date_of_birth else None,
        "address_text": person.address_text,
        "status": person.status,
        "crime_categories": list(person.crime_categories or []),
    }


@router.get("")
def list_duplicates(
    _: Annotated[object, DupReviewDep],
    db: DbDep,
    state: str = Query("pending"),
    min_score: float = Query(0.0, ge=0.0, le=1.0),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
) -> dict[str, Any]:
    total = (
        db.execute(
            text("SELECT COUNT(*) FROM duplicate_candidates WHERE state = :st AND score >= :ms"),
            {"st": state, "ms": min_score},
        ).scalar()
        or 0
    )
    rows = (
        db.execute(
            text("""
                SELECT id, person_a, person_b, score, reasons, state, created_at
                FROM duplicate_candidates
                WHERE state = :st AND score >= :ms
                ORDER BY score DESC, created_at DESC
                LIMIT :lim OFFSET :off
                """),
            {"st": state, "ms": min_score, "lim": page_size, "off": (page - 1) * page_size},
        )
        .mappings()
        .fetchall()
    )
    items = []
    for r in rows:
        pa = db.get(Person, r["person_a"])
        pb = db.get(Person, r["person_b"])
        if not pa or not pb:
            continue
        items.append(
            {
                "id": str(r["id"]),
                "score": float(r["score"]),
                "reasons": r["reasons"],
                "state": r["state"],
                "person_a": _person_brief(pa),
                "person_b": _person_brief(pb),
                "created_at": r["created_at"].isoformat(),
            }
        )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/{dup_id}")
def get_duplicate_detail(
    dup_id: uuid.UUID,
    _: Annotated[object, DupReviewDep],
    db: DbDep,
) -> dict[str, Any]:
    dc = db.get(DuplicateCandidate, dup_id)
    if dc is None:
        raise AppError(404, "NOT_FOUND", "Duplicate candidate not found.")
    pa = db.get(Person, dc.person_a)
    pb = db.get(Person, dc.person_b)
    if not pa or not pb:
        raise AppError(404, "NOT_FOUND", "Person record missing.")

    return {
        "id": str(dc.id),
        "score": float(dc.score),
        "reasons": dc.reasons,
        "state": dc.state,
        "person_a": _person_brief(pa) | {"identifiers": _load_person_identifiers(db, pa.id)},
        "person_b": _person_brief(pb) | {"identifiers": _load_person_identifiers(db, pb.id)},
    }


class MergeRequest(BaseModel):
    keep_person_id: uuid.UUID
    field_choices: dict[str, str] = {}
    model_config = {"extra": "forbid"}


@router.post("/{dup_id}/merge")
def merge_duplicate(
    dup_id: uuid.UUID,
    body: MergeRequest,
    request: Request,
    current_user: CurrentUser,
    _: Annotated[object, DupReviewDep],
    db: DbDep,
) -> dict[str, Any]:
    dc = db.get(DuplicateCandidate, dup_id)
    if dc is None:
        raise AppError(404, "NOT_FOUND", "Duplicate candidate not found.")
    if dc.state == "merged":
        raise AppError(409, "CONFLICT", "This pair has already been merged.")
    if body.keep_person_id not in (dc.person_a, dc.person_b):
        raise AppError(400, "BAD_REQUEST", "keep_person_id must be one of the two candidates.")

    other_id = dc.person_b if body.keep_person_id == dc.person_a else dc.person_a
    kept = db.get(Person, body.keep_person_id)
    merged = db.get(Person, other_id)
    if not kept or not merged or kept.merged_into_id or merged.merged_into_id:
        raise AppError(409, "CONFLICT", "One of the persons is already merged.")

    # Snapshot merged person + identifiers before modifying
    merged_idents = _load_person_identifiers(db, merged.id)
    snapshot = json.loads(
        json.dumps(
            {
                "person": _person_brief(merged),
                "identifiers": merged_idents,
            },
            default=str,
        )
    )
    db.add(
        PersonMerge(
            kept_person_id=kept.id,
            merged_person_id=merged.id,
            snapshot=snapshot,
            merged_by=current_user.id,
        )
    )

    # Apply field_choices ('other' takes from merged)
    for field in ("full_name", "gender", "date_of_birth", "address_text", "notes"):
        if body.field_choices.get(field) == "other":
            val = getattr(merged, field)
            if val is not None:
                setattr(kept, field, val)
                if field == "full_name":
                    kept.normalized_name = normalise_name(val)

    # Combine aliases (include merged person's name and code as aliases)
    combined_aliases = list(
        dict.fromkeys(
            [
                *(kept.aliases or []),
                merged.full_name,
                merged.person_code,
                *(merged.aliases or []),
            ]
        )
    )
    kept.aliases = combined_aliases
    kept.crime_categories = list(
        dict.fromkeys([*(kept.crime_categories or []), *(merged.crime_categories or [])])
    )
    kept.updated_at = datetime.now(UTC)

    # Move identifiers (skip conflicts)
    for ident in merged_idents:
        exists = db.execute(
            text(
                "SELECT 1 FROM identifiers WHERE person_id = :k AND kind = :kind AND normalized_value = :nv"
            ),
            {"k": str(kept.id), "kind": ident["kind"], "nv": ident["normalized_value"]},
        ).fetchone()
        if exists:
            db.execute(
                text("UPDATE identifiers SET is_active = false WHERE id = :iid"),
                {"iid": ident["id"]},
            )
        else:
            db.execute(
                text("UPDATE identifiers SET person_id = :k, source = 'merge' WHERE id = :iid"),
                {"k": str(kept.id), "iid": ident["id"]},
            )

    # Re-point relations
    db.execute(
        text("UPDATE person_relations SET person_a = :k WHERE person_a = :m AND person_b <> :k"),
        {"k": str(kept.id), "m": str(merged.id)},
    )
    db.execute(
        text("UPDATE person_relations SET person_b = :k WHERE person_b = :m AND person_a <> :k"),
        {"k": str(kept.id), "m": str(merged.id)},
    )

    # Mark merged person
    merged.merged_into_id = kept.id
    merged.updated_at = datetime.now(UTC)

    # Close candidate
    dc.state = "merged"
    dc.reviewed_by = current_user.id
    dc.reviewed_at = datetime.now(UTC)

    write_audit(
        db,
        action="person.merge",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        role=current_user.role,
        object_type="person",
        object_id=str(kept.id),
        ip=get_client_ip(request),
        details={
            "kept_id": str(kept.id),
            "merged_id": str(merged.id),
            "merged_code": merged.person_code,
        },
    )
    write_change_event(db, "person.merged", {"kept_id": str(kept.id), "merged_id": str(merged.id)})
    db.commit()
    return {"kept_person_id": str(kept.id), "merged_person_id": str(merged.id)}


class RejectRequest(BaseModel):
    note: str | None = None
    model_config = {"extra": "forbid"}


@router.post("/{dup_id}/reject")
def reject_duplicate(
    dup_id: uuid.UUID,
    body: RejectRequest,
    current_user: CurrentUser,
    _: Annotated[object, DupReviewDep],
    db: DbDep,
) -> dict[str, Any]:
    dc = db.get(DuplicateCandidate, dup_id)
    if dc is None:
        raise AppError(404, "NOT_FOUND", "Duplicate candidate not found.")
    dc.state = "rejected"
    dc.reviewed_by = current_user.id
    dc.reviewed_at = datetime.now(UTC)
    db.commit()
    return {"id": str(dc.id), "state": "rejected"}
