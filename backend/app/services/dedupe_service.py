"""Duplicate person detection and scoring (spec §11.2)."""

from __future__ import annotations

import json
import uuid
from datetime import date
from typing import Any

import jellyfish
from rapidfuzz import fuzz
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.normalise import mask_value, normalise_identifier, normalise_name
from app.core.settings_store import get_setting


def _initials_match(a: str, b: str) -> bool:
    """Return True if one name uses an initial matching the other's token ('r kumar' vs 'ramesh kumar')."""
    ta = a.split()
    tb = b.split()
    if len(ta) < 2 or len(ta) != len(tb):
        return False
    has_full = False
    for wa, wb in zip(ta, tb, strict=False):
        if wa == wb and len(wa) > 1:
            has_full = True
        elif (len(wa) == 1 or len(wb) == 1) and wa[0] == wb[0]:
            continue
        else:
            return False
    return has_full


def _phonetic_equal(a: str, b: str) -> bool:
    """Return True if sorted token metaphone codes match."""
    ta = sorted(jellyfish.metaphone(w) for w in a.split() if w)
    tb = sorted(jellyfish.metaphone(w) for w in b.split() if w)
    return bool(ta) and ta == tb


def name_score(
    name_a: str,
    name_b: str,
    aliases_a: list[str] | tuple[str, ...] = (),
    aliases_b: list[str] | tuple[str, ...] = (),
) -> float:
    """Compute name similarity in [0, 1] trying all alias pairs (spec §11.2)."""
    pool_a = [normalise_name(name_a), *(normalise_name(x) for x in aliases_a if x)]
    pool_b = [normalise_name(name_b), *(normalise_name(x) for x in aliases_b if x)]

    best = 0.0
    for a in pool_a:
        for b in pool_b:
            if not a or not b:
                continue
            s1 = fuzz.token_sort_ratio(a, b) / 100.0
            s2 = (fuzz.token_set_ratio(a, b) / 100.0) * 0.95
            s3 = 0.85 if _initials_match(a, b) else 0.0
            s4 = 0.80 if _phonetic_equal(a, b) else 0.0
            best = max(best, s1, s2, s3, s4)
    return round(best, 4)


def dob_score(x: date | None, y: date | None) -> float | None:
    """Compute DOB similarity, or None if either is missing."""
    if x is None or y is None:
        return None
    if x == y:
        return 1.0
    if x.year == y.year and (x.day, x.month) == (y.month, y.day):
        return 0.7
    if abs(x.year - y.year) <= 1:
        return 0.3
    return 0.0


def score_person_pair(
    p1: dict[str, Any],
    p2: dict[str, Any],
    weights: dict[str, float] | None = None,
) -> tuple[float, list[dict[str, Any]]]:
    """Score two person dicts per §11.2. Returns (score, reasons)."""
    w = weights or {
        "name": 0.45,
        "dob": 0.20,
        "identifier": 0.25,
        "address": 0.10,
    }

    s_name = name_score(
        p1["full_name"],
        p2["full_name"],
        p1.get("aliases") or (),
        p2.get("aliases") or (),
    )
    s_dob = dob_score(p1.get("date_of_birth"), p2.get("date_of_birth"))

    idents_1: set[tuple[str, str]] = set(p1.get("norm_identifiers") or ())
    idents_2: set[tuple[str, str]] = set(p2.get("norm_identifiers") or ())
    shared_idents = idents_1 & idents_2
    s_ident: float | None = None
    if idents_1 and idents_2:
        s_ident = 1.0 if shared_idents else 0.0

    addr_1 = (p1.get("address_text") or "").strip().lower()
    addr_2 = (p2.get("address_text") or "").strip().lower()
    s_addr: float | None = None
    if addr_1 and addr_2:
        s_addr = round(fuzz.token_set_ratio(addr_1, addr_2) / 100.0, 4)

    components: list[tuple[str, float, float]] = [
        ("name", w["name"], s_name),
    ]
    reasons: list[dict[str, Any]] = [{"kind": "name_similarity", "value": round(s_name, 3)}]

    if s_dob is not None:
        components.append(("dob", w["dob"], s_dob))
        reasons.append({"kind": "dob_similarity", "value": round(s_dob, 3)})
    if s_ident is not None:
        components.append(("identifier", w["identifier"], s_ident))
        if shared_idents:
            for kind, val in sorted(shared_idents):
                reasons.append({"kind": f"shared_{kind}", "value": mask_value(val)})
    if s_addr is not None:
        components.append(("address", w["address"], s_addr))
        reasons.append({"kind": "address_similarity", "value": round(s_addr, 3)})

    if len(components) < 2 or not (s_name >= 0.6 or s_ident == 1.0):
        return 0.0, []

    total_w = sum(cw for _, cw, _ in components)
    if total_w <= 0:
        return 0.0, []

    final = sum(cw * cs for _, cw, cs in components) / total_w
    if s_dob == 0.0:
        final *= 0.5

    return round(final, 3), reasons


def _load_weights(db: Session) -> dict[str, float]:
    return {
        "name": float(get_setting("dedupe.weight_name", 0.45, db)),
        "dob": float(get_setting("dedupe.weight_dob", 0.20, db)),
        "identifier": float(get_setting("dedupe.weight_identifier", 0.25, db)),
        "address": float(get_setting("dedupe.weight_address", 0.10, db)),
    }


def _load_person_payload(db: Session, person_id: uuid.UUID) -> dict[str, Any] | None:
    p = (
        db.execute(
            text("""
                SELECT id, person_code, full_name, normalized_name, aliases,
                       date_of_birth, address_text, source_branch_id
                FROM persons
                WHERE id = :pid AND NOT is_deleted AND merged_into_id IS NULL
                """),
            {"pid": str(person_id)},
        )
        .mappings()
        .fetchone()
    )
    if p is None:
        return None
    idents = db.execute(
        text(
            "SELECT kind, normalized_value FROM identifiers WHERE person_id = :pid AND is_active = true"
        ),
        {"pid": str(person_id)},
    ).fetchall()
    return dict(p) | {"norm_identifiers": [(r[0], r[1]) for r in idents]}


def find_candidate_matches(
    db: Session,
    *,
    full_name: str,
    aliases: list[str] = (),
    date_of_birth: date | None = None,
    address_text: str | None = None,
    identifiers: list[dict[str, str]] = (),
    exclude_person_id: uuid.UUID | None = None,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Find top matching persons in the registry for a draft or existing person."""
    norm_name = normalise_name(full_name)
    norm_idents = [
        (i["kind"], normalise_identifier(i["kind"], i["value"]))
        for i in identifiers
        if i.get("kind") and i.get("value")
    ]

    candidate_ids: set[uuid.UUID] = set()

    if norm_name:
        trgm_rows = db.execute(
            text("""
                SELECT id FROM persons
                WHERE NOT is_deleted AND merged_into_id IS NULL
                  AND similarity(normalized_name, :nname) > 0.35
                ORDER BY similarity(normalized_name, :nname) DESC
                LIMIT 20
                """),
            {"nname": norm_name},
        ).fetchall()
        candidate_ids.update(r[0] for r in trgm_rows)

    for kind, nval in norm_idents:
        ident_rows = db.execute(
            text("""
                SELECT DISTINCT p.id
                FROM identifiers i
                JOIN persons p ON p.id = i.person_id
                WHERE i.kind = :kind AND i.normalized_value = :nval
                  AND i.is_active = true
                  AND NOT p.is_deleted AND p.merged_into_id IS NULL
                """),
            {"kind": kind, "nval": nval},
        ).fetchall()
        candidate_ids.update(r[0] for r in ident_rows)

    if exclude_person_id:
        candidate_ids.discard(exclude_person_id)

    if not candidate_ids:
        return []

    weights = _load_weights(db)
    threshold = float(get_setting("dedupe.candidate_threshold", 0.75, db))

    draft = {
        "full_name": full_name,
        "aliases": list(aliases),
        "date_of_birth": date_of_birth,
        "address_text": address_text,
        "norm_identifiers": norm_idents,
    }

    matches: list[dict[str, Any]] = []
    for cid in candidate_ids:
        other = _load_person_payload(db, cid)
        if not other:
            continue
        score, reasons = score_person_pair(draft, other, weights)
        if score >= threshold:
            matches.append(
                {
                    "person": {
                        "id": str(other["id"]),
                        "person_code": other["person_code"],
                        "full_name": other["full_name"],
                    },
                    "score": score,
                    "reasons": reasons,
                }
            )

    matches.sort(key=lambda m: m["score"], reverse=True)
    return matches[:limit]


def upsert_duplicates_for_person(db: Session, person_id: uuid.UUID) -> int:
    """Compute and upsert duplicate_candidates rows for a single person."""
    person = _load_person_payload(db, person_id)
    if not person:
        return 0

    norm_name = person["normalized_name"]
    candidate_ids: set[uuid.UUID] = set()

    if norm_name:
        rows = db.execute(
            text("""
                SELECT id FROM persons
                WHERE NOT is_deleted AND merged_into_id IS NULL AND id <> :pid
                  AND similarity(normalized_name, :nname) > 0.35
                LIMIT 20
                """),
            {"pid": str(person_id), "nname": norm_name},
        ).fetchall()
        candidate_ids.update(r[0] for r in rows)

    for kind, nval in person["norm_identifiers"]:
        rows = db.execute(
            text("""
                SELECT DISTINCT p.id
                FROM identifiers i
                JOIN persons p ON p.id = i.person_id
                WHERE i.kind = :kind AND i.normalized_value = :nval
                  AND i.is_active = true AND p.id <> :pid
                  AND NOT p.is_deleted AND p.merged_into_id IS NULL
                """),
            {"kind": kind, "nval": nval, "pid": str(person_id)},
        ).fetchall()
        candidate_ids.update(r[0] for r in rows)

    weights = _load_weights(db)
    threshold = float(get_setting("dedupe.candidate_threshold", 0.75, db))

    upserted = 0
    for cid in candidate_ids:
        other = _load_person_payload(db, cid)
        if not other:
            continue
        score, reasons = score_person_pair(person, other, weights)
        if score < threshold:
            continue

        pa, pb = (person_id, cid) if str(person_id) < str(cid) else (cid, person_id)
        existing = (
            db.execute(
                text(
                    "SELECT id, state FROM duplicate_candidates WHERE person_a = :a AND person_b = :b"
                ),
                {"a": str(pa), "b": str(pb)},
            )
            .mappings()
            .fetchone()
        )
        if existing and existing["state"] in ("merged", "rejected"):
            continue

        db.execute(
            text("""
                INSERT INTO duplicate_candidates (id, person_a, person_b, score, reasons, state)
                VALUES (:id, :a, :b, :score, :reasons, 'pending')
                ON CONFLICT (person_a, person_b)
                DO UPDATE SET score = EXCLUDED.score, reasons = EXCLUDED.reasons
                """),
            {
                "id": str(uuid.uuid4()),
                "a": str(pa),
                "b": str(pb),
                "score": score,
                "reasons": json.dumps(reasons),
            },
        )
        upserted += 1

    return upserted
