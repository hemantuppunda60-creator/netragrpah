"""MongoDB client for NetraGraph."""

from __future__ import annotations

from functools import lru_cache

from pymongo import MongoClient
from pymongo.database import Database

from app.config import get_settings


@lru_cache(maxsize=1)
def get_mongo_client() -> MongoClient:  # type: ignore[type-arg]
    """Return a cached MongoDB client."""
    settings = get_settings()
    return MongoClient(settings.MONGO_URL)


def get_mongo_db() -> Database:  # type: ignore[type-arg]
    """Return the NetraGraph MongoDB database."""
    settings = get_settings()
    return get_mongo_client()[settings.MONGO_DB]
