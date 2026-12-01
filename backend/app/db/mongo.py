"""MongoDB client and collection index helpers (spec §7.1)."""

from __future__ import annotations

from functools import lru_cache

from pymongo import MongoClient
from pymongo.database import Database

from app.config import get_settings


@lru_cache(maxsize=1)
def get_mongo_client() -> MongoClient:
    settings = get_settings()
    return MongoClient(settings.MONGO_URL, serverSelectionTimeoutMS=5000)


def get_mongo_db() -> Database:
    settings = get_settings()
    db = get_mongo_client()[settings.MONGO_DB]
    return db


def ensure_mongo_indexes() -> None:
    """Create indexes specified in §7.1 (safe to call idempotently)."""
    db = get_mongo_db()
    db.raw_documents.create_index("evidence_id", unique=True)
    db.raw_documents.create_index("case_id")
    db.extraction_results.create_index("evidence_id", unique=True)
    db.extraction_results.create_index("case_id")
    db.entity_corrections.create_index("normalized")
    db.entity_corrections.create_index("case_id")
    db.ingest_logs.create_index("evidence_id", unique=True)
