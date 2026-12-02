"""Attention ranking with explainable reasons (spec §11.5)."""

from __future__ import annotations

from typing import Any

import networkx as nx

ELIGIBLE_ATTENTION_TYPES = frozenset({"Person", "Phone", "BankAccount", "Vehicle", "Email"})


def compute_attention_ranking(
    G: nx.Graph,
    *,
    node_meta: dict[str, dict[str, Any]],
    centralities: dict[str, dict[str, Any]],
    communities: dict[str, int],
    other_case_counts: dict[str, int],
    open_flag_counts: dict[str, int],
    weights: tuple[float, float, float, float] = (0.35, 0.30, 0.20, 0.15),
) -> list[dict[str, Any]]:
    """Compute 0-1 attention score and plain-language reasons for eligible entities (§11.5)."""
    w_sum = sum(weights) or 1.0
    w = [x / w_sum for x in weights]

    # Precompute PageRank rank percentiles for top x% text
    eligible_keys = [k for k, m in node_meta.items() if m.get("type") in ELIGIBLE_ATTENTION_TYPES]
    pr_sorted = sorted(
        eligible_keys,
        key=lambda k: centralities.get(k, {}).get("pr_n", 0.0),
        reverse=True,
    )
    n_elig = max(1, len(pr_sorted))
    pr_pct = {k: max(1, round(((idx + 1) / n_elig) * 100)) for idx, k in enumerate(pr_sorted)}

    results: list[dict[str, Any]] = []
    for k in eligible_keys:
        meta = node_meta[k]
        c_info = centralities.get(k, {})
        pr_n = float(c_info.get("pr_n", 0.0))
        bt_n = float(c_info.get("bt_n", 0.0))
        other_n = int(other_case_counts.get(k, 0))
        flags_n_cnt = int(open_flag_counts.get(k, 0))

        shared_n = min(1.0, other_n / 5.0)
        flags_n = min(1.0, flags_n_cnt / 3.0)

        attention = round(
            w[0] * pr_n + w[1] * bt_n + w[2] * shared_n + w[3] * flags_n,
            4,
        )

        mentions = int(meta.get("mentions", 1) or 1)
        reasons: list[str] = [f"Mentioned in {mentions} document(s)"]
        if pr_n >= 0.5:
            reasons.append(f"Highly connected (top {pr_pct[k]}% by influence)")
        if bt_n >= 0.5 and k in G:
            nbr_comms = sorted(
                {communities.get(nb, -1) for nb in G.neighbors(k) if communities.get(nb, -1) >= 0}
            )
            if len(nbr_comms) >= 2:
                reasons.append(f"Links separate groups ({nbr_comms[0]} and {nbr_comms[1]})")
            else:
                reasons.append("Bridges separate parts of the network")
        if shared_n >= 0.5:
            reasons.append(f"Also appears in {other_n} other case(s)")
        if flags_n >= 0.5:
            reasons.append(f"Involved in {flags_n_cnt} open pattern flag(s)")

        results.append(
            {
                "key": k,
                "type": meta["type"],
                "name": meta["name"],
                "attention": attention,
                "reasons": reasons,
                "components": {
                    "pagerank": pr_n,
                    "betweenness": bt_n,
                    "shared_cases": round(shared_n, 4),
                    "flags": round(flags_n, 4),
                },
            }
        )

    results.sort(key=lambda r: (-r["attention"], -node_meta[r["key"]]["mentions"]))
    for idx, item in enumerate(results, start=1):
        item["rank"] = idx
    return results
