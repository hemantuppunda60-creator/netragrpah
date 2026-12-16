"""Cases, team, people, notes, and activity endpoints (spec §9.7)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import exists, or_, text

from app.core.audit import write_audit
from app.core.errors import AppError
from app.core.events import write_change_event
from app.core.normalise import next_person_code, normalise_name
from app.core.permissions import (
    CASE_ASSIGN,
    CASE_CREATE,
    CASE_READ,
    CASE_SHARE,
    CASE_WRITE,
)
from app.core.scoping import can_edit_case, visible_cases_query
from app.db.models.cases import Case, CaseMember, CaseNote, CasePerson, Evidence
from app.db.models.config import DictionaryTerm
from app.db.models.registry import Person
from app.db.models.user import User
from app.db.mongo import get_mongo_db
from app.deps import CurrentUser, DbDep, require_permission
from app.pipeline.graph_load import rekey_person_graph
from app.services.case_service import (
    add_case_member,
    add_case_note,
    add_case_person,
    change_case_sharing,
    create_case,
    require_case_edit,
    resolve_case_or_404,
    serialize_case_summary,
    transition_case_status,
    update_case,
)

router = APIRouter(prefix="/cases", tags=["cases"])


class CaseCreateIn(BaseModel):
    title: str
    description: str | None = None
    category: str | None = None
    status: str | None = None
    priority: str | None = "medium"
    sharing_level: str | None = None
    branch_id: str | None = None
    fir_number: str | None = None
    occurred_at: datetime | None = None
    location_text: str | None = None
    lat: float | None = None
    lng: float | None = None
    mo_tags: list[str] = []
    attributes: dict[str, Any] = {}


class CasePatchIn(BaseModel):
    title: str | None = None
    description: str | None = None
    category: str | None = None
    priority: str | None = None
    fir_number: str | None = None
    occurred_at: datetime | None = None
    location_text: str | None = None
    lat: float | None = None
    lng: float | None = None
    mo_tags: list[str] | None = None
    attributes: dict[str, Any] | None = None
    updated_at: datetime | None = None


class StatusIn(BaseModel):
    status: str


class SharingIn(BaseModel):
    sharing_level: str


class MemberIn(BaseModel):
    user_id: str
    access: str = "read"


class CasePersonIn(BaseModel):
    person_id: str
    role: str
    notes: str | None = None


class NoteIn(BaseModel):
    body: str


@router.get("", dependencies=[require_permission(CASE_READ)])
def list_cases(
    current_user: CurrentUser,
    db: DbDep,
    status: str | None = Query(None),
    category: str | None = Query(None),
    branch_id: str | None = Query(None),
    q: str | None = Query(None),
    mine: bool = Query(False),
    shared_with_me: bool = Query(False),
    analysis_state: str | None = Query(None),
    from_dt: Annotated[datetime | None, Query(alias="from")] = None,
    to_dt: Annotated[datetime | None, Query(alias="to")] = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    stmt = visible_cases_query(db, current_user)
    if status:
        stmt = stmt.where(Case.status == status)
    if category:
        stmt = stmt.where(Case.category == category)
    if branch_id:
        stmt = stmt.where(Case.branch_id == uuid.UUID(branch_id))
    if analysis_state:
        stmt = stmt.where(Case.analysis_state == analysis_state)
    if mine:
        stmt = stmt.where(
            or_(
                Case.created_by == current_user.id,
                exists().where(
                    CaseMember.case_id == Case.id,
                    CaseMember.user_id == current_user.id,
                ),
            )
        )
    if shared_with_me:
        stmt = stmt.where(Case.created_by != current_user.id)
    if from_dt:
        stmt = stmt.where(Case.created_at >= from_dt)
    if to_dt:
        stmt = stmt.where(Case.created_at <= to_dt)
    if q:
        pat = f"%{q.strip()}%"
        person_match = exists().where(
            CasePerson.case_id == Case.id,
            CasePerson.person_id == Person.id,
            Person.full_name.ilike(pat),
        )
        stmt = stmt.where(or_(Case.title.ilike(pat), Case.case_code.ilike(pat), person_match))

    rows = db.scalars(stmt.order_by(Case.updated_at.desc()).offset(offset).limit(limit)).all()
    items = [serialize_case_summary(db, c, current_user) for c in rows]
    return {"items": items, "total": len(items)}


@router.post("", status_code=201, dependencies=[require_permission(CASE_CREATE)])
def create_case_endpoint(
    body: CaseCreateIn,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    case = create_case(db, current_user, body.model_dump())
    return serialize_case_summary(db, case, current_user)


@router.get("/lookup", dependencies=[require_permission(CASE_READ)])
def lookup_case_endpoint(
    code: str,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    case = resolve_case_or_404(db, code, current_user)
    return serialize_case_summary(db, case, current_user)


@router.get("/{case_id}", dependencies=[require_permission(CASE_READ)])
def get_case_endpoint(
    case_id: str,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    case = resolve_case_or_404(db, case_id, current_user)
    return serialize_case_summary(db, case, current_user)


@router.patch("/{case_id}", dependencies=[require_permission(CASE_WRITE)])
def patch_case_endpoint(
    case_id: str,
    body: CasePatchIn,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    case = require_case_edit(db, case_id, current_user)
    updated = update_case(db, case, current_user, body.model_dump(exclude_unset=True))
    return serialize_case_summary(db, updated, current_user)


@router.post("/{case_id}/status", dependencies=[require_permission(CASE_WRITE)])
def change_status_endpoint(
    case_id: str,
    body: StatusIn,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    case = require_case_edit(db, case_id, current_user)
    updated = transition_case_status(db, case, current_user, body.status)
    return serialize_case_summary(db, updated, current_user)


@router.post("/{case_id}/sharing", dependencies=[require_permission(CASE_SHARE)])
def change_sharing_endpoint(
    case_id: str,
    body: SharingIn,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    case = resolve_case_or_404(db, case_id, current_user)
    if not can_edit_case(db, current_user, case):
        raise AppError(403, "FORBIDDEN", "Only write members or the creator can change sharing.")
    updated = change_case_sharing(db, case, current_user, body.sharing_level)
    return serialize_case_summary(db, updated, current_user)


@router.get("/{case_id}/members", dependencies=[require_permission(CASE_READ)])
def list_members_endpoint(
    case_id: str,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    case = resolve_case_or_404(db, case_id, current_user)
    rows = (
        db.query(CaseMember, User)
        .join(User, User.id == CaseMember.user_id)
        .filter(CaseMember.case_id == case.id)
        .all()
    )
    return {
        "items": [
            {
                "user_id": str(u.id),
                "officer_id": u.officer_id,
                "full_name": u.full_name,
                "role": u.role,
                "access": m.access,
                "added_at": m.added_at.isoformat(),
            }
            for m, u in rows
        ]
    }


@router.post("/{case_id}/members", status_code=201, dependencies=[require_permission(CASE_ASSIGN)])
def add_member_endpoint(
    case_id: str,
    body: MemberIn,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    case = resolve_case_or_404(db, case_id, current_user)
    return add_case_member(db, case, current_user, uuid.UUID(body.user_id), body.access)


@router.delete("/{case_id}/members/{user_id}", dependencies=[require_permission(CASE_ASSIGN)])
def remove_member_endpoint(
    case_id: str,
    user_id: str,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    case = resolve_case_or_404(db, case_id, current_user)
    uid = uuid.UUID(user_id)
    if uid == case.created_by:
        raise AppError(422, "VALIDATION_ERROR", "Cannot remove the case creator.")
    deleted = (
        db.query(CaseMember)
        .filter(CaseMember.case_id == case.id, CaseMember.user_id == uid)
        .delete()
    )
    if not deleted:
        raise AppError(404, "NOT_FOUND", "Member not found.")
    write_audit(
        db,
        action="case.member_remove",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="case",
        object_id=str(case.id),
        details={"member_id": str(uid)},
    )
    db.commit()
    return {"removed": True}


@router.get("/{case_id}/people", dependencies=[require_permission(CASE_READ)])
def list_case_people_endpoint(
    case_id: str,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    case = resolve_case_or_404(db, case_id, current_user)
    rows = (
        db.query(CasePerson, Person)
        .join(Person, Person.id == CasePerson.person_id)
        .filter(CasePerson.case_id == case.id, Person.is_deleted.is_(False))
        .order_by(CasePerson.added_at.desc())
        .all()
    )
    return {
        "items": [
            {
                "id": str(cp.id),
                "person_id": str(p.id),
                "person_code": p.person_code,
                "full_name": p.full_name,
                "status": p.status,
                "role": cp.role,
                "notes": cp.notes,
                "added_at": cp.added_at.isoformat(),
            }
            for cp, p in rows
        ]
    }


@router.post("/{case_id}/people", status_code=201, dependencies=[require_permission(CASE_WRITE)])
def add_case_person_endpoint(
    case_id: str,
    body: CasePersonIn,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    case = require_case_edit(db, case_id, current_user)
    return add_case_person(db, case, current_user, uuid.UUID(body.person_id), body.role, body.notes)


@router.delete("/{case_id}/people/{link_id}", dependencies=[require_permission(CASE_WRITE)])
def remove_case_person_endpoint(
    case_id: str,
    link_id: str,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    case = require_case_edit(db, case_id, current_user)
    deleted = (
        db.query(CasePerson)
        .filter(CasePerson.case_id == case.id, CasePerson.id == uuid.UUID(link_id))
        .delete()
    )
    if not deleted:
        raise AppError(404, "NOT_FOUND", "Case person link not found.")
    write_change_event(
        db,
        kind="case.people_changed",
        case_id=case.id,
        entity_ref=str(case.id),
        payload={"case_id": str(case.id)},
    )
    db.commit()
    return {"removed": True}


@router.get("/{case_id}/notes", dependencies=[require_permission(CASE_READ)])
def list_notes_endpoint(
    case_id: str,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    case = resolve_case_or_404(db, case_id, current_user)
    rows = (
        db.query(CaseNote, User)
        .join(User, User.id == CaseNote.author_id)
        .filter(CaseNote.case_id == case.id)
        .order_by(CaseNote.created_at.desc())
        .all()
    )
    return {
        "items": [
            {
                "id": str(n.id),
                "author_id": str(u.id),
                "author_name": u.full_name,
                "body": n.body,
                "created_at": n.created_at.isoformat(),
            }
            for n, u in rows
        ]
    }


@router.post("/{case_id}/notes", status_code=201, dependencies=[require_permission(CASE_WRITE)])
def add_note_endpoint(
    case_id: str,
    body: NoteIn,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    case = require_case_edit(db, case_id, current_user)
    return add_case_note(db, case, current_user, body.body)


@router.get("/{case_id}/activity", dependencies=[require_permission(CASE_READ)])
def list_case_activity_endpoint(
    case_id: str,
    current_user: CurrentUser,
    db: DbDep,
    limit: int = Query(50, ge=1, le=200),
) -> dict[str, Any]:
    case = resolve_case_or_404(db, case_id, current_user)
    rows = (
        db.execute(
            text("""
                SELECT id, ts, officer_id, action, outcome, details
                FROM audit_log
                WHERE object_type = 'case' AND object_id = :cid
                ORDER BY id DESC
                LIMIT :lim
                """),
            {"cid": str(case.id), "lim": limit},
        )
        .mappings()
        .fetchall()
    )
    return {
        "items": [
            {
                "id": int(r["id"]),
                "ts": r["ts"].isoformat(),
                "officer_id": r["officer_id"],
                "action": r["action"],
                "outcome": r["outcome"],
                "details": r["details"],
            }
            for r in rows
        ]
    }


class ResolvePersonIn(BaseModel):
    unresolved_key: str
    action: str  # link | create | keep_unlinked | ignore
    person_id: str | None = None
    full_name: str | None = None
    role: str = "other"


@router.get("/{case_id}/people/unresolved", dependencies=[require_permission(CASE_READ)])
def list_unresolved_people(
    case_id: str,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    case = resolve_case_or_404(db, case_id, current_user)
    mdb = get_mongo_db()
    grouped: dict[str, dict[str, Any]] = {}
    ev_names = {
        str(e.id): e.original_filename
        for e in db.query(Evidence)
        .filter(Evidence.case_id == case.id, Evidence.is_deleted.is_(False))
        .all()
    }
    for doc in mdb.extraction_results.find({"case_id": str(case.id)}):
        ev_id = str(doc.get("evidence_id"))
        for ent in doc.get("entities", []):
            if ent.get("type") == "Person" and ent.get("resolution_status") == "unresolved":
                ukey = str(ent.get("graph_key"))
                if ukey not in grouped:
                    grouped[ukey] = {
                        "unresolved_key": ukey,
                        "name": ent.get("text"),
                        "normalized": ent.get("normalized"),
                        "role_hint": ent.get("role_hint", "other"),
                        "sentence": ent.get("sentence"),
                        "evidence_id": ev_id,
                        "filename": ev_names.get(ev_id, "evidence"),
                        "suggestions": ent.get("suggestions", []),
                        "mentions": 1,
                    }
                else:
                    grouped[ukey]["mentions"] += 1
    return {"items": list(grouped.values())}


@router.post("/{case_id}/people/resolve", dependencies=[require_permission(CASE_WRITE)])
def resolve_unresolved_person(
    case_id: str,
    body: ResolvePersonIn,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    if body.action not in ("link", "create", "keep_unlinked", "ignore"):
        raise AppError(422, "VALIDATION_ERROR", "Invalid resolution action.")

    case = require_case_edit(db, case_id, current_user)
    mdb = get_mongo_db()
    ukey = body.unresolved_key

    # Find representative name/normalized from extraction_results
    rep_name = body.full_name or ukey.split(":")[-1].replace("_", " ").title()
    rep_norm = normalise_name(rep_name)

    person: Person | None = None
    if body.action == "link":
        if not body.person_id:
            raise AppError(422, "VALIDATION_ERROR", "person_id is required for link action.")
        person = db.get(Person, uuid.UUID(body.person_id))
        if person is None or person.is_deleted:
            raise AppError(404, "NOT_FOUND", "Target person not found.")
    elif body.action == "create":
        pcode = next_person_code(db)
        person = Person(
            person_code=pcode,
            full_name=rep_name,
            normalized_name=rep_norm,
            status="recorded",
            source_branch_id=case.branch_id,
            created_by=current_user.id,
        )
        db.add(person)
        db.flush()
        write_audit(
            db,
            action="person.create",
            user_id=current_user.id,
            officer_id=current_user.officer_id,
            object_type="person",
            object_id=str(person.id),
            details={"person_code": pcode, "from_case": str(case.id)},
        )

    if person is not None:
        existing_cp = (
            db.query(CasePerson)
            .filter(
                CasePerson.case_id == case.id,
                CasePerson.person_id == person.id,
                CasePerson.role == (body.role or "other"),
            )
            .first()
        )
        if existing_cp is None:
            db.add(
                CasePerson(
                    case_id=case.id,
                    person_id=person.id,
                    role=body.role or "other",
                    added_by=current_user.id,
                )
            )
        rekey_person_graph(
            ukey,
            person.person_code,
            person_id=str(person.id),
            name=person.full_name,
            status=person.status,
        )
        # Update extraction_results & store learned alias
        for doc in mdb.extraction_results.find({"case_id": str(case.id)}):
            ents = doc.get("entities", [])
            changed = False
            for ent in ents:
                if ent.get("graph_key") == ukey:
                    ent["graph_key"] = person.person_code
                    ent["person_id"] = str(person.id)
                    ent["person_status"] = person.status
                    ent["resolution_status"] = "resolved"
                    ent["matched_by"] = "manual"
                    rep_name = ent.get("text") or rep_name
                    changed = True
            if changed:
                mdb.extraction_results.update_one(
                    {"_id": doc["_id"]},
                    {"$set": {"entities": ents}},
                )
        mdb.entity_corrections.insert_one(
            {
                "case_id": str(case.id),
                "evidence_id": None,
                "text": rep_name,
                "normalized": rep_norm,
                "action": "link_person",
                "person_code": person.person_code,
                "user_id": str(current_user.id),
                "created_at": datetime.now(UTC),
            }
        )
        if rep_name:
            exists_term = (
                db.query(DictionaryTerm)
                .filter(
                    DictionaryTerm.dictionary == "aliases",
                    DictionaryTerm.term == rep_name,
                    DictionaryTerm.canonical == person.person_code,
                )
                .first()
            )
            if not exists_term:
                db.add(
                    DictionaryTerm(
                        dictionary="aliases",
                        term=rep_name,
                        canonical=person.person_code,
                        entity_type="Person",
                        source="learned",
                    )
                )

    elif body.action in ("keep_unlinked", "ignore"):
        new_status = "kept_unlinked" if body.action == "keep_unlinked" else "ignored"
        for doc in mdb.extraction_results.find({"case_id": str(case.id)}):
            ents = doc.get("entities", [])
            changed = False
            for ent in ents:
                if ent.get("graph_key") == ukey:
                    ent["resolution_status"] = new_status
                    rep_norm = ent.get("normalized") or rep_norm
                    rep_name = ent.get("text") or rep_name
                    changed = True
            if changed:
                mdb.extraction_results.update_one(
                    {"_id": doc["_id"]},
                    {"$set": {"entities": ents}},
                )
        if body.action == "ignore":
            mdb.entity_corrections.insert_one(
                {
                    "case_id": str(case.id),
                    "evidence_id": None,
                    "text": rep_name,
                    "normalized": rep_norm,
                    "action": "reject",
                    "user_id": str(current_user.id),
                    "created_at": datetime.now(UTC),
                }
            )
            from app.neo.client import get_neo4j_driver

            with get_neo4j_driver().session() as session:
                session.run(
                    "MATCH (p:Person {key: $ukey})-[l:LINK {case_id: $cid}]-() DELETE l",
                    ukey=ukey,
                    cid=str(case.id),
                )
                session.run(
                    "MATCH (:Case {case_id: $cid})-[i:INCLUDES]->(p:Person {key: $ukey}) DELETE i",
                    ukey=ukey,
                    cid=str(case.id),
                )

    write_audit(
        db,
        action="case.person_resolve",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="case",
        object_id=str(case.id),
        details={
            "unresolved_key": ukey,
            "action": body.action,
            "person_code": person.person_code if person else None,
        },
    )
    write_change_event(
        db,
        kind="case.people_changed",
        case_id=case.id,
        entity_ref=ukey,
        payload={"case_id": str(case.id), "unresolved_key": ukey, "action": body.action},
    )
    db.commit()
    return {
        "ok": True,
        "action": body.action,
        "person_code": person.person_code if person else None,
    }
