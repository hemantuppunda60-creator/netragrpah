"""Idempotent Neo4j graph loader and re-keying helpers (spec §7.2 & §10.8)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.option_store import get_options
from app.db.models.cases import Case, CasePerson
from app.db.models.registry import Person
from app.neo.client import ensure_constraints, get_neo4j_driver

ALLOWED_LABELS = frozenset(
    {"Person", "Phone", "Vehicle", "BankAccount", "Email", "Location", "Organization"}
)

_ROLE_TO_CASE_REL = {
    "accused": "accused_in",
    "suspect": "suspect_in",
    "witness": "witness_in",
    "complainant": "complainant_in",
    "victim": "victim_in",
}


def _iso(dt: Any) -> str | None:
    if dt is None:
        return None
    if isinstance(dt, datetime):
        return dt.isoformat()
    return str(dt)


def load_evidence_graph(
    db: Session,
    *,
    case: Case,
    evidence_id: uuid.UUID,
    entities: list[dict[str, Any]],
    relations: list[dict[str, Any]],
    structured_edges: list[dict[str, Any]],
    registry_links: list[dict[str, Any]],
) -> dict[str, int]:
    """Load extracted entities, links, registry links, and role links into Neo4j (§10.8)."""
    ensure_constraints()
    driver = get_neo4j_driver()
    case_id_str = str(case.id)
    ev_id_str = str(evidence_id)

    rel_meta = {o["value"]: o.get("meta", {}) for o in get_options("relationship_type", db=db)}

    # Group entity nodes by allow-listed label
    nodes_by_label: dict[str, dict[str, dict[str, Any]]] = {}
    for e in entities:
        lbl = e.get("graph_label")
        key = e.get("graph_key")
        if not lbl or not key or lbl not in ALLOWED_LABELS:
            continue
        nodes_by_label.setdefault(lbl, {})[key] = {
            "key": key,
            "name": e["text"],
            "resolved": e.get("resolution_status") != "unresolved",
            "person_id": e.get("person_id"),
            "status": e.get("person_status"),
        }

    # Include structured endpoints & registry owners
    for se in structured_edges:
        for side in ("src", "dst"):
            lbl = se[f"{side}_label"]
            key = se[f"{side}_key"]
            if lbl in ALLOWED_LABELS:
                nodes_by_label.setdefault(lbl, {}).setdefault(
                    key,
                    {
                        "key": key,
                        "name": se[f"{side}_name"],
                        "resolved": True,
                        "person_id": None,
                        "status": None,
                    },
                )

    for rl in registry_links:
        nodes_by_label.setdefault("Person", {})[rl["person_key"]] = {
            "key": rl["person_key"],
            "name": rl["person_name"],
            "resolved": True,
            "person_id": rl["person_id"],
            "status": rl["person_status"],
        }
        nodes_by_label.setdefault(rl["ident_label"], {}).setdefault(
            rl["ident_key"],
            {
                "key": rl["ident_key"],
                "name": rl["ident_name"],
                "resolved": True,
                "person_id": None,
                "status": None,
            },
        )

    ent_by_id = {e["id"]: e for e in entities}
    links_by_type: dict[str, list[dict[str, Any]]] = {}

    for r in relations:
        s = ent_by_id.get(r["subject_id"])
        o = ent_by_id.get(r["object_id"])
        if not s or not o or not s.get("graph_key") or not o.get("graph_key"):
            continue
        rtype = r["predicate"]
        directed = bool(rel_meta.get(rtype, {}).get("directed", True))
        links_by_type.setdefault(rtype, []).append(
            {
                "id": str(uuid.uuid4()),
                "a_label": s["graph_label"],
                "a_key": s["graph_key"],
                "b_label": o["graph_label"],
                "b_key": o["graph_key"],
                "pair": f"{s['graph_key']}->{o['graph_key']}",
                "origin": "document",
                "directed": directed,
                "ts": None,
                "first_ts": None,
                "last_ts": None,
                "weight": 1,
                "amount_sum": r.get("amount_sum"),
                "confidence": float(r.get("confidence", 0.7)),
                "source_ref": r.get("source_ref", f"page {r.get('page', 1)}"),
            }
        )

    for se in structured_edges:
        rtype = se["rel_type"]
        links_by_type.setdefault(rtype, []).append(
            {
                "id": str(uuid.uuid4()),
                "a_label": se["src_label"],
                "a_key": se["src_key"],
                "b_label": se["dst_label"],
                "b_key": se["dst_key"],
                "pair": f"{se['src_key']}->{se['dst_key']}",
                "origin": se["origin"],
                "directed": se["directed"],
                "ts": _iso(se["last_ts"]),
                "first_ts": _iso(se["first_ts"]),
                "last_ts": _iso(se["last_ts"]),
                "weight": int(se["weight"]),
                "amount_sum": se["amount_sum"],
                "confidence": float(se["confidence"]),
                "source_ref": se["source_ref"],
            }
        )

    for rl in registry_links:
        rtype = rl["rel_type"]
        links_by_type.setdefault(rtype, []).append(
            {
                "id": str(uuid.uuid4()),
                "a_label": "Person",
                "a_key": rl["person_key"],
                "b_label": rl["ident_label"],
                "b_key": rl["ident_key"],
                "pair": f"{rl['person_key']}->{rl['ident_key']}",
                "origin": "registry",
                "directed": True,
                "ts": None,
                "first_ts": None,
                "last_ts": None,
                "weight": 1,
                "amount_sum": None,
                "confidence": 1.0,
                "source_ref": f"registry:{rl['matched_by']}",
            }
        )

    # Role links from Person entities / case_people to Case node (§10.8 step 5)
    role_rows: list[dict[str, Any]] = []
    for e in entities:
        if e.get("graph_label") == "Person" and e.get("graph_key"):
            hint = e.get("role_hint", "other")
            if hint in _ROLE_TO_CASE_REL:
                role_rows.append(
                    {
                        "person_key": e["graph_key"],
                        "rel_type": _ROLE_TO_CASE_REL[hint],
                        "id": str(uuid.uuid4()),
                        "source_ref": f"page {e.get('page', 1)}",
                    }
                )
    cp_rows = (
        db.query(CasePerson, Person)
        .join(Person, Person.id == CasePerson.person_id)
        .filter(CasePerson.case_id == case.id, Person.is_deleted.is_(False))
        .all()
    )
    for cp, p in cp_rows:
        if cp.role in _ROLE_TO_CASE_REL:
            role_rows.append(
                {
                    "person_key": p.person_code,
                    "rel_type": _ROLE_TO_CASE_REL[cp.role],
                    "id": str(uuid.uuid4()),
                    "source_ref": "case_people",
                }
            )

    def _tx_work(tx: Any) -> None:
        # Step 1: Upsert Case node
        tx.run(
            """
            MERGE (c:Case {case_id: $case_id})
            SET c.branch_id = $branch_id,
                c.sharing_level = $sharing_level,
                c.status = $status,
                c.code = $code
            """,
            case_id=case_id_str,
            branch_id=str(case.branch_id),
            sharing_level=case.sharing_level,
            status=case.status,
            code=case.case_code,
        )

        # Remove prior links from this evidence (idempotent reprocess)
        tx.run("MATCH ()-[l:LINK {evidence_id: $eid}]->() DELETE l", eid=ev_id_str)

        # Step 2: UNWIND entities by label + INCLUDES
        for lbl, node_map in nodes_by_label.items():
            if lbl not in ALLOWED_LABELS or not node_map:
                continue
            rows = list(node_map.values())
            if lbl == "Person":
                tx.run(
                    """
                    UNWIND $rows AS row
                    MERGE (e:Person {key: row.key})
                      ON CREATE SET e.name = row.name, e.created_at = datetime()
                    SET e.resolved = row.resolved,
                        e.person_id = COALESCE(row.person_id, e.person_id),
                        e.status = COALESCE(row.status, e.status)
                    WITH e, row
                    MATCH (c:Case {case_id: $case_id})
                    MERGE (c)-[i:INCLUDES]->(e)
                      ON CREATE SET i.first_seen = datetime(), i.mentions = 0, i.evidence_ids = [], i.attention = 0.0, i.degree = 0, i.community = -1
                    SET i.last_seen = datetime(),
                        i.mentions = i.mentions + 1,
                        i.evidence_ids = CASE WHEN $eid IN i.evidence_ids THEN i.evidence_ids ELSE i.evidence_ids + $eid END
                    """,
                    rows=rows,
                    case_id=case_id_str,
                    eid=ev_id_str,
                )
            else:
                tx.run(
                    f"""
                    UNWIND $rows AS row
                    MERGE (e:{lbl} {{key: row.key}})
                      ON CREATE SET e.name = row.name, e.created_at = datetime()
                    WITH e, row
                    MATCH (c:Case {{case_id: $case_id}})
                    MERGE (c)-[i:INCLUDES]->(e)
                      ON CREATE SET i.first_seen = datetime(), i.mentions = 0, i.evidence_ids = [], i.attention = 0.0, i.degree = 0, i.community = -1
                    SET i.last_seen = datetime(),
                        i.mentions = i.mentions + 1,
                        i.evidence_ids = CASE WHEN $eid IN i.evidence_ids THEN i.evidence_ids ELSE i.evidence_ids + $eid END
                    """,
                    rows=rows,
                    case_id=case_id_str,
                    eid=ev_id_str,
                )

        # Step 3 & 4: UNWIND LINK edges per rel_type
        for rtype, rrows in links_by_type.items():
            if not rrows:
                continue
            tx.run(
                """
                UNWIND $rows AS row
                MATCH (a {key: row.a_key}), (b {key: row.b_key})
                WHERE row.a_label IN labels(a) AND row.b_label IN labels(b)
                MERGE (a)-[l:LINK {case_id: $case_id, rel_type: $rel_type, evidence_id: $eid, pair: row.pair}]->(b)
                  ON CREATE SET l.id = row.id, l.verified = true, l.origin = row.origin, l.created_at = datetime()
                SET l.directed = row.directed,
                    l.ts = row.ts,
                    l.first_ts = row.first_ts,
                    l.last_ts = row.last_ts,
                    l.weight = row.weight,
                    l.amount_sum = row.amount_sum,
                    l.confidence = row.confidence,
                    l.source_ref = row.source_ref
                """,
                rows=rrows,
                case_id=case_id_str,
                rel_type=rtype,
                eid=ev_id_str,
            )

        # Step 5: Role links Person -> Case
        if role_rows:
            tx.run(
                """
                UNWIND $rows AS row
                MATCH (p:Person {key: row.person_key}), (c:Case {case_id: $case_id})
                MERGE (p)-[l:LINK {case_id: $case_id, rel_type: row.rel_type, evidence_id: $eid, pair: row.person_key + '->' + $case_id}]->(c)
                  ON CREATE SET l.id = row.id, l.verified = true, l.origin = 'document', l.created_at = datetime()
                SET l.directed = true, l.weight = 1, l.confidence = 0.8, l.source_ref = row.source_ref
                """,
                rows=role_rows,
                case_id=case_id_str,
                eid=ev_id_str,
            )

    with driver.session() as session:
        session.execute_write(_tx_work)

    total_nodes = sum(len(v) for v in nodes_by_label.values())
    total_links = sum(len(v) for v in links_by_type.values())
    return {"nodes": total_nodes, "links": total_links}


def remove_evidence_links(evidence_id: str) -> None:
    """Remove all Neo4j links contributed by one evidence file (§7.2 pattern 5)."""
    driver = get_neo4j_driver()

    def _tx(tx: Any) -> None:
        tx.run("MATCH ()-[l:LINK {evidence_id: $eid}]->() DELETE l", eid=evidence_id)
        tx.run(
            """
            MATCH (c:Case)-[i:INCLUDES]->(e)
            WHERE $eid IN i.evidence_ids
            SET i.evidence_ids = [x IN i.evidence_ids WHERE x <> $eid]
            WITH c, i, e
            WHERE size(i.evidence_ids) = 0 AND NOT (e)-[:LINK {case_id: c.case_id}]-()
            DELETE i
            """,
            eid=evidence_id,
        )

    with driver.session() as session:
        session.execute_write(_tx)


def rekey_person_graph(
    old_key: str,
    new_key: str,
    *,
    person_id: str,
    name: str,
    status: str,
) -> None:
    """Move all LINK and INCLUDES from an unresolved/merged Person node to the surviving node (§7.2)."""
    if old_key == new_key:
        return
    driver = get_neo4j_driver()

    def _tx(tx: Any) -> None:
        tx.run(
            """
            MERGE (target:Person {key: $new_key})
              ON CREATE SET target.name = $name, target.created_at = datetime()
            SET target.resolved = true, target.person_id = $pid, target.status = $status
            """,
            new_key=new_key,
            name=name,
            pid=person_id,
            status=status,
        )
        tx.run(
            """
            MATCH (c:Case)-[old_i:INCLUDES]->(old:Person {key: $old_key})
            MATCH (target:Person {key: $new_key})
            MERGE (c)-[new_i:INCLUDES]->(target)
              ON CREATE SET new_i.first_seen = old_i.first_seen, new_i.mentions = 0, new_i.evidence_ids = [], new_i.attention = 0.0, new_i.degree = 0, new_i.community = -1
            SET new_i.last_seen = datetime(),
                new_i.mentions = new_i.mentions + coalesce(old_i.mentions, 1),
                new_i.evidence_ids = [x IN (coalesce(new_i.evidence_ids, []) + coalesce(old_i.evidence_ids, [])) WHERE x IS NOT NULL]
            DELETE old_i
            """,
            old_key=old_key,
            new_key=new_key,
        )
        tx.run(
            """
            MATCH (old:Person {key: $old_key})-[l:LINK]->(b)
            MATCH (target:Person {key: $new_key})
            MERGE (target)-[nl:LINK {case_id: l.case_id, rel_type: l.rel_type, evidence_id: l.evidence_id, pair: $new_key + '->' + coalesce(b.key, b.case_id)}]->(b)
              ON CREATE SET nl.id = l.id, nl.verified = l.verified, nl.origin = l.origin, nl.created_at = l.created_at
            SET nl.directed = l.directed, nl.weight = l.weight, nl.amount_sum = l.amount_sum, nl.confidence = l.confidence, nl.source_ref = l.source_ref
            DELETE l
            """,
            old_key=old_key,
            new_key=new_key,
        )
        tx.run(
            """
            MATCH (a)-[l:LINK]->(old:Person {key: $old_key})
            MATCH (target:Person {key: $new_key})
            MERGE (a)-[nl:LINK {case_id: l.case_id, rel_type: l.rel_type, evidence_id: l.evidence_id, pair: coalesce(a.key, a.case_id) + '->' + $new_key}]->(target)
              ON CREATE SET nl.id = l.id, nl.verified = l.verified, nl.origin = l.origin, nl.created_at = l.created_at
            SET nl.directed = l.directed, nl.weight = l.weight, nl.amount_sum = l.amount_sum, nl.confidence = l.confidence, nl.source_ref = l.source_ref
            DELETE l
            """,
            old_key=old_key,
            new_key=new_key,
        )
        tx.run("MATCH (old:Person {key: $old_key}) DETACH DELETE old", old_key=old_key)

    with driver.session() as session:
        session.execute_write(_tx)
