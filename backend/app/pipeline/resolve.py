"""Entity resolution during ingestion (spec §10.7)."""

from __future__ import annotations

import re
import uuid
from typing import Any

from rapidfuzz import fuzz
from sqlalchemy.orm import Session

from app.core.settings_store import get_setting
from app.db.models.cases import CasePerson
from app.db.models.registry import Identifier, Person
from app.services.dedupe_service import name_score

_IDENT_KIND_MAP = {
    "Phone": "phone",
    "Vehicle": "vehicle",
    "BankAccount": "bank_account",
    "Email": "email",
}


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (s or "").lower()).strip("_") or "unknown"


def _identifier_node_key(etype: str, norm_val: str) -> str:
    if etype == "BankAccount" and "@" in norm_val:
        return f"upi:{norm_val}"
    return norm_val


def _entity_node_key(case_id: uuid.UUID, etype: str, norm_val: str) -> str:
    if etype in _IDENT_KIND_MAP:
        return _identifier_node_key(etype, norm_val)
    if etype == "Location":
        return f"loc:{_slug(norm_val)}"
    if etype == "Organization":
        return f"org:{_slug(norm_val)}"
    return f"U:{case_id}:{_slug(norm_val)}"


def resolve_entities(
    db: Session,
    *,
    case_id: uuid.UUID,
    entities: list[dict[str, Any]],
    relations: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Resolve extracted entities against registry identifiers & persons (§10.7).

    Returns (updated_entities, registry_links).
    """
    cand_threshold = float(get_setting("dedupe.candidate_threshold", default=0.72, db=db) or 0.72)

    ent_by_id = {e["id"]: e for e in entities}
    registry_links: list[dict[str, Any]] = []
    ident_owners_by_ent_id: dict[str, list[Person]] = {}

    # 1) Resolve identifier entities globally and fetch registry owners
    for ent in entities:
        etype = ent["type"]
        if etype == "Amount":
            ent["graph_label"] = None
            ent["graph_key"] = None
            ent["resolution_status"] = "ignored"
            continue

        if etype in _IDENT_KIND_MAP:
            kind = _IDENT_KIND_MAP[etype]
            norm_val = ent["normalized"]
            gkey = _identifier_node_key(etype, norm_val)
            ent["graph_label"] = etype
            ent["graph_key"] = gkey
            ent["resolution_status"] = "identifier"

            rows = (
                db.query(Person)
                .join(Identifier, Identifier.person_id == Person.id)
                .filter(
                    Identifier.kind == kind,
                    Identifier.normalized_value == norm_val,
                    Identifier.is_active.is_(True),
                    Person.is_deleted.is_(False),
                    Person.merged_into_id.is_(None),
                )
                .all()
            )
            ident_owners_by_ent_id[ent["id"]] = rows
            rel_type = "uses" if etype == "Phone" else "owns"
            for owner in rows:
                registry_links.append(
                    {
                        "person_key": owner.person_code,
                        "person_id": str(owner.id),
                        "person_name": owner.full_name,
                        "person_status": owner.status,
                        "ident_label": etype,
                        "ident_key": gkey,
                        "ident_name": ent["text"],
                        "rel_type": rel_type,
                        "matched_by": kind,
                    }
                )
        elif etype in ("Location", "Organization"):
            ent["graph_label"] = etype
            ent["graph_key"] = _entity_node_key(case_id, etype, ent["normalized"])
            ent["resolution_status"] = "resolved"

    # Build map of attached identifier entities per Person mention from extracted relations
    attached_idents_for_person: dict[str, list[str]] = {}
    for rel in relations:
        s_ent = ent_by_id.get(rel["subject_id"])
        o_ent = ent_by_id.get(rel["object_id"])
        if not s_ent or not o_ent:
            continue
        if s_ent["type"] == "Person" and o_ent["type"] in _IDENT_KIND_MAP:
            attached_idents_for_person.setdefault(s_ent["id"], []).append(o_ent["id"])
        elif o_ent["type"] == "Person" and s_ent["type"] in _IDENT_KIND_MAP:
            attached_idents_for_person.setdefault(o_ent["id"], []).append(s_ent["id"])

    # 2) Group Person mentions by normalized name (token_sort_ratio >= 92, non-single-token)
    person_ents = [e for e in entities if e["type"] == "Person"]
    groups: list[list[dict[str, Any]]] = []
    for pent in person_ents:
        pnorm = pent["normalized"]
        placed = False
        for grp in groups:
            gnorm = grp[0]["normalized"]
            if pnorm == gnorm:
                grp.append(pent)
                placed = True
                break
            if (
                len(pnorm.split()) > 1
                and len(gnorm.split()) > 1
                and fuzz.token_sort_ratio(pnorm, gnorm) >= 92
            ):
                grp.append(pent)
                placed = True
                break
        if not placed:
            groups.append([pent])

    active_persons = (
        db.query(Person).filter(Person.is_deleted.is_(False), Person.merged_into_id.is_(None)).all()
    )

    # 3) Resolve each Person group
    for grp in groups:
        rep = grp[0]
        linked_person: Person | None = None
        matched_by: str | None = None

        # (b) Explicit correction or alias dictionary canonical person_code
        forced_code = next(
            (
                e.get("linked_person_code") or e.get("canonical_code")
                for e in grp
                if e.get("linked_person_code") or e.get("canonical_code")
            ),
            None,
        )
        if forced_code:
            linked_person = (
                db.query(Person)
                .filter(Person.person_code == forced_code, Person.is_deleted.is_(False))
                .first()
            )
            matched_by = "correction"

        # (a) Attached identifier belongs to exactly one registry person AND name_score >= 0.80
        if linked_person is None:
            candidate_owners: dict[uuid.UUID, tuple[Person, str]] = {}
            for e in grp:
                for iid in attached_idents_for_person.get(e["id"], []):
                    owners = ident_owners_by_ent_id.get(iid, [])
                    if len(owners) == 1:
                        own = owners[0]
                        ns = name_score(e["normalized"], own.normalized_name)
                        if ns >= 0.80:
                            candidate_owners[own.id] = (own, ent_by_id[iid]["type"].lower())
            if len(candidate_owners) == 1:
                linked_person, ikind = next(iter(candidate_owners.values()))
                matched_by = f"Matched by {ikind}"

        if linked_person is not None:
            for e in grp:
                e["graph_label"] = "Person"
                e["graph_key"] = linked_person.person_code
                e["person_id"] = str(linked_person.id)
                e["person_status"] = linked_person.status
                e["resolution_status"] = "resolved"
                e["matched_by"] = matched_by
                e["suggestions"] = []

            role_hint = next(
                (
                    e.get("role_hint")
                    for e in grp
                    if e.get("role_hint") and e.get("role_hint") != "other"
                ),
                "other",
            )
            existing_cp = (
                db.query(CasePerson)
                .filter(
                    CasePerson.case_id == case_id,
                    CasePerson.person_id == linked_person.id,
                    CasePerson.role == role_hint,
                )
                .first()
            )
            if existing_cp is None:
                db.add(
                    CasePerson(
                        case_id=case_id,
                        person_id=linked_person.id,
                        role=role_hint,
                        notes=matched_by,
                    )
                )
        else:
            # Compute top 3 registry suggestions >= cand_threshold
            scored: list[dict[str, Any]] = []
            for p in active_persons:
                sc = name_score(rep["normalized"], p.normalized_name)
                if sc >= cand_threshold:
                    scored.append(
                        {
                            "person_id": str(p.id),
                            "person_code": p.person_code,
                            "full_name": p.full_name,
                            "status": p.status,
                            "score": round(sc, 3),
                            "signals": ["name_similarity"],
                        }
                    )
            scored.sort(key=lambda s: -s["score"])
            top3 = scored[:3]
            ukey = f"U:{case_id}:{_slug(rep['normalized'])}"
            for e in grp:
                e["graph_label"] = "Person"
                e["graph_key"] = ukey
                e["person_id"] = None
                e["person_status"] = None
                e["resolution_status"] = "unresolved"
                e["matched_by"] = None
                e["suggestions"] = top3

    return entities, registry_links
