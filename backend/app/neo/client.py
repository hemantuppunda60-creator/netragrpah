"""Neo4j driver client and constraint setup."""

from __future__ import annotations

from functools import lru_cache

from neo4j import Driver, GraphDatabase

from app.config import get_settings


@lru_cache(maxsize=1)
def get_neo4j_driver() -> Driver:
    """Return a cached Neo4j driver."""
    settings = get_settings()
    return GraphDatabase.driver(
        settings.NEO4J_URI,
        auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD),
    )


def ensure_constraints() -> None:
    """Create uniqueness constraints on Neo4j node labels.

    This is idempotent – safe to call on every startup.
    Full constraint list is defined in M-5 (spec §7.2).
    """
    driver = get_neo4j_driver()
    with driver.session() as session:
        # Placeholder – real constraints added in M-5
        session.run("RETURN 1")
