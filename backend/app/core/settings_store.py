"""Runtime settings store – reads system_settings from DB with Redis cache."""

from __future__ import annotations

import contextlib
import json
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import AppError

_CACHE_KEY = "settings:all"


def _get_redis():
    import redis as _redis

    return _redis.from_url(get_settings().REDIS_URL, decode_responses=True)


def evict_settings_cache() -> None:
    """Drop cached settings in Redis."""
    with contextlib.suppress(Exception):
        _get_redis().delete(_CACHE_KEY)


def get_all_settings(db: Session | None = None) -> dict[str, Any]:
    """Return {key: value} for all system settings."""
    try:
        cached = _get_redis().get(_CACHE_KEY)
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
        rows = db.execute(text("SELECT key, value FROM system_settings")).fetchall()
        data = {r[0]: r[1] for r in rows}
    finally:
        if close_db:
            db.close()

    with contextlib.suppress(Exception):
        _get_redis().set(_CACHE_KEY, json.dumps(data), ex=60)
    return data


def get_setting(key: str, default: Any = None, db: Session | None = None) -> Any:
    """Return the current value of a system setting."""
    return get_all_settings(db).get(key, default)


def validate_setting_value(
    value: Any,
    value_type: str,
    min_value: float | None,
    max_value: float | None,
) -> Any:
    """Validate and coerce a setting value against its declared type and bounds."""
    if value_type == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            raise AppError(422, "VALIDATION_ERROR", "Value must be an integer.")
        if min_value is not None and value < float(min_value):
            raise AppError(422, "VALIDATION_ERROR", f"Value must be >= {int(min_value)}.")
        if max_value is not None and value > float(max_value):
            raise AppError(422, "VALIDATION_ERROR", f"Value must be <= {int(max_value)}.")
        return value
    if value_type == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise AppError(422, "VALIDATION_ERROR", "Value must be a number.")
        if min_value is not None and float(value) < float(min_value):
            raise AppError(422, "VALIDATION_ERROR", f"Value must be >= {min_value}.")
        if max_value is not None and float(value) > float(max_value):
            raise AppError(422, "VALIDATION_ERROR", f"Value must be <= {max_value}.")
        return float(value)
    if value_type == "bool":
        if not isinstance(value, bool):
            raise AppError(422, "VALIDATION_ERROR", "Value must be a boolean.")
        return value
    if value_type == "string":
        if not isinstance(value, str):
            raise AppError(422, "VALIDATION_ERROR", "Value must be a string.")
        return value
    if value_type == "json":
        return value
    return value


def set_setting(
    db: Session,
    key: str,
    value: Any,
    actor_id: uuid.UUID | str | None,
) -> tuple[Any, Any]:
    """Update a system setting and record a history row. Returns (old_value, new_value)."""
    row = (
        db.execute(
            text(
                "SELECT value, value_type, min_value, max_value FROM system_settings WHERE key = :k"
            ),
            {"k": key},
        )
        .mappings()
        .fetchone()
    )
    if row is None:
        raise AppError(404, "NOT_FOUND", f"Unknown setting '{key}'.")

    validated = validate_setting_value(value, row["value_type"], row["min_value"], row["max_value"])
    old_val = row["value"]

    db.execute(
        text("""
            UPDATE system_settings
            SET value = :val, updated_by = :actor, updated_at = now()
            WHERE key = :k
            """),
        {
            "k": key,
            "val": json.dumps(validated),
            "actor": str(actor_id) if actor_id else None,
        },
    )
    db.execute(
        text("""
            INSERT INTO system_settings_history (key, old_value, new_value, changed_by)
            VALUES (:k, :old_v, :new_v, :actor)
            """),
        {
            "k": key,
            "old_v": json.dumps(old_val),
            "new_v": json.dumps(validated),
            "actor": str(actor_id) if actor_id else None,
        },
    )
    evict_settings_cache()
    return old_val, validated
