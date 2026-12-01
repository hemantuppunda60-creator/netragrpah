"""Neo4j driver client and idempotent constraint/index setup (spec §7.2)."""

from __future__ import annotations

from functools import lru_cache

from neo4j import Driver, GraphDatabase

from app.config import get_settings

_CONSTRAINTS_AND_INDEXES = [
    "CREATE CONSTRAINT person_key IF NOT EXISTS FOR (n:Person) REQUIRE n.key IS UNIQUE",
    "CREATE CONSTRAINT phone_key IF NOT EXISTS FOR (n:Phone) REQUIRE n.key IS UNIQUE",
    "CREATE CONSTRAINT vehicle_key IF NOT EXISTS FOR (n:Vehicle) REQUIRE n.key IS UNIQUE",
    "CREATE CONSTRAINT account_key IF NOT EXISTS FOR (n:BankAccount) REQUIRE n.key IS UNIQUE",
    "CREATE CONSTRAINT email_key IF NOT EXISTS FOR (n:Email) REQUIRE n.key IS UNIQUE",
    "CREATE CONSTRAINT loc_key IF NOT EXISTS FOR (n:Location) REQUIRE n.key IS UNIQUE",
    "CREATE CONSTRAINT org_key IF NOT EXISTS FOR (n:Organization) REQUIRE n.key IS UNIQUE",
    "CREATE CONSTRAINT case_id IF NOT EXISTS FOR (n:Case) REQUIRE n.case_id IS UNIQUE",
    "CREATE INDEX link_case IF NOT EXISTS FOR ()-[r:LINK]-() ON (r.case_id)",
    "CREATE INDEX link_ev IF NOT EXISTS FOR ()-[r:LINK]-() ON (r.evidence_id)",
    "CREATE INDEX pred_case IF NOT EXISTS FOR ()-[r:PREDICTED]-() ON (r.case_id)",
    "CREATE INDEX inc_case IF NOT EXISTS FOR ()-[r:INCLUDES]-() ON (r.case_id)",
]


@lru_cache(maxsize=1)
def get_neo4j_driver() -> Driver:
    """Return a cached Neo4j driver."""
    settings = get_settings()
    return GraphDatabase.driver(
        settings.NEO4J_URI,
        auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD),
    )


def ensure_constraints() -> None:
    """Create §7.2 uniqueness constraints and indexes idempotently."""
    driver = get_neo4j_driver()
    with driver.session() as session:
        for stmt in _CONSTRAINTS_AND_INDEXES:
            session.run(stmt)
