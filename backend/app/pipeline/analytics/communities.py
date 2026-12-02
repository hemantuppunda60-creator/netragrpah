"""Louvain community detection, stable ID matching, and bridge/new_community flags (spec §11.4)."""

from __future__ import annotations

import hashlib
from typing import Any

import networkx as nx


def detect_communities(
    G: nx.Graph,
    *,
    resolution: float = 1.0,
    prev_communities: dict[str, int] | None = None,
    bt_n: dict[str, float] | None = None,
    has_prev_run: bool = False,
) -> dict[str, Any]:
    """Detect communities with stable IDs across runs and generate bridge/new_community flags."""
    if G.number_of_nodes() == 0 or G.number_of_edges() == 0:
        return {
            "communities": {n: -1 for n in G.nodes()},
            "groups": [],
            "flags": [],
        }

    raw_comms = list(
        nx.community.louvain_communities(G, weight="weight", resolution=resolution, seed=42)
    )
    raw_comms.sort(key=lambda c: len(c), reverse=True)

    # Group previous communities by id
    prev_groups: dict[int, set[str]] = {}
    if prev_communities:
        for node_k, cid in prev_communities.items():
            if cid >= 0:
                prev_groups.setdefault(cid, set()).add(node_k)

    used_ids: set[int] = set()
    next_id = (max(prev_groups.keys()) + 1) if prev_groups else 0
    assigned: dict[str, int] = {}
    groups_out: list[dict[str, Any]] = []
    flags: list[dict[str, Any]] = []

    for comm in raw_comms:
        members = set(comm)
        if len(members) <= 1:
            for m in members:
                assigned[m] = -1
            continue

        best_prev_id: int | None = None
        best_jacc = 0.0
        for old_id, old_members in prev_groups.items():
            if old_id in used_ids:
                continue
            union_sz = len(members | old_members)
            jacc = len(members & old_members) / union_sz if union_sz else 0.0
            if jacc >= 0.5 and jacc > best_jacc:
                best_jacc = jacc
                best_prev_id = old_id

        if best_prev_id is not None:
            cid = best_prev_id
        else:
            while next_id in used_ids:
                next_id += 1
            cid = next_id
            next_id += 1
            if has_prev_run and len(members) >= 3:
                fp = hashlib.sha256(
                    f"new_community:{','.join(sorted(members))}".encode()
                ).hexdigest()[:24]
                flags.append(
                    {
                        "kind": "new_community",
                        "subject_key": sorted(members)[0],
                        "subject_label": f"Group {cid}",
                        "fingerprint": fp,
                        "score": 0.70,
                        "reasons": [
                            f"New group of {len(members)} connected entities with no match in previous analysis"
                        ],
                        "data": {"community": cid, "members": sorted(members)},
                    }
                )

        used_ids.add(cid)
        for m in members:
            assigned[m] = cid
        groups_out.append({"id": cid, "members": sorted(members), "size": len(members)})

    # Bridge detection: bt_n >= 0.6 and neighbours belong to >= 2 distinct communities (>= 0)
    if bt_n:
        for node_k, b_val in bt_n.items():
            if b_val < 0.6:
                continue
            nbr_comms = sorted(
                {assigned.get(nbr, -1) for nbr in G.neighbors(node_k) if assigned.get(nbr, -1) >= 0}
            )
            if len(nbr_comms) >= 2:
                fp = hashlib.sha256(f"bridge:{node_k}".encode()).hexdigest()[:24]
                grp_str = " and ".join(str(c) for c in nbr_comms[:2])
                flags.append(
                    {
                        "kind": "bridge",
                        "subject_key": node_k,
                        "subject_label": str(G.nodes[node_k].get("name") or node_k),
                        "fingerprint": fp,
                        "score": round(min(1.0, b_val), 3),
                        "reasons": [f"Connects groups {grp_str}"],
                        "data": {"communities": nbr_comms, "betweenness_norm": b_val},
                    }
                )

    groups_out.sort(key=lambda g: -g["size"])
    return {"communities": assigned, "groups": groups_out, "flags": flags}
