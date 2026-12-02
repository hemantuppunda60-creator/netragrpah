"""Build NetworkX analysis subgraph from Neo4j or in-memory data (spec §11.1)."""

from __future__ import annotations

import math
from typing import Any

import networkx as nx
from sqlalchemy.orm import Session

from app.core.option_store import get_options
from app.neo.client import get_neo4j_driver

_CASE_ROLE_RELS = frozenset(
    {"accused_in", "suspect_in", "witness_in", "complainant_in", "victim_in"}
)
MAX_ANALYSIS_NODES = 20_000


def build_subgraph_from_data(
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    rel_weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Construct undirected G and directed money_G from node/edge dicts (§11.1)."""
    weights_map = rel_weights or {}
    G = nx.Graph()
    money_G = nx.DiGraph()
    node_meta: dict[str, dict[str, Any]] = {}
    prev_communities: dict[str, int] = {}

    for n in nodes:
        key = n["key"]
        meta = {
            "key": key,
            "type": n.get("type", "Entity"),
            "name": n.get("name") or key,
            "mentions": int(n.get("mentions", 1) or 1),
            "status": n.get("status"),
            "resolved": bool(n.get("resolved", True)),
            "person_id": n.get("person_id"),
            "evidence_ids": list(n.get("evidence_ids") or []),
        }
        node_meta[key] = meta
        G.add_node(key, **meta)
        if n.get("community") is not None and int(n["community"]) >= 0:
            prev_communities[key] = int(n["community"])

    for e in edges:
        src = e["source"]
        dst = e["target"]
        if src == dst or src not in node_meta or dst not in node_meta:
            continue
        rtype = e.get("rel_type", "associated_with")
        if rtype in _CASE_ROLE_RELS:
            continue
        if e.get("verified", True) is False:
            continue

        count = int(e.get("weight", 1) or 1)
        base = float(weights_map.get(rtype, 1.0))
        if rtype == "mentioned_with":
            w = 0.3 * base
        else:
            w = base * (1.0 + math.log1p(max(count - 1, 0)))

        if node_meta[src]["type"] in ("Location", "Organization") or node_meta[dst]["type"] in (
            "Location",
            "Organization",
        ):
            w *= 0.5

        if G.has_edge(src, dst):
            G[src][dst]["weight"] += w
            G[src][dst]["rel_types"].add(rtype)
        else:
            G.add_edge(src, dst, weight=w, rel_types={rtype})

        if rtype == "transferred_money":
            amt = float(e.get("amount_sum") or 0.0)
            if money_G.has_edge(src, dst):
                money_G[src][dst]["amount_sum"] += amt
                money_G[src][dst]["weight"] += count
            else:
                money_G.add_edge(src, dst, amount_sum=amt, weight=count)

    enough_data = G.number_of_nodes() >= 3 and G.number_of_edges() >= 1
    return {
        "G": G,
        "money_G": money_G,
        "node_meta": node_meta,
        "prev_communities": prev_communities,
        "enough_data": enough_data,
        "message": None if enough_data else "not enough data yet",
    }


def load_analysis_subgraph(db: Session, case_id: str) -> dict[str, Any]:
    """Load the full verified subgraph for one case from Neo4j (§11.1)."""
    rel_opts = get_options("relationship_type", db=db)
    rel_weights = {o["value"]: float((o.get("meta") or {}).get("weight", 1.0)) for o in rel_opts}

    driver = get_neo4j_driver()
    with driver.session() as session:
        cnt_rec = session.run(
            "MATCH (c:Case {case_id: $cid})-[:INCLUDES]->(e) RETURN count(DISTINCT e) AS n",
            cid=case_id,
        ).single()
        total_nodes = int(cnt_rec["n"]) if cnt_rec else 0
        if total_nodes > MAX_ANALYSIS_NODES:
            raise ValueError(
                f"Case graph has {total_nodes} nodes, exceeding limit of {MAX_ANALYSIS_NODES}."
            )

        n_res = session.run(
            """
            MATCH (c:Case {case_id: $cid})-[i:INCLUDES]->(e)
            RETURN e.key AS key, labels(e)[0] AS type, e.name AS name,
                   e.resolved AS resolved, e.person_id AS person_id, e.status AS status,
                   i.mentions AS mentions, i.community AS community, i.evidence_ids AS evidence_ids
            """,
            cid=case_id,
        )
        nodes = [dict(r) for r in n_res]

        e_res = session.run(
            """
            MATCH (a)-[l:LINK {case_id: $cid}]->(b)
            WHERE NOT a:Case AND NOT b:Case AND coalesce(l.verified, true) = true
              AND NOT l.rel_type IN $role_rels
            RETURN a.key AS source, b.key AS target, l.rel_type AS rel_type,
                   l.weight AS weight, l.amount_sum AS amount_sum, l.verified AS verified
            """,
            cid=case_id,
            role_rels=list(_CASE_ROLE_RELS),
        )
        edges = [dict(r) for r in e_res]

    return build_subgraph_from_data(nodes, edges, rel_weights=rel_weights)
