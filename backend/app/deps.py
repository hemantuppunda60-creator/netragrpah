"""FastAPI dependency injectors for M-1.

Provides:
  - get_db      – yields a SQLAlchemy session
  - get_current_user – decodes JWT, loads user, checks active/tv
  - require_permission(key) – returns a dependency that enforces a permission
"""

from __future__ import annotations

import ipaddress
import json
import uuid
from typing import Annotated

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import AppError
from app.core.security import decode_access_token
from app.db.models.user import User
from app.db.session import SessionLocal

_bearer = HTTPBearer(auto_error=False)


# ── Database ──────────────────────────────────────────────────────────────────


def get_db():
    """Yield a SQLAlchemy session and close it after the request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


DbDep = Annotated[Session, Depends(get_db)]


# ── Authentication ────────────────────────────────────────────────────────────


def _get_redis():
    """Return a Redis client (lazy import to avoid circular deps)."""
    import redis as _redis

    settings = get_settings()
    return _redis.from_url(settings.REDIS_URL, decode_responses=True)


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: DbDep,
) -> User:
    """Decode the Bearer JWT and load the user from DB (cached in Redis 30s)."""
    if credentials is None:
        raise AppError(401, "AUTH_TOKEN_INVALID", "Authentication required.")

    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.ExpiredSignatureError:
        raise AppError(401, "AUTH_TOKEN_INVALID", "Token has expired.") from None
    except jwt.PyJWTError:
        raise AppError(401, "AUTH_TOKEN_INVALID", "Invalid token.") from None

    if payload.get("scope") != "access":
        raise AppError(401, "AUTH_TOKEN_INVALID", "Invalid token scope.")

    user_id: str = payload["sub"]
    tv: int = payload.get("tv", -1)

    # Try Redis cache first
    cache_key = f"user:{user_id}"
    try:
        r = _get_redis()
        cached = r.get(cache_key)
        if cached:
            data = json.loads(cached)
            if data.get("token_version") != tv:
                raise AppError(401, "AUTH_TOKEN_INVALID", "Session has been revoked.")
            if not data.get("is_active"):
                raise AppError(401, "AUTH_TOKEN_INVALID", "Account is inactive.")
            # Build a minimal User-like object from cache
            user = User()
            for k, v in data.items():
                if hasattr(user, k):
                    if k in ("id", "branch_id", "created_by") and v:
                        setattr(user, k, uuid.UUID(v))
                    else:
                        setattr(user, k, v)
            return user
    except AppError:
        raise
    except Exception:
        pass  # Redis down → fall through to DB

    # DB lookup
    user = db.get(User, uuid.UUID(user_id))
    if user is None or not user.is_active:
        raise AppError(401, "AUTH_TOKEN_INVALID", "User not found or inactive.")
    if user.token_version != tv:
        raise AppError(401, "AUTH_TOKEN_INVALID", "Session has been revoked.")

    # Populate Redis cache (30 s TTL)
    try:
        r = _get_redis()
        cache_data = {
            "id": str(user.id),
            "officer_id": user.officer_id,
            "full_name": user.full_name,
            "role": user.role,
            "branch_id": str(user.branch_id) if user.branch_id else None,
            "is_active": user.is_active,
            "token_version": user.token_version,
            "must_change_password": user.must_change_password,
            "totp_enabled": user.totp_enabled,
            "preferences": user.preferences,
        }
        r.set(cache_key, json.dumps(cache_data), ex=30)
    except Exception:
        pass

    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


# ── Authorisation ─────────────────────────────────────────────────────────────


def _load_granted_keys(role: str, db: Session) -> set[str]:
    """Load this role's granted permissions from role_permissions (or Redis cache)."""
    cache_key = f"perms:{role}"
    try:
        r = _get_redis()
        cached = r.get(cache_key)
        if cached:
            return set(json.loads(cached))
    except Exception:
        pass

    rows = db.execute(
        text("SELECT permission_key FROM role_permissions WHERE role = :role"),
        {"role": role},
    ).fetchall()
    keys = {r[0] for r in rows}

    try:
        r = _get_redis()
        r.set(cache_key, json.dumps(list(keys)), ex=60)
    except Exception:
        pass

    return keys


def require_permission(key: str):
    """Return a FastAPI dependency that enforces the given permission key."""

    def _check(user: CurrentUser, db: DbDep) -> User:
        granted = _load_granted_keys(user.role, db)
        if key not in granted:
            raise AppError(403, "FORBIDDEN", f"Permission '{key}' required.")
        return user

    return Depends(_check)


def get_client_ip(request: Request) -> str | None:
    """Return the real client IP (supporting Cloudflare/Nginx forwarding headers)."""
    candidates: list[str] = []
    cf_ip = request.headers.get("cf-connecting-ip")
    if cf_ip:
        candidates.append(cf_ip.strip())
    xff = request.headers.get("x-forwarded-for")
    if xff:
        candidates.extend(part.strip() for part in xff.split(",") if part.strip())
    x_real = request.headers.get("x-real-ip")
    if x_real:
        candidates.append(x_real.strip())
    if request.client and request.client.host:
        candidates.append(request.client.host.strip())

    for cand in candidates:
        try:
            ipaddress.ip_address(cand)
            return cand
        except ValueError:
            continue
    return None


def require_password_changed(user: CurrentUser) -> User:
    """Reject the request if the user must change their password first."""
    if user.must_change_password:
        raise AppError(
            403,
            "PASSWORD_CHANGE_REQUIRED",
            "You must change your password before continuing.",
        )
    return user
