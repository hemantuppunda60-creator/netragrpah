"""Weighted PageRank, betweenness, and degree centrality (spec §11.3)."""

from __future__ import annotations

from typing import Any

import networkx as nx


def _normalise_dict(scores: dict[str, float]) -> dict[str, float]:
    if not scores:
        return {}
    mx = max(scores.values())
    if mx <= 0:
        return {k: 0.0 for k in scores}
    return {k: round(float(v) / mx, 6) for k, v in scores.items()}


def compute_centralities(G: nx.Graph) -> dict[str, dict[str, Any]]:
    """Compute pr, bt, deg and normalised pr_n, bt_n, deg_n (§11.3)."""
    if G.number_of_nodes() == 0 or G.number_of_edges() == 0:
        return {
            n: {
                "pagerank": 0.0,
                "betweenness": 0.0,
                "degree": 0,
                "pr_n": 0.0,
                "bt_n": 0.0,
                "deg_n": 0.0,
            }
            for n in G.nodes()
        }

    pr = nx.pagerank(G, alpha=0.85, weight="weight")

    dist_graph = G.copy()
    for _u, _v, d in dist_graph.edges(data=True):
        w = float(d.get("weight", 1.0) or 1.0)
        d["dist"] = 1.0 / max(w, 1e-6)

    k = None if G.number_of_nodes() <= 2000 else 200
    bt = nx.betweenness_centrality(dist_graph, k=k, weight="dist", normalized=True, seed=42)
    deg = {n: int(d) for n, d in G.degree()}

    pr_n = _normalise_dict(pr)
    bt_n = _normalise_dict(bt)
    deg_n = _normalise_dict({k_: float(v) for k_, v in deg.items()})

    out: dict[str, dict[str, Any]] = {}
    for n in G.nodes():
        out[n] = {
            "pagerank": round(float(pr.get(n, 0.0)), 6),
            "betweenness": round(float(bt.get(n, 0.0)), 6),
            "degree": deg.get(n, 0),
            "pr_n": pr_n.get(n, 0.0),
            "bt_n": bt_n.get(n, 0.0),
            "deg_n": deg_n.get(n, 0.0),
        }
    return out
