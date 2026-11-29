"""Setup state helpers: detect whether the system has been initialised."""

from __future__ import annotations

import os
import secrets

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings

_GENERATED_TOKEN: str | None = None


def is_setup_done(db: Session) -> bool:
    """Return True if at least one administrator exists in the database."""
    result = db.execute(
        text("SELECT 1 FROM users WHERE role = 'administrator' AND is_active = true LIMIT 1")
    ).fetchone()
    return result is not None


def get_setup_token() -> str:
    """Return the SETUP_TOKEN from settings (or a generated one cached in-process)."""
    global _GENERATED_TOKEN
    settings = get_settings()
    if settings.SETUP_TOKEN:
        return settings.SETUP_TOKEN
    env_token = os.environ.get("SETUP_TOKEN")
    if env_token:
        return env_token
    if _GENERATED_TOKEN is None:
        _GENERATED_TOKEN = secrets.token_urlsafe(32)
    return _GENERATED_TOKEN
