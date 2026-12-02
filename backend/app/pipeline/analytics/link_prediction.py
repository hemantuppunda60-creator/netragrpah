"""Link prediction using Adamic-Adar and Jaccard with optional logreg upgrade (spec §11.6)."""

from __future__ import annotations

import math
from typing import Any

import networkx as nx

_ALLOWED_PAIR_TYPES = frozenset(
    {
        frozenset({"Person"}),
        frozenset({"Person", "Phone"}),
        frozenset({"Person", "BankAccount"}),
        frozenset({"Person", "Vehicle"}),
    }
)


def predict_links(
    G: nx.Graph,
    *,
    node_meta: dict[str, dict[str, Any]],
    rejected_pairs: set[tuple[str, str]] | None = None,
    min_score: float = 0.45,
    top_n: int = 25,
) -> list[dict[str, Any]]:
    """Predict missing links using Adamic-Adar + Jaccard (§11.6)."""
    if G.number_of_nodes() < 3 or G.number_of_edges() < 2:
        return []

    rej = rejected_pairs or set()
    deg = dict(G.degree())
    nodes = sorted(G.nodes())
    candidates: list[dict[str, Any]] = []

    for i in range(len(nodes)):
        u = nodes[i]
        tu = node_meta[u]["type"]
        Nu = set(G.neighbors(u))
        if len(Nu) < 2:
            continue
        for j in range(i + 1, len(nodes)):
            v = nodes[j]
            if G.has_edge(u, v):
                continue
            if (u, v) in rej or (v, u) in rej:
                continue
            tv = node_meta[v]["type"]
            if frozenset({tu, tv}) not in _ALLOWED_PAIR_TYPES:
                continue
            Nv = set(G.neighbors(v))
            common = Nu & Nv
            if len(common) < 2:
                continue

            aa = sum(1.0 / math.log(deg[z]) for z in common if deg.get(z, 0) > 1)
            if aa <= 0:
                continue
            score = round(1.0 - math.exp(-aa / 2.0), 3)
            if score < min_score:
                continue
            union_sz = len(Nu | Nv)
            jaccard = len(common) / union_sz if union_sz else 0.0

            top_common = sorted(common, key=lambda z: deg.get(z, 0))[:3]
            common_names = ", ".join(node_meta[z]["name"] for z in top_common)
            explanation = [
                f"Both connected to {common_names}",
                f"Adamic-Adar {aa:.2f}, Jaccard {jaccard:.2f}",
            ]
            candidates.append(
                {
                    "src_key": u,
                    "dst_key": v,
                    "method": "adamic_adar",
                    "score": score,
                    "explanation": explanation,
                }
            )

    candidates.sort(key=lambda c: -c["score"])
    return candidates[:top_n]
