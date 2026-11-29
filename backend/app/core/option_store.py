"""Option list store – reads option_lists from DB with Redis cache."""

from __future__ import annotations

import contextlib
import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings


def _get_redis():
    import redis as _redis

    return _redis.from_url(get_settings().REDIS_URL, decode_responses=True)


def evict_options_cache(list_key: str | None = None) -> None:
    """Evict cached option lists in Redis."""
    try:
        r = _get_redis()
        if list_key:
            r.delete(f"options:{list_key}")
        r.delete("options:all")
    except Exception:
        pass


def get_options(list_key: str, db: Session | None = None) -> list[dict[str, Any]]:
    """Return active option values for the given list."""
    cache_key = f"options:{list_key}"
    try:
        cached = _get_redis().get(cache_key)
        if cached:
            return json.loads(cached)
    except Exception:
        pass

    close_db = False
    if db is None:
        from app.db.session import SessionLocal

        db = SessionLocal()
        close_db = True

    try:
        rows = (
            db.execute(
                text("""
                    SELECT value, label, meta
                    FROM option_lists
                    WHERE list_key = :lk AND is_active = true
                    ORDER BY sort_order, label
                    """),
                {"lk": list_key},
            )
            .mappings()
            .fetchall()
        )
        items = [{"value": r["value"], "label": r["label"], "meta": r["meta"]} for r in rows]
    finally:
        if close_db:
            db.close()

    with contextlib.suppress(Exception):
        _get_redis().set(cache_key, json.dumps(items), ex=60)
    return items


def get_all_active_options(db: Session) -> dict[str, list[dict[str, Any]]]:
    """Return {list_key: [{value, label, meta}]} for all active options."""
    rows = db.execute(text("""
                SELECT list_key, value, label, meta
                FROM option_lists
                WHERE is_active = true
                ORDER BY list_key, sort_order, label
                """)).mappings().fetchall()
    grouped: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        grouped.setdefault(r["list_key"], []).append(
            {"value": r["value"], "label": r["label"], "meta": r["meta"]}
        )
    return grouped
