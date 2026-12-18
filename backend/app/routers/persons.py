"""People, identifiers, and relations endpoints (spec §9.6)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, field_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.errors import AppError
from app.core.events import write_change_event
from app.core.normalise import next_person_code, normalise_identifier, normalise_name
from app.core.permissions import REGISTRY_READ, REGISTRY_SET_STATUS, REGISTRY_WRITE
from app.core.scoping import apply_person_masking, can_view_sensitive_person
from app.core.settings_store import get_setting
from app.db.models.registry import Identifier, Person, PersonRelation
from app.deps import CurrentUser, DbDep, get_client_ip, require_permission
from app.services.dedupe_service import (
    find_candidate_matches,
    upsert_duplicates_for_person,
)

router = APIRouter(prefix="/persons", tags=["persons"])

RegReadDep = require_permission(REGISTRY_READ)
RegWriteDep = require_permission(REGISTRY_WRITE)
RegStatusDep = require_permission(REGISTRY_SET_STATUS)


def _resolve_person(db: Session, person_ref: str) -> Person | None:
    """Resolve a person by UUID or person_code (e.g. P-0000001)."""
    if person_ref.upper().startswith("P-"):
        row = db.execute(
            text("SELECT id FROM persons WHERE person_code = :code AND NOT is_deleted"),
            {"code": person_ref.upper()},
        ).fetchone()
        if not row:
            return None
        return db.get(Person, row[0])
    try:
        uid = uuid.UUID(person_ref)
    except ValueError:
        return None
    p = db.get(Person, uid)
    if p is None or p.is_deleted:
        return None
    return p


def _load_person_identifiers(
    db: Session,
    person_id: uuid.UUID,
    full_name: str | None = None,
) -> list[dict[str, Any]]:
    rows = (
        db.execute(
            text("""
                SELECT id, kind, raw_value, normalized_value, label, source, is_active, created_at
                FROM identifiers
                WHERE person_id = :pid AND is_active = true
                ORDER BY created_at ASC
                """),
            {"pid": str(person_id)},
        )
        .mappings()
        .fetchall()
    )
    results = [dict(r) | {"id": str(r["id"])} for r in rows]
    seen = {(r["kind"], r["normalized_value"]) for r in results}

    # Also surface Phone / BankAccount / Vehicle / Email nodes linked to this person in Neo4j
    try:
        from app.neo.client import get_neo4j_driver

        driver = get_neo4j_driver()
        label_to_kind = {
            "Phone": "phone",
            "BankAccount": "bank_account",
            "Vehicle": "vehicle",
            "Email": "email",
        }
        with driver.session() as neo:
            neo_rows = neo.run(
                """
                MATCH (p:Person)-[]-(n)
                WHERE (p.person_id = $pid OR ($pname <> '' AND toLower(p.name) = toLower($pname)))
                  AND any(lbl IN labels(n) WHERE lbl IN ['Phone', 'BankAccount', 'Vehicle', 'Email'])
                RETURN DISTINCT labels(n) AS lbls, n.name AS name, n.key AS nkey
                LIMIT 50
                """,
                pid=str(person_id),
                pname=(full_name or "").strip(),
            )
            for rec in neo_rows:
                lbls = rec.get("lbls") or []
                kind = next((label_to_kind[lbl] for lbl in lbls if lbl in label_to_kind), None)
                raw = (rec.get("name") or rec.get("nkey") or "").strip()
                if not kind or not raw:
                    continue
                norm = normalise_identifier(kind, raw)
                if (kind, norm) in seen:
                    continue
                seen.add((kind, norm))
                results.append(
                    {
                        "id": f"graph:{kind}:{norm}",
                        "kind": kind,
                        "raw_value": raw,
                        "normalized_value": norm,
                        "label": "From case evidence",
                        "source": "graph",
                        "is_active": True,
                        "created_at": None,
                    }
                )
    except Exception:
        pass

    return results


def _serialize_person(
    db: Session,
    person: Person,
    current_user: Any,
    *,
    audit_sensitive: bool = False,
    request: Request | None = None,
) -> dict[str, Any]:
    unmasked = can_view_sensitive_person(db, current_user, person.source_branch_id)
    if (
        audit_sensitive
        and unmasked
        and person.source_branch_id is not None
        and current_user.branch_id is not None
        and person.source_branch_id != current_user.branch_id
    ):
        write_audit(
            db,
            action="person.view_sensitive",
            user_id=current_user.id,
            officer_id=current_user.officer_id,
            role=current_user.role,
            object_type="person",
            object_id=str(person.id),
            ip=get_client_ip(request) if request else None,
        )
        db.commit()

    idents = _load_person_identifiers(db, person.id, person.full_name)
    base = {
        "id": str(person.id),
        "person_code": person.person_code,
        "full_name": person.full_name,
        "aliases": list(person.aliases or []),
        "gender": person.gender,
        "date_of_birth": person.date_of_birth.isoformat() if person.date_of_birth else None,
        "approx_age": person.approx_age,
        "address_text": person.address_text,
        "photo_object_key": person.photo_object_key,
        "status": person.status,
        "status_reason": person.status_reason,
        "source_branch_id": str(person.source_branch_id) if person.source_branch_id else None,
        "sharing_level": person.sharing_level,
        "crime_categories": list(person.crime_categories or []),
        "attributes": person.attributes or {},
        "notes": person.notes,
        "merged_into_id": str(person.merged_into_id) if person.merged_into_id else None,
        "created_at": person.created_at.isoformat() if person.created_at else None,
        "updated_at": person.updated_at.isoformat() if person.updated_at else None,
    }
    return apply_person_masking(base, idents, unmasked=unmasked)


@router.get("")
def list_persons(
    current_user: CurrentUser,
    _: Annotated[object, RegReadDep],
    db: DbDep,
    q: str | None = Query(None),
    status: str | None = Query(None),
    category: str | None = Query(None),
    branch_id: Annotated[uuid.UUID | None, Query()] = None,
    identifier: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
) -> dict[str, Any]:
    conditions = ["NOT p.is_deleted", "p.merged_into_id IS NULL"]
    params: dict[str, Any] = {}

    if status:
        conditions.append("p.status = :status")
        params["status"] = status
    if category:
        conditions.append(":cat = ANY(p.crime_categories)")
        params["cat"] = category
    if branch_id:
        conditions.append("p.source_branch_id = :bid")
        params["bid"] = str(branch_id)
    if identifier:
        norm_phone = normalise_identifier("phone", identifier)
        norm_veh = normalise_identifier("vehicle", identifier)
        norm_bank = normalise_identifier("bank_account", identifier)
        conditions.append("""
            EXISTS (
                SELECT 1 FROM identifiers i
                WHERE i.person_id = p.id AND i.is_active = true
                  AND (i.normalized_value IN (:ip, :iv, :ib, :iraw) OR i.raw_value ILIKE :ilike)
            )
            """)
        params["ip"] = norm_phone
        params["iv"] = norm_veh
        params["ib"] = norm_bank
        params["iraw"] = identifier.strip().lower()
        params["ilike"] = f"%{identifier.strip()}%"
    if q:
        q_clean = q.strip()
        q_norm = normalise_name(q_clean)
        q_phone = normalise_identifier("phone", q_clean)
        q_veh = normalise_identifier("vehicle", q_clean)
        conditions.append("""
            (
                p.person_code ILIKE :q_like
                OR p.normalized_name ILIKE :qn_like
                OR p.normalized_name % :qn
                OR EXISTS (SELECT 1 FROM unnest(p.aliases) a WHERE lower(a) LIKE :qn_like)
                OR EXISTS (
                    SELECT 1 FROM identifiers i
                    WHERE i.person_id = p.id AND i.is_active = true
                      AND (i.normalized_value IN (:qp, :qv, :qn) OR i.raw_value ILIKE :q_like)
                )
            )
            """)
        params["q_like"] = f"%{q_clean}%"
        params["qn_like"] = f"%{q_norm}%"
        params["qn"] = q_norm
        params["qp"] = q_phone
        params["qv"] = q_veh

    where = " AND ".join(conditions)
    total = db.execute(text(f"SELECT COUNT(*) FROM persons p WHERE {where}"), params).scalar() or 0
    rows = db.execute(
        text(f"""
            SELECT p.id
            FROM persons p
            WHERE {where}
            ORDER BY p.updated_at DESC
            LIMIT :lim OFFSET :off
            """),
        params | {"lim": page_size, "off": (page - 1) * page_size},
    ).fetchall()
    items = []
    for (pid,) in rows:
        person = db.get(Person, pid)
        if person:
            items.append(_serialize_person(db, person, current_user))
    return {"items": items, "total": total, "page": page, "page_size": page_size}


class IdentifierInput(BaseModel):
    kind: str
    value: str
    label: str | None = None
    model_config = {"extra": "forbid"}

    @field_validator("kind")
    @classmethod
    def _valid_kind(cls, v: str) -> str:
        if v not in ("phone", "vehicle", "bank_account", "email", "id_document"):
            raise ValueError("Invalid identifier kind.")
        return v


class CheckDuplicatesRequest(BaseModel):
    full_name: str
    aliases: list[str] = []
    date_of_birth: date | None = None
    address_text: str | None = None
    identifiers: list[IdentifierInput] = []
    model_config = {"extra": "forbid"}


@router.post("/check-duplicates")
def check_duplicates(
    body: CheckDuplicatesRequest,
    _: Annotated[object, RegWriteDep],
    db: DbDep,
) -> dict[str, Any]:
    matches = find_candidate_matches(
        db,
        full_name=body.full_name,
        aliases=body.aliases,
        date_of_birth=body.date_of_birth,
        address_text=body.address_text,
        identifiers=[{"kind": i.kind, "value": i.value} for i in body.identifiers],
    )
    return {"matches": matches}


class CreatePersonRequest(BaseModel):
    full_name: str
    aliases: list[str] = []
    gender: str | None = None
    date_of_birth: date | None = None
    approx_age: int | None = None
    address_text: str | None = None
    crime_categories: list[str] = []
    attributes: dict[str, Any] = {}
    notes: str | None = None
    sharing_level: str = "branch"
    source_branch_id: uuid.UUID | None = None
    identifiers: list[IdentifierInput] = []
    confirm_not_duplicate: bool = False
    model_config = {"extra": "forbid"}


@router.post("", status_code=201)
def create_person(
    body: CreatePersonRequest,
    request: Request,
    current_user: CurrentUser,
    _: Annotated[object, RegWriteDep],
    db: DbDep,
) -> dict[str, Any]:
    if not body.confirm_not_duplicate:
        matches = find_candidate_matches(
            db,
            full_name=body.full_name,
            aliases=body.aliases,
            date_of_birth=body.date_of_birth,
            address_text=body.address_text,
            identifiers=[{"kind": i.kind, "value": i.value} for i in body.identifiers],
        )
        threshold = float(get_setting("dedupe.candidate_threshold", 0.75, db))
        if any(m["score"] >= threshold for m in matches):
            raise AppError(
                409,
                "CONFLICT",
                "Possible duplicate person(s) found.",
                {"matches": matches},
            )

    branch_id = body.source_branch_id or current_user.branch_id
    person = Person(
        person_code=next_person_code(db),
        full_name=body.full_name.strip(),
        normalized_name=normalise_name(body.full_name),
        aliases=[a.strip() for a in body.aliases if a.strip()],
        gender=body.gender,
        date_of_birth=body.date_of_birth,
        approx_age=body.approx_age,
        address_text=body.address_text,
        status="recorded",
        source_branch_id=branch_id,
        sharing_level=(
            body.sharing_level
            if body.sharing_level in ("branch", "district", "state")
            else "branch"
        ),
        crime_categories=body.crime_categories,
        attributes=body.attributes,
        notes=body.notes,
        created_by=current_user.id,
    )
    db.add(person)
    db.flush()

    for ident in body.identifiers:
        nval = normalise_identifier(ident.kind, ident.value)
        db.add(
            Identifier(
                person_id=person.id,
                kind=ident.kind,
                raw_value=ident.value.strip(),
                normalized_value=nval,
                label=ident.label,
                source="registry",
                source_branch_id=branch_id,
                created_by=current_user.id,
            )
        )
    db.flush()

    upsert_duplicates_for_person(db, person.id)
    write_audit(
        db,
        action="person.create",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        role=current_user.role,
        object_type="person",
        object_id=str(person.id),
        ip=get_client_ip(request),
        details={"person_code": person.person_code},
    )
    write_change_event(db, "person.created", {"person_id": str(person.id)})
    db.commit()
    db.refresh(person)
    return _serialize_person(db, person, current_user)


@router.get("/{person_ref}")
def get_person(
    person_ref: str,
    request: Request,
    current_user: CurrentUser,
    _: Annotated[object, RegReadDep],
    db: DbDep,
) -> dict[str, Any]:
    person = _resolve_person(db, person_ref)
    if person is None:
        raise AppError(404, "NOT_FOUND", "Person not found.")
    return _serialize_person(db, person, current_user, audit_sensitive=True, request=request)


class PatchPersonRequest(BaseModel):
    full_name: str | None = None
    aliases: list[str] | None = None
    gender: str | None = None
    date_of_birth: date | None = None
    approx_age: int | None = None
    address_text: str | None = None
    crime_categories: list[str] | None = None
    attributes: dict[str, Any] | None = None
    notes: str | None = None
    sharing_level: str | None = None
    updated_at: datetime | None = None
    model_config = {"extra": "forbid"}


@router.patch("/{person_ref}")
def patch_person(
    person_ref: str,
    body: PatchPersonRequest,
    request: Request,
    current_user: CurrentUser,
    _: Annotated[object, RegWriteDep],
    db: DbDep,
) -> dict[str, Any]:
    person = _resolve_person(db, person_ref)
    if person is None:
        raise AppError(404, "NOT_FOUND", "Person not found.")
    if person.merged_into_id is not None:
        raise AppError(409, "CONFLICT", "This person was merged into another record.")

    if body.updated_at is not None and person.updated_at:
        stored_ts = person.updated_at.replace(microsecond=0)
        client_ts = body.updated_at.replace(microsecond=0)
        if stored_ts != client_ts:
            raise AppError(
                409, "CONFLICT", "Record was modified by another user. Reload and try again."
            )

    changed: list[str] = []
    if body.full_name is not None:
        person.full_name = body.full_name.strip()
        person.normalized_name = normalise_name(body.full_name)
        changed.append("full_name")
    if body.aliases is not None:
        person.aliases = [a.strip() for a in body.aliases if a.strip()]
        changed.append("aliases")
    if body.gender is not None:
        person.gender = body.gender
    if body.date_of_birth is not None:
        person.date_of_birth = body.date_of_birth
        changed.append("date_of_birth")
    if body.approx_age is not None:
        person.approx_age = body.approx_age
    if body.address_text is not None:
        person.address_text = body.address_text
        changed.append("address_text")
    if body.crime_categories is not None:
        person.crime_categories = body.crime_categories
    if body.attributes is not None:
        person.attributes = body.attributes
    if body.notes is not None:
        person.notes = body.notes
    if body.sharing_level in ("branch", "district", "state"):
        person.sharing_level = body.sharing_level

    person.updated_at = datetime.now(UTC)
    db.flush()
    upsert_duplicates_for_person(db, person.id)
    write_audit(
        db,
        action="person.update",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        role=current_user.role,
        object_type="person",
        object_id=str(person.id),
        ip=get_client_ip(request),
        details={"changed": changed},
    )
    write_change_event(db, "person.updated", {"person_id": str(person.id), "changed": changed})
    db.commit()
    db.refresh(person)
    return _serialize_person(db, person, current_user)


class SetStatusRequest(BaseModel):
    status: str
    reason: str
    model_config = {"extra": "forbid"}

    @field_validator("status")
    @classmethod
    def _valid_status(cls, v: str) -> str:
        if v not in ("recorded", "suspect", "accused", "convicted"):
            raise ValueError("Invalid person status.")
        return v

    @field_validator("reason")
    @classmethod
    def _valid_reason(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 10 or len(v) > 500:
            raise ValueError("Reason must be between 10 and 500 characters.")
        return v


@router.post("/{person_ref}/status")
def set_person_status(
    person_ref: str,
    body: SetStatusRequest,
    request: Request,
    current_user: CurrentUser,
    _: Annotated[object, RegStatusDep],
    db: DbDep,
) -> dict[str, Any]:
    person = _resolve_person(db, person_ref)
    if person is None:
        raise AppError(404, "NOT_FOUND", "Person not found.")
    if person.merged_into_id is not None:
        raise AppError(409, "CONFLICT", "Cannot change status of a merged person.")

    old_status = person.status
    person.status = body.status
    person.status_reason = body.reason
    person.status_changed_by = current_user.id
    person.status_changed_at = datetime.now(UTC)
    person.updated_at = datetime.now(UTC)

    write_audit(
        db,
        action="person.set_status",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        role=current_user.role,
        object_type="person",
        object_id=str(person.id),
        ip=get_client_ip(request),
        details={"old_status": old_status, "new_status": body.status, "reason": body.reason},
    )
    write_change_event(db, "person.status_changed", {"person_id": str(person.id)})
    db.commit()
    db.refresh(person)
    return _serialize_person(db, person, current_user)


@router.delete("/{person_ref}", status_code=204)
def delete_person(
    person_ref: str,
    request: Request,
    current_user: CurrentUser,
    _: Annotated[object, RegWriteDep],
    db: DbDep,
) -> Response:
    person = _resolve_person(db, person_ref)
    if person is None:
        raise AppError(404, "NOT_FOUND", "Person not found.")
    person.is_deleted = True
    person.updated_at = datetime.now(UTC)
    write_audit(
        db,
        action="person.delete",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        role=current_user.role,
        object_type="person",
        object_id=str(person.id),
        ip=get_client_ip(request),
    )
    db.commit()
    return Response(status_code=204)


@router.post("/{person_ref}/identifiers", status_code=201)
def add_identifier(
    person_ref: str,
    body: IdentifierInput,
    request: Request,
    current_user: CurrentUser,
    _: Annotated[object, RegWriteDep],
    db: DbDep,
) -> dict[str, Any]:
    person = _resolve_person(db, person_ref)
    if person is None:
        raise AppError(404, "NOT_FOUND", "Person not found.")

    nval = normalise_identifier(body.kind, body.value)
    ident = Identifier(
        person_id=person.id,
        kind=body.kind,
        raw_value=body.value.strip(),
        normalized_value=nval,
        label=body.label,
        source="registry",
        source_branch_id=current_user.branch_id,
        created_by=current_user.id,
    )
    db.add(ident)
    try:
        db.flush()
    except Exception:
        db.rollback()
        raise AppError(409, "CONFLICT", "Identifier already exists on this person.") from None

    shared_rows = (
        db.execute(
            text("""
                SELECT DISTINCT p.id, p.person_code, p.full_name
                FROM identifiers i
                JOIN persons p ON p.id = i.person_id
                WHERE i.kind = :kind AND i.normalized_value = :nval
                  AND i.is_active = true AND p.id <> :pid
                  AND NOT p.is_deleted AND p.merged_into_id IS NULL
                """),
            {"kind": body.kind, "nval": nval, "pid": str(person.id)},
        )
        .mappings()
        .fetchall()
    )

    upsert_duplicates_for_person(db, person.id)
    write_audit(
        db,
        action="identifier.add",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="person",
        object_id=str(person.id),
        ip=get_client_ip(request),
        details={"kind": body.kind, "last4": body.value.strip()[-4:]},
    )
    write_change_event(
        db, "person.updated", {"person_id": str(person.id), "changed": ["identifiers"]}
    )
    db.commit()
    return {
        "identifier": {
            "id": str(ident.id),
            "kind": ident.kind,
            "raw_value": ident.raw_value,
            "label": ident.label,
        },
        "shared_with": [dict(r) | {"id": str(r["id"])} for r in shared_rows],
    }


@router.delete("/{person_ref}/identifiers/{identifier_id}", status_code=204)
def remove_identifier(
    person_ref: str,
    identifier_id: uuid.UUID,
    request: Request,
    current_user: CurrentUser,
    _: Annotated[object, RegWriteDep],
    db: DbDep,
) -> Response:
    person = _resolve_person(db, person_ref)
    if person is None:
        raise AppError(404, "NOT_FOUND", "Person not found.")
    res = db.execute(
        text("UPDATE identifiers SET is_active = false WHERE id = :iid AND person_id = :pid"),
        {"iid": str(identifier_id), "pid": str(person.id)},
    )
    if res.rowcount == 0:
        raise AppError(404, "NOT_FOUND", "Identifier not found.")
    write_audit(
        db,
        action="identifier.remove",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="person",
        object_id=str(person.id),
        ip=get_client_ip(request),
    )
    db.commit()
    return Response(status_code=204)


@router.get("/{person_ref}/timeline")
def person_timeline(
    person_ref: str,
    _: Annotated[object, RegReadDep],
    db: DbDep,
) -> list[dict[str, Any]]:
    person = _resolve_person(db, person_ref)
    if person is None:
        raise AppError(404, "NOT_FOUND", "Person not found.")
    rows = (
        db.execute(
            text("""
                SELECT id, ts, officer_id, action, details
                FROM audit_log
                WHERE object_type = 'person' AND object_id = :pid
                ORDER BY ts DESC
                LIMIT 100
                """),
            {"pid": str(person.id)},
        )
        .mappings()
        .fetchall()
    )
    items = [dict(r) | {"ts": r["ts"].isoformat()} for r in rows]

    # Also include case-link events so newly resolved people show history immediately
    from app.db.models.cases import Case, CasePerson
    from app.db.models.user import User

    cp_rows = (
        db.query(CasePerson, Case, User)
        .join(Case, Case.id == CasePerson.case_id)
        .outerjoin(User, User.id == CasePerson.added_by)
        .filter(CasePerson.person_id == person.id, Case.is_deleted.is_(False))
        .order_by(CasePerson.added_at.desc())
        .limit(50)
        .all()
    )
    for cp, c, u in cp_rows:
        ts = cp.added_at or person.created_at
        items.append(
            {
                "id": f"case-link:{cp.id}",
                "ts": ts.isoformat() if ts else "",
                "officer_id": u.officer_id if u else "system",
                "action": f"Linked to case {c.case_code} ({cp.role})",
                "details": {"case_code": c.case_code, "title": c.title, "role": cp.role},
            }
        )
    items.sort(key=lambda x: x["ts"] or "", reverse=True)
    return items


@router.get("/{person_ref}/cases")
def person_cases(
    person_ref: str,
    current_user: CurrentUser,
    _: Annotated[object, RegReadDep],
    db: DbDep,
) -> dict[str, Any]:
    from app.core.scoping import can_view_case
    from app.db.models.cases import Case, CasePerson

    person = _resolve_person(db, person_ref)
    if person is None:
        raise AppError(404, "NOT_FOUND", "Person not found.")

    rows = (
        db.query(CasePerson, Case)
        .join(Case, Case.id == CasePerson.case_id)
        .filter(CasePerson.person_id == person.id, Case.is_deleted.is_(False))
        .order_by(Case.created_at.desc())
        .all()
    )
    items: list[dict[str, Any]] = []
    restricted_count = 0
    seen_case_ids: set[str] = set()
    for cp, c in rows:
        cid = str(c.id)
        if cid in seen_case_ids:
            continue
        seen_case_ids.add(cid)
        if can_view_case(db, current_user, c):
            items.append(
                {
                    "id": cid,
                    "case_code": c.case_code,
                    "title": c.title,
                    "status": c.status,
                    "category": c.category,
                    "role_in_case": cp.role,
                }
            )
        else:
            restricted_count += 1
    return {"items": items, "restricted_count": restricted_count}


@router.get("/{person_ref}/relations")
def list_person_relations(
    person_ref: str,
    _: Annotated[object, RegReadDep],
    db: DbDep,
) -> list[dict[str, Any]]:
    person = _resolve_person(db, person_ref)
    if person is None:
        raise AppError(404, "NOT_FOUND", "Person not found.")
    rows = (
        db.execute(
            text("""
                SELECT r.id, r.relation_type, r.notes, r.created_at,
                       p.id AS other_id, p.person_code AS other_code, p.full_name AS other_name
                FROM person_relations r
                JOIN persons p ON p.id = CASE WHEN r.person_a = :pid THEN r.person_b ELSE r.person_a END
                WHERE (r.person_a = :pid OR r.person_b = :pid) AND NOT p.is_deleted
                ORDER BY r.created_at DESC
                """),
            {"pid": str(person.id)},
        )
        .mappings()
        .fetchall()
    )
    return [
        {
            "id": str(r["id"]),
            "relation_type": r["relation_type"],
            "notes": r["notes"],
            "other_person": {
                "id": str(r["other_id"]),
                "person_code": r["other_code"],
                "full_name": r["other_name"],
            },
            "created_at": r["created_at"].isoformat(),
        }
        for r in rows
    ]


class AddRelationRequest(BaseModel):
    other_person_id: uuid.UUID
    relation_type: str
    notes: str | None = None
    model_config = {"extra": "forbid"}


@router.post("/{person_ref}/relations", status_code=201)
def add_person_relation(
    person_ref: str,
    body: AddRelationRequest,
    current_user: CurrentUser,
    _: Annotated[object, RegWriteDep],
    db: DbDep,
) -> dict[str, Any]:
    person = _resolve_person(db, person_ref)
    if person is None:
        raise AppError(404, "NOT_FOUND", "Person not found.")
    if person.id == body.other_person_id:
        raise AppError(400, "BAD_REQUEST", "Cannot relate a person to themselves.")
    other = db.get(Person, body.other_person_id)
    if other is None or other.is_deleted:
        raise AppError(404, "NOT_FOUND", "Other person not found.")

    rel = PersonRelation(
        person_a=person.id,
        person_b=body.other_person_id,
        relation_type=body.relation_type,
        notes=body.notes,
        created_by=current_user.id,
    )
    db.add(rel)
    db.commit()
    db.refresh(rel)
    return {"id": str(rel.id), "relation_type": rel.relation_type}
