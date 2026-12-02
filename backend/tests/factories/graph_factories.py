"""Fictional graph shape factories with documented expected algorithm outputs (spec §15.5)."""

from __future__ import annotations

from typing import Any


def make_star_network() -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """5-node star network centered on P-STAR0 (expected top attention = P-STAR0)."""
    nodes = [
        {"key": "P-STAR0", "type": "Person", "name": "Test Person 000", "mentions": 3},
        {"key": "P-STAR1", "type": "Person", "name": "Test Person 001", "mentions": 1},
        {"key": "P-STAR2", "type": "Person", "name": "Test Person 002", "mentions": 1},
        {"key": "+919000000001", "type": "Phone", "name": "+919000000001", "mentions": 2},
        {"key": "TEST01AA0001", "type": "Vehicle", "name": "TEST01AA0001", "mentions": 1},
    ]
    edges = [
        {"source": "P-STAR0", "target": "P-STAR1", "rel_type": "associated_with", "weight": 2},
        {"source": "P-STAR0", "target": "P-STAR2", "rel_type": "associated_with", "weight": 2},
        {"source": "P-STAR0", "target": "+919000000001", "rel_type": "uses", "weight": 3},
        {"source": "P-STAR0", "target": "TEST01AA0001", "rel_type": "owns", "weight": 1},
    ]
    expected = {"top_attention": "P-STAR0"}
    return nodes, edges, expected


def make_bridge_two_communities() -> (
    tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]
):
    """Two 4-node cliques joined by one bridge person P-BRIDGE (expected bt_n >= 0.6 & bridge flag)."""
    nodes = [
        {"key": "P-A1", "type": "Person", "name": "Test Alpha 1", "mentions": 2},
        {"key": "P-A2", "type": "Person", "name": "Test Alpha 2", "mentions": 2},
        {"key": "P-A3", "type": "Person", "name": "Test Alpha 3", "mentions": 2},
        {"key": "+919000000010", "type": "Phone", "name": "+919000000010", "mentions": 2},
        {"key": "P-BRIDGE", "type": "Person", "name": "Test Bridge", "mentions": 3},
        {"key": "P-B1", "type": "Person", "name": "Test Beta 1", "mentions": 2},
        {"key": "P-B2", "type": "Person", "name": "Test Beta 2", "mentions": 2},
        {"key": "P-B3", "type": "Person", "name": "Test Beta 3", "mentions": 2},
        {"key": "+919000000020", "type": "Phone", "name": "+919000000020", "mentions": 2},
    ]
    edges = []
    clique_a = ["P-A1", "P-A2", "P-A3", "+919000000010"]
    for i in range(len(clique_a)):
        for j in range(i + 1, len(clique_a)):
            edges.append(
                {
                    "source": clique_a[i],
                    "target": clique_a[j],
                    "rel_type": "associated_with",
                    "weight": 3,
                }
            )
    clique_b = ["P-B1", "P-B2", "P-B3", "+919000000020"]
    for i in range(len(clique_b)):
        for j in range(i + 1, len(clique_b)):
            edges.append(
                {
                    "source": clique_b[i],
                    "target": clique_b[j],
                    "rel_type": "associated_with",
                    "weight": 3,
                }
            )
    edges.append({"source": "P-A1", "target": "P-BRIDGE", "rel_type": "called", "weight": 2})
    edges.append({"source": "P-BRIDGE", "target": "P-B1", "rel_type": "called", "weight": 2})

    expected = {"bridge_key": "P-BRIDGE", "min_communities": 2}
    return nodes, edges, expected
