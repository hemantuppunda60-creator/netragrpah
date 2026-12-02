"""Similar cases scoring with 10-minute Redis caching (spec §11.9)."""

from __future__ import annotations

import contextlib
import hashlib
import json
import math
from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.scoping import visible_cases_query
from app.core.settings_store import get_setting
from app.db.models.cases import Case
from app.neo.client import get_neo4j_driver

_ELIGIBLE_SIMILAR_TYPES = ("Person", "Phone", "Vehicle", "BankAccount", "Email")


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 0.0
    return len(a & b) / len(a | b)


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    )
    return 2 * r * math.asin(math.sqrt(a))


def find_similar_cases(db: Session, case: Case, user: Any) -> list[dict[str, Any]]:
    """Return top similar visible cases scored by §11.9 formula."""
    top_n = int(get_setting("similar.top_n", default=10, db=db) or 10)
    min_score = float(get_setting("similar.min_score", default=0.20, db=db) or 0.20)

    visible_cases = [c for c in db.scalars(visible_cases_query(db, user)).all() if c.id != case.id]
    if not visible_cases:
        return []

    scope_hash = hashlib.sha256(f"{user.id}:{user.role}:{user.branch_id}".encode()).hexdigest()[:12]
    cache_key = f"similar:{case.id}:{case.graph_version}:{scope_hash}"
    try:
        import redis

        r = redis.from_url(get_settings().REDIS_URL, decode_responses=True)
        cached = r.get(cache_key)
        if cached:
            return json.loads(cached)
    except Exception:
        r = None

    case_ids = [str(case.id)] + [str(c.id) for c in visible_cases]
    entities_by_case: dict[str, set[str]] = {cid: set() for cid in case_ids}

    driver = get_neo4j_driver()
    with driver.session() as session:
        res = session.run(
            """
            MATCH (c:Case)-[:INCLUDES]->(e)
            WHERE c.case_id IN $cids AND labels(e)[0] IN $etypes
              AND (NOT e:Person OR coalesce(e.resolved, false) = true)
            RETURN c.case_id AS cid, e.key AS key
            """,
            cids=case_ids,
            etypes=list(_ELIGIBLE_SIMILAR_TYPES),
        )
        for rec in res:
            entities_by_case.setdefault(rec["cid"], set()).add(rec["key"])

    src_ents = entities_by_case.get(str(case.id), set())
    src_tags = set(case.mo_tags or [])

    scored: list[dict[str, Any]] = []
    for cand in visible_cases:
        cand_ents = entities_by_case.get(str(cand.id), set())
        shared_ents = sorted(src_ents & cand_ents)
        same_cat = bool(case.category and cand.category == case.category)
        if not shared_ents and not same_cat:
            continue

        cand_tags = set(cand.mo_tags or [])
        shared_tags = sorted(src_tags & cand_tags)

        geo_term = 0.0
        if (
            case.lat is not None
            and case.lng is not None
            and cand.lat is not None
            and cand.lng is not None
        ):
            dkm = _haversine_km(float(case.lat), float(case.lng), float(cand.lat), float(cand.lng))
            geo_term = 0.15 * math.exp(-dkm / 5.0)

        score = (
            0.50 * _jaccard(src_ents, cand_ents)
            + 0.20 * _jaccard(src_tags, cand_tags)
            + (0.15 if same_cat else 0.0)
            + geo_term
        )
        score = round(score, 3)
        if score < min_score:
            continue

        scored.append(
            {
                "case": {
                    "id": str(cand.id),
                    "case_code": cand.case_code,
                    "title": cand.title,
                    "category": cand.category,
                    "status": cand.status,
                },
                "score": score,
                "shared": {
                    "entities": shared_ents,
                    "mo_tags": shared_tags,
                    "category": case.category if same_cat else None,
                },
            }
        )

    scored.sort(key=lambda x: -x["score"])
    out = scored[:top_n]
    if r is not None:
        with contextlib.suppress(Exception):
            r.set(cache_key, json.dumps(out), ex=600)
    return out
