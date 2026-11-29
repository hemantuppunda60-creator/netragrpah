"""Health check endpoints.

GET /api/health/live  – liveness: returns 200 immediately (used by Docker healthcheck).
GET /api/health       – readiness: checks all backing services and returns their status.

Spec §17 M-0: "/api/health returns all services green"
"""

from __future__ import annotations

import time
from typing import Any

import structlog
from fastapi import APIRouter

from app.config import get_settings

router = APIRouter(tags=["health"])
logger = structlog.get_logger(__name__)


@router.get("/health/live")
async def liveness() -> dict[str, str]:
    """Liveness probe – always returns 200 as long as the process is running."""
    return {"status": "ok"}


@router.get("/health")
async def readiness() -> dict[str, Any]:
    """Readiness probe – checks all backing services.

    Returns HTTP 200 with the full status map.
    Individual failures are reported in the response body (not as HTTP errors)
    so the caller can see which service is degraded.
    """
    settings = get_settings()
    results: dict[str, Any] = {}

    # --- Postgres ---
    results["postgres"] = _check_postgres(settings.DATABASE_URL)

    # --- MongoDB ---
    results["mongo"] = _check_mongo(settings.MONGO_URL)

    # --- Neo4j ---
    results["neo4j"] = _check_neo4j(
        settings.NEO4J_URI, settings.NEO4J_USER, settings.NEO4J_PASSWORD
    )

    # --- MinIO ---
    results["minio"] = _check_minio(settings)

    # --- Redis ---
    results["redis"] = _check_redis(settings.REDIS_URL)

    overall = "ok" if all(v.get("status") == "ok" for v in results.values()) else "degraded"
    return {"status": overall, "services": results}


# ---------------------------------------------------------------------------
# Individual service checks
# ---------------------------------------------------------------------------


def _check_postgres(url: str) -> dict[str, Any]:
    try:
        from sqlalchemy import create_engine, text

        engine = create_engine(url, pool_pre_ping=True, pool_size=1, max_overflow=0)
        t0 = time.monotonic()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        ms = round((time.monotonic() - t0) * 1000)
        engine.dispose()
        return {"status": "ok", "latency_ms": ms}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "detail": str(exc)}


def _check_mongo(url: str) -> dict[str, Any]:
    try:
        from pymongo import MongoClient

        t0 = time.monotonic()
        client: MongoClient = MongoClient(url, serverSelectionTimeoutMS=3000)  # type: ignore[type-arg]
        client.admin.command("ping")
        ms = round((time.monotonic() - t0) * 1000)
        client.close()
        return {"status": "ok", "latency_ms": ms}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "detail": str(exc)}


def _check_neo4j(uri: str, user: str, password: str) -> dict[str, Any]:
    try:
        from neo4j import GraphDatabase

        t0 = time.monotonic()
        driver = GraphDatabase.driver(uri, auth=(user, password))
        with driver.session() as session:
            session.run("RETURN 1")
        ms = round((time.monotonic() - t0) * 1000)
        driver.close()
        return {"status": "ok", "latency_ms": ms}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "detail": str(exc)}


def _check_minio(settings: Any) -> dict[str, Any]:
    try:
        import boto3

        t0 = time.monotonic()
        client = boto3.client(
            "s3",
            endpoint_url=f"http{'s' if settings.MINIO_SECURE else ''}://{settings.MINIO_ENDPOINT}",
            aws_access_key_id=settings.MINIO_ACCESS_KEY,
            aws_secret_access_key=settings.MINIO_SECRET_KEY,
            region_name="us-east-1",
        )
        client.list_buckets()
        ms = round((time.monotonic() - t0) * 1000)
        return {"status": "ok", "latency_ms": ms}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "detail": str(exc)}


def _check_redis(url: str) -> dict[str, Any]:
    try:
        import redis

        t0 = time.monotonic()
        r = redis.from_url(url, socket_connect_timeout=3)
        r.ping()
        ms = round((time.monotonic() - t0) * 1000)
        r.close()
        return {"status": "ok", "latency_ms": ms}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "detail": str(exc)}
