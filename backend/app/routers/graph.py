"""Graph read, dossier, expand, shortest-path, and analysis endpoints (spec §9.8)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query

from app.core.audit import write_audit
from app.core.errors import AppError
from app.core.permissions import (
    ANALYSIS_RUN,
    ANALYSIS_VIEW_ADVANCED,
    CASE_READ,
    FLAGS_REVIEW,
    GRAPH_VIEW,
    SIMILAR_VIEW,
)
from app.core.scoping import (
    apply_person_masking,
    can_view_case,
    can_view_sensitive_person,
)
from app.core.settings_store import get_setting
from app.db.models.analysis import AnalysisFlag, AnalysisRun, LinkPrediction
from app.db.models.cases import Case, Evidence
from app.db.models.registry import Identifier, Person
from app.db.mongo import get_mongo_db
from app.deps import CurrentUser, DbDep, require_permission
from app.neo.client import get_neo4j_driver
from app.pipeline.analytics.similar import find_similar_cases

router = APIRouter(prefix="/cases/{case_id}", tags=["graph"])

_CASE_ROLE_RELS = {"accused_in", "suspect_in", "witness_in", "complainant_in", "victim_in"}


def _resolve_case_for_graph(db: DbDep, case_id: str, user: Any) -> Case:
    """§9.8: All graph routes require can_view_case; failure returns 404."""
    case: Case | None = None
    try:
        case = db.get(Case, uuid.UUID(case_id))
    except ValueError:
        case = db.query(Case).filter(Case.case_code == case_id).first()

    if case is None or case.is_deleted or not can_view_case(db, user, case):
        raise AppError(404, "NOT_FOUND", "Case not found.")
    return case


def _node_dict(e_node: Any, inc_rel: Any) -> dict[str, Any]:
    props = dict(e_node)
    inc = dict(inc_rel) if inc_rel else {}
    labels = list(e_node.labels) if hasattr(e_node, "labels") else []
    ntype = labels[0] if labels else "Entity"
    return {
        "id": props["key"],
        "key": props["key"],
        "type": ntype,
        "name": props.get("name") or props["key"],
        "resolved": bool(props.get("resolved", True)),
        "person_id": props.get("person_id"),
        "status": props.get("status"),
        "pagerank": float(inc.get("pagerank", 0.0) or 0.0),
        "betweenness": float(inc.get("betweenness", 0.0) or 0.0),
        "attention": float(inc.get("attention", 0.0) or 0.0),
        "attention_reasons": list(inc.get("attention_reasons") or []),
        "community": int(inc.get("community", -1) if inc.get("community") is not None else -1),
        "degree": int(inc.get("degree", 0) or 0),
        "mentions": int(inc.get("mentions", 0) or 0),
        "evidence_ids": list(inc.get("evidence_ids") or []),
    }


def _edge_dict(
    src_key: str, dst_key: str, l_rel: Any, *, predicted: bool = False
) -> dict[str, Any]:
    props = dict(l_rel)
    return {
        "id": props.get("id") or f"{src_key}->{dst_key}:{props.get('rel_type', 'link')}",
        "source": src_key,
        "target": dst_key,
        "rel_type": props.get("rel_type") or ("predicted" if predicted else "linked"),
        "directed": bool(props.get("directed", True)),
        "verified": False if predicted else bool(props.get("verified", True)),
        "predicted": predicted,
        "origin": props.get("origin", "document"),
        "evidence_id": props.get("evidence_id"),
        "source_ref": props.get("source_ref"),
        "weight": int(props.get("weight", 1) or 1),
        "amount_sum": float(props["amount_sum"]) if props.get("amount_sum") is not None else None,
        "confidence": float(props.get("confidence", 0.7) or 0.7),
        "ts": str(props["ts"]) if props.get("ts") is not None else None,
        "first_ts": str(props["first_ts"]) if props.get("first_ts") is not None else None,
        "last_ts": str(props["last_ts"]) if props.get("last_ts") is not None else None,
    }


@router.get("/graph", dependencies=[require_permission(GRAPH_VIEW)])
def get_case_graph(
    case_id: str,
    current_user: CurrentUser,
    db: DbDep,
    limit: int | None = Query(None, ge=1, le=2000),
    node_types: str | None = Query(None),
    verified: str = Query("all"),
    min_weight: int = Query(0, ge=0),
    focus: str | None = Query(None),
    depth: int = Query(1, ge=1, le=3),
    since: Annotated[datetime | None, Query()] = None,
) -> dict[str, Any]:
    case = _resolve_case_for_graph(db, case_id, current_user)
    default_limit = int(get_setting("graph.initial_nodes", default=300, db=db) or 300)
    hard_limit = int(get_setting("graph.hard_limit_nodes", default=1000, db=db) or 1000)
    eff_limit = min(limit or default_limit, hard_limit)
    allowed_types = {t.strip() for t in node_types.split(",") if t.strip()} if node_types else None

    driver = get_neo4j_driver()
    cid = str(case.id)

    with driver.session() as session:
        totals_rec = session.run(
            """
            MATCH (c:Case {case_id: $cid})-[:INCLUDES]->(e)
            WITH count(DISTINCT e) AS tn
            OPTIONAL MATCH ()-[l:LINK {case_id: $cid}]->()
            WHERE NOT l.rel_type IN $role_rels
            RETURN tn, count(DISTINCT l) AS te
            """,
            cid=cid,
            role_rels=list(_CASE_ROLE_RELS),
        ).single()
        total_nodes = int(totals_rec["tn"]) if totals_rec else 0
        total_edges = int(totals_rec["te"]) if totals_rec else 0

        if focus:
            res = session.run(
                f"""
                MATCH (start {{key: $focus}})
                MATCH (c:Case {{case_id: $cid}})-[:INCLUDES]->(start)
                MATCH path = (start)-[:LINK*0..{depth}]-(e)
                WHERE (c)-[:INCLUDES]->(e)
                WITH DISTINCT e
                MATCH (c:Case {{case_id: $cid}})-[i:INCLUDES]->(e)
                RETURN e, i LIMIT $lim
                """,
                cid=cid,
                focus=focus,
                lim=eff_limit,
            )
        else:
            res = session.run(
                """
                MATCH (c:Case {case_id: $cid})-[i:INCLUDES]->(e)
                RETURN e, i
                ORDER BY coalesce(i.attention, 0) DESC, coalesce(i.mentions, 0) DESC
                LIMIT $lim
                """,
                cid=cid,
                lim=eff_limit,
            )

        nodes_map: dict[str, dict[str, Any]] = {}
        for rec in res:
            nd = _node_dict(rec["e"], rec["i"])
            if allowed_types and nd["type"] not in allowed_types:
                continue
            nodes_map[nd["key"]] = nd

        node_keys = list(nodes_map.keys())
        edges: list[dict[str, Any]] = []
        if node_keys and verified != "predicted":
            l_res = session.run(
                """
                MATCH (a)-[l:LINK {case_id: $cid}]->(b)
                WHERE a.key IN $keys AND b.key IN $keys
                  AND NOT l.rel_type IN $role_rels
                  AND coalesce(l.weight, 1) >= $min_w
                RETURN a.key AS src, b.key AS dst, l
                """,
                cid=cid,
                keys=node_keys,
                role_rels=list(_CASE_ROLE_RELS),
                min_w=min_weight,
            )
            for rec in l_res:
                edges.append(_edge_dict(rec["src"], rec["dst"], rec["l"], predicted=False))
        if node_keys and verified in ("all", "predicted"):
            p_res = session.run(
                """
                MATCH (a)-[p:PREDICTED {case_id: $cid}]->(b)
                WHERE a.key IN $keys AND b.key IN $keys
                RETURN a.key AS src, b.key AS dst, p
                """,
                cid=cid,
                keys=node_keys,
            )
            for rec in p_res:
                ed = _edge_dict(rec["src"], rec["dst"], rec["p"], predicted=True)
                ed["id"] = dict(rec["p"]).get("prediction_id") or ed["id"]
                ed["score"] = float(dict(rec["p"]).get("score") or 0.0)
                edges.append(ed)

    return {
        "nodes": list(nodes_map.values()),
        "edges": edges,
        "meta": {
            "total_nodes": total_nodes,
            "total_edges": total_edges,
            "returned_nodes": len(nodes_map),
            "truncated": total_nodes > len(nodes_map),
            "graph_version": case.graph_version,
            "analysis_state": case.analysis_state,
            "since": since.isoformat() if since else None,
        },
    }


@router.get("/graph/nodes/{key}", dependencies=[require_permission(GRAPH_VIEW)])
def get_node_dossier(
    case_id: str,
    key: str,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    case = _resolve_case_for_graph(db, case_id, current_user)
    cid = str(case.id)
    driver = get_neo4j_driver()

    with driver.session() as session:
        rec = session.run(
            """
            MATCH (c:Case {case_id: $cid})-[i:INCLUDES]->(e {key: $key})
            RETURN e, i
            """,
            cid=cid,
            key=key,
        ).single()
        if not rec:
            raise AppError(404, "NOT_FOUND", "Node not found in this case.")
        node = _node_dict(rec["e"], rec["i"])

        links_res = session.run(
            """
            MATCH (e {key: $key})-[l:LINK {case_id: $cid}]-(other)
            WHERE NOT other:Case
            RETURN startNode(l).key AS src, endNode(l).key AS dst, other.key AS other_key,
                   other.name AS other_name, labels(other)[0] AS other_type, l
            """,
            cid=cid,
            key=key,
        )
        links_summary: list[dict[str, Any]] = []
        for lrec in links_res:
            ed = _edge_dict(lrec["src"], lrec["dst"], lrec["l"])
            ed["other_key"] = lrec["other_key"]
            ed["other_name"] = lrec["other_name"]
            ed["other_type"] = lrec["other_type"]
            links_summary.append(ed)

        # Pattern 4: cross-case matches
        other_cases_res = session.run(
            """
            MATCH (e {key: $key})<-[:INCLUDES]-(oc:Case)
            WHERE oc.case_id <> $cid
            RETURN oc.case_id AS other_case_id
            """,
            key=key,
            cid=cid,
        )
        visible_other: list[dict[str, Any]] = []
        restricted_count = 0
        for orec in other_cases_res:
            oc_id = orec["other_case_id"]
            try:
                oc = db.get(Case, uuid.UUID(oc_id))
            except ValueError:
                oc = None
            if oc and not oc.is_deleted and can_view_case(db, current_user, oc):
                visible_other.append(
                    {"case_id": str(oc.id), "case_code": oc.case_code, "title": oc.title}
                )
            else:
                restricted_count += 1

    # Registry person summary with §8.6 masking
    person_info = None
    if node["type"] == "Person" and node.get("person_id"):
        person = db.get(Person, uuid.UUID(node["person_id"]))
        if person and not person.is_deleted:
            idents = (
                db.query(Identifier)
                .filter(Identifier.person_id == person.id, Identifier.is_active.is_(True))
                .all()
            )
            unmasked = can_view_sensitive_person(db, current_user, person.source_branch_id)
            pdict = {
                "id": str(person.id),
                "person_code": person.person_code,
                "full_name": person.full_name,
                "status": person.status,
                "date_of_birth": str(person.date_of_birth) if person.date_of_birth else None,
                "address_text": person.address_text,
            }
            id_list = [
                {"id": str(i.id), "kind": i.kind, "raw_value": i.raw_value, "label": i.label}
                for i in idents
            ]
            person_info = apply_person_masking(pdict, id_list, unmasked=unmasked)

    # Mentions from Mongo extraction_results
    mentions: list[dict[str, Any]] = []
    ev_names = {
        str(e.id): e.original_filename
        for e in db.query(Evidence)
        .filter(Evidence.case_id == case.id, Evidence.is_deleted.is_(False))
        .all()
    }
    try:
        mdb = get_mongo_db()
        for doc in mdb.extraction_results.find({"case_id": cid}):
            ev_id = str(doc.get("evidence_id"))
            for ent in doc.get("entities", []):
                if ent.get("graph_key") == key:
                    mentions.append(
                        {
                            "evidence_id": ev_id,
                            "filename": ev_names.get(ev_id, "evidence"),
                            "page": ent.get("page", 1),
                            "sentence": ent.get("sentence", ""),
                        }
                    )
    except Exception:
        pass

    return {
        "node": node,
        "person": person_info,
        "mentions": mentions,
        "links": links_summary,
        "other_cases": {
            "visible": visible_other,
            "restricted_count": restricted_count,
        },
        "flags": [],
        "predictions": [],
    }


@router.get("/graph/expand", dependencies=[require_permission(GRAPH_VIEW)])
def expand_graph_node(
    case_id: str,
    current_user: CurrentUser,
    db: DbDep,
    key: str = Query(...),
    limit: int = Query(30, ge=1, le=200),
) -> dict[str, Any]:
    case = _resolve_case_for_graph(db, case_id, current_user)
    cid = str(case.id)
    driver = get_neo4j_driver()
    with driver.session() as session:
        res = session.run(
            """
            MATCH (c:Case {case_id: $cid})-[:INCLUDES]->(a {key: $key})-[l:LINK {case_id: $cid}]-(b)<-[i:INCLUDES]-(c)
            WHERE NOT b:Case AND NOT l.rel_type IN $role_rels
            RETURN b, i, startNode(l).key AS src, endNode(l).key AS dst, l
            LIMIT $lim
            """,
            cid=cid,
            key=key,
            role_rels=list(_CASE_ROLE_RELS),
            lim=limit,
        )
        nodes: dict[str, dict[str, Any]] = {}
        edges: list[dict[str, Any]] = []
        for rec in res:
            nd = _node_dict(rec["b"], rec["i"])
            nodes[nd["key"]] = nd
            edges.append(_edge_dict(rec["src"], rec["dst"], rec["l"]))
    return {"nodes": list(nodes.values()), "edges": edges}


@router.get("/graph/path", dependencies=[require_permission(GRAPH_VIEW)])
def shortest_graph_path(
    case_id: str,
    current_user: CurrentUser,
    db: DbDep,
    from_key: Annotated[str, Query(alias="from")],
    to_key: Annotated[str, Query(alias="to")],
) -> dict[str, Any]:
    case = _resolve_case_for_graph(db, case_id, current_user)
    cid = str(case.id)
    driver = get_neo4j_driver()
    with driver.session() as session:
        rec = session.run(
            """
            MATCH (c:Case {case_id: $cid})-[:INCLUDES]->(a {key: $from_k}),
                  (c)-[:INCLUDES]->(b {key: $to_k}),
                  p = shortestPath((a)-[:LINK*..6]-(b))
            WHERE all(r IN relationships(p) WHERE r.case_id = $cid AND NOT r.rel_type IN $role_rels)
            RETURN nodes(p) AS pnodes, relationships(p) AS prels
            """,
            cid=cid,
            from_k=from_key,
            to_k=to_key,
            role_rels=list(_CASE_ROLE_RELS),
        ).single()
        if not rec:
            return {"path": None}
        pnodes = [{"key": dict(n)["key"], "name": dict(n).get("name")} for n in rec["pnodes"]]
        prels = [
            {
                "rel_type": dict(r).get("rel_type"),
                "source": dict(r.start_node)["key"],
                "target": dict(r.end_node)["key"],
            }
            for r in rec["prels"]
        ]
        return {"path": {"nodes": pnodes, "edges": prels}}


@router.post("/analysis/run", status_code=202, dependencies=[require_permission(ANALYSIS_RUN)])
def trigger_case_analysis(
    case_id: str,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    case = _resolve_case_for_graph(db, case_id, current_user)
    case.analysis_state = "queued"
    write_audit(
        db,
        action="analysis.run",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="case",
        object_id=str(case.id),
        details={"trigger": "manual"},
    )
    db.commit()

    from app.pipeline.tasks import analyse_case

    res = analyse_case.delay(str(case.id), "full", "manual")
    return {"queued": True, "task_id": str(res.id)}


@router.get("/analysis/status", dependencies=[require_permission(CASE_READ)])
def get_analysis_status(
    case_id: str,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    case = _resolve_case_for_graph(db, case_id, current_user)
    last_run = (
        db.query(AnalysisRun)
        .filter(AnalysisRun.case_id == case.id)
        .order_by(AnalysisRun.started_at.desc())
        .first()
    )
    pending_ev = (
        db.query(Evidence)
        .filter(
            Evidence.case_id == case.id,
            Evidence.is_deleted.is_(False),
            Evidence.ingest_status.in_(("pending", "processing")),
        )
        .count()
    )
    return {
        "analysis_state": case.analysis_state,
        "graph_version": case.graph_version,
        "pending_evidence": pending_ev,
        "last_run": (
            {
                "id": str(last_run.id),
                "trigger": last_run.trigger,
                "state": last_run.state,
                "started_at": last_run.started_at.isoformat(),
                "finished_at": last_run.finished_at.isoformat() if last_run.finished_at else None,
                "stats": last_run.stats,
                "diff": last_run.diff,
            }
            if last_run
            else None
        ),
    }


@router.get("/communities", dependencies=[require_permission(ANALYSIS_VIEW_ADVANCED)])
def list_case_communities(
    case_id: str,
    current_user: CurrentUser,
    db: DbDep,
) -> list[dict[str, Any]]:
    case = _resolve_case_for_graph(db, case_id, current_user)
    cid = str(case.id)
    driver = get_neo4j_driver()
    groups: dict[int, list[dict[str, Any]]] = {}
    with driver.session() as session:
        res = session.run(
            """
            MATCH (c:Case {case_id: $cid})-[i:INCLUDES]->(e)
            WHERE coalesce(i.community, -1) >= 0
            RETURN e, i
            ORDER BY coalesce(i.attention, 0) DESC
            """,
            cid=cid,
        )
        for rec in res:
            nd = _node_dict(rec["e"], rec["i"])
            groups.setdefault(nd["community"], []).append(nd)

    out = []
    for comm_id, members in groups.items():
        out.append(
            {
                "id": comm_id,
                "size": len(members),
                "color_index": comm_id % 10,
                "top_members": members[:5],
            }
        )
    out.sort(key=lambda x: -x["size"])
    return out


@router.get("/attention", dependencies=[require_permission(ANALYSIS_VIEW_ADVANCED)])
def list_case_attention(
    case_id: str,
    current_user: CurrentUser,
    db: DbDep,
    top_n: int = Query(25, ge=1, le=200),
) -> list[dict[str, Any]]:
    case = _resolve_case_for_graph(db, case_id, current_user)
    cid = str(case.id)
    driver = get_neo4j_driver()
    items: list[dict[str, Any]] = []
    with driver.session() as session:
        res = session.run(
            """
            MATCH (c:Case {case_id: $cid})-[i:INCLUDES]->(e)
            WHERE labels(e)[0] IN ['Person', 'Phone', 'BankAccount', 'Vehicle', 'Email']
            RETURN e, i
            ORDER BY coalesce(i.attention, 0) DESC, coalesce(i.mentions, 0) DESC
            LIMIT $lim
            """,
            cid=cid,
            lim=top_n,
        )
        for idx, rec in enumerate(res, start=1):
            nd = _node_dict(rec["e"], rec["i"])
            items.append(
                {
                    "key": nd["key"],
                    "type": nd["type"],
                    "name": nd["name"],
                    "attention": nd["attention"],
                    "community": nd["community"],
                    "rank": idx,
                    "reasons": nd["attention_reasons"],
                    "components": {
                        "pagerank": nd["pagerank"],
                        "betweenness": nd["betweenness"],
                        "degree": nd["degree"],
                    },
                }
            )
    return items


@router.get("/predictions", dependencies=[require_permission(ANALYSIS_VIEW_ADVANCED)])
def list_case_predictions(
    case_id: str,
    current_user: CurrentUser,
    db: DbDep,
    state: str | None = Query(None),
) -> list[dict[str, Any]]:
    case = _resolve_case_for_graph(db, case_id, current_user)
    q = db.query(LinkPrediction).filter(LinkPrediction.case_id == case.id)
    if state:
        q = q.filter(LinkPrediction.state == state)
    rows = q.order_by(LinkPrediction.score.desc()).all()

    # Fetch node names from Neo4j
    keys = list({r.src_key for r in rows} | {r.dst_key for r in rows})
    names: dict[str, dict[str, str]] = {}
    if keys:
        with get_neo4j_driver().session() as session:
            nres = session.run(
                "MATCH (n) WHERE n.key IN $keys RETURN n.key AS key, n.name AS name, labels(n)[0] AS type",
                keys=keys,
            )
            for rec in nres:
                names[rec["key"]] = {
                    "key": rec["key"],
                    "name": rec["name"] or rec["key"],
                    "type": rec["type"],
                }

    return [
        {
            "id": str(r.id),
            "src": names.get(r.src_key, {"key": r.src_key, "name": r.src_key, "type": "Entity"}),
            "dst": names.get(r.dst_key, {"key": r.dst_key, "name": r.dst_key, "type": "Entity"}),
            "score": float(r.score),
            "method": r.method,
            "explanation": r.explanation,
            "state": r.state,
            "label": "Predicted, unverified",
        }
        for r in rows
    ]


@router.get("/flags", dependencies=[require_permission(FLAGS_REVIEW)])
def list_case_flags(
    case_id: str,
    current_user: CurrentUser,
    db: DbDep,
    kind: str | None = Query(None),
    state: str | None = Query(None),
) -> list[dict[str, Any]]:
    case = _resolve_case_for_graph(db, case_id, current_user)
    q = db.query(AnalysisFlag).filter(AnalysisFlag.case_id == case.id)
    if kind:
        q = q.filter(AnalysisFlag.kind == kind)
    if state:
        q = q.filter(AnalysisFlag.state == state)
    rows = q.order_by(AnalysisFlag.created_at.desc()).all()
    return [
        {
            "id": str(r.id),
            "kind": r.kind,
            "subject": {"key": r.subject_key, "label": r.subject_label or r.subject_key},
            "score": float(r.score) if r.score is not None else None,
            "reasons": r.reasons,
            "data": r.data,
            "state": r.state,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/similar", dependencies=[require_permission(SIMILAR_VIEW)])
def list_similar_cases(
    case_id: str,
    current_user: CurrentUser,
    db: DbDep,
) -> list[dict[str, Any]]:
    case = _resolve_case_for_graph(db, case_id, current_user)
    return find_similar_cases(db, case, current_user)


@router.get("/graph/timeline", dependencies=[require_permission(GRAPH_VIEW)])
def get_case_graph_timeline(
    case_id: str,
    current_user: CurrentUser,
    db: DbDep,
    bucket: str | None = Query(None, pattern="^(day|week|month)$"),
) -> dict[str, Any]:
    """Return min/max timestamps, histogram buckets, and dated events for Timeline tab (§9.8, §11.12)."""
    from collections import defaultdict
    from datetime import UTC, datetime, timedelta

    from app.db.models.cases import CallRecord, Evidence, LocationEvent, Transaction

    case = _resolve_case_for_graph(db, case_id, current_user)
    events: list[dict[str, Any]] = []

    calls = db.query(CallRecord).filter(CallRecord.case_id == case.id).all()
    for c in calls:
        events.append(
            {
                "id": str(c.id),
                "lane": "calls",
                "ts": c.started_at,
                "label": f"{c.caller_phone} -> {c.receiver_phone} ({c.duration_seconds or 0}s)",
                "evidence_id": str(c.evidence_id) if c.evidence_id else None,
            }
        )

    txns = db.query(Transaction).filter(Transaction.case_id == case.id).all()
    for t in txns:
        events.append(
            {
                "id": str(t.id),
                "lane": "money",
                "ts": t.txn_time,
                "label": f"{t.from_account or '?'} -> {t.to_account or '?'} ({float(t.amount):,.0f})",
                "evidence_id": str(t.evidence_id) if t.evidence_id else None,
            }
        )

    locs = db.query(LocationEvent).filter(LocationEvent.case_id == case.id).all()
    for loc in locs:
        events.append(
            {
                "id": str(loc.id),
                "lane": "locations",
                "ts": loc.occurred_at,
                "label": loc.label or loc.kind,
                "evidence_id": str(loc.evidence_id) if loc.evidence_id else None,
            }
        )

    evs = (
        db.query(Evidence).filter(Evidence.case_id == case.id, Evidence.is_deleted.is_(False)).all()
    )
    for ev in evs:
        events.append(
            {
                "id": str(ev.id),
                "lane": "documents",
                "ts": ev.uploaded_at,
                "label": ev.title or ev.original_filename,
                "evidence_id": str(ev.id),
            }
        )

    # Also include LINK.ts from Neo4j if not already covered
    driver = get_neo4j_driver()
    extra_ts: list[datetime] = []
    with driver.session() as session:
        link_rows = session.run(
            "MATCH ()-[r:LINK {case_id: $cid}]->() WHERE r.ts IS NOT NULL RETURN r.ts AS ts LIMIT 500",
            cid=str(case.id),
        ).data()
        for lr in link_rows:
            raw_ts = lr.get("ts")
            if raw_ts is None:
                continue
            try:
                dt = (
                    raw_ts.to_native()
                    if hasattr(raw_ts, "to_native")
                    else datetime.fromisoformat(str(raw_ts))
                )
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=UTC)
                extra_ts.append(dt)
            except Exception:
                pass

    all_ts = [e["ts"] for e in events if e["ts"] is not None] + extra_ts
    if not all_ts:
        return {"min": None, "max": None, "bucket": bucket or "day", "buckets": [], "events": []}

    min_ts = min(all_ts)
    max_ts = max(all_ts)
    span_days = (max_ts - min_ts).total_seconds() / 86400.0
    chosen_bucket = bucket or (
        "day" if span_days <= 45 else "week" if span_days <= 240 else "month"
    )

    def _bucket_start(dt: datetime) -> datetime:
        d = dt.astimezone(UTC)
        if chosen_bucket == "day":
            return d.replace(hour=0, minute=0, second=0, microsecond=0)
        if chosen_bucket == "week":
            monday = d - timedelta(days=d.weekday())
            return monday.replace(hour=0, minute=0, second=0, microsecond=0)
        return d.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    counts: dict[datetime, dict[str, int]] = defaultdict(
        lambda: {"count_calls": 0, "count_txns": 0, "count_other": 0}
    )
    for ev_item in events:
        if ev_item["ts"] is None:
            continue
        b = _bucket_start(ev_item["ts"])
        if ev_item["lane"] == "calls":
            counts[b]["count_calls"] += 1
        elif ev_item["lane"] == "money":
            counts[b]["count_txns"] += 1
        else:
            counts[b]["count_other"] += 1

    buckets_out = [{"start": b.isoformat(), **counts[b]} for b in sorted(counts.keys())]
    events_sorted = sorted(
        [
            {
                "id": e["id"],
                "lane": e["lane"],
                "ts": e["ts"].isoformat(),
                "label": e["label"],
                "evidence_id": e["evidence_id"],
            }
            for e in events
            if e["ts"] is not None
        ],
        key=lambda x: x["ts"],
    )
    return {
        "min": min_ts.isoformat(),
        "max": max_ts.isoformat(),
        "bucket": chosen_bucket,
        "buckets": buckets_out,
        "events": events_sorted[:300],
    }
