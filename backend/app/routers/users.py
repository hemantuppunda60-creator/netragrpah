"""User management endpoints.

GET  /api/users
POST /api/users
PATCH /api/users/{id}
POST /api/users/{id}/reset-password
POST /api/users/{id}/revoke-sessions
POST /api/users/{id}/deactivate
POST /api/users/{id}/activate
"""

from __future__ import annotations

import secrets
import string
import uuid
from datetime import UTC, datetime
from typing import Annotated

import structlog
from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import text

from app.core.audit import write_audit
from app.core.errors import AppError
from app.core.permissions import ADMIN_USERS
from app.core.security import hash_password
from app.db.models.user import User
from app.deps import CurrentUser, DbDep, require_permission

log = structlog.get_logger()
router = APIRouter(prefix="/users", tags=["users"])

AdminUsersDep = require_permission(ADMIN_USERS)


def _gen_temp_password(length: int = 16) -> str:
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*"
    return "".join(secrets.choice(alphabet) for _ in range(length))


def _serialize_user(user: User, include_temp_password: str | None = None) -> dict:
    d = {
        "id": str(user.id),
        "officer_id": user.officer_id,
        "full_name": user.full_name,
        "email": user.email,
        "rank_title": user.rank_title,
        "phone": user.phone,
        "role": user.role,
        "branch_id": str(user.branch_id) if user.branch_id else None,
        "is_active": user.is_active,
        "must_change_password": user.must_change_password,
        "totp_enabled": user.totp_enabled,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }
    if include_temp_password:
        d["temporary_password"] = include_temp_password
    return d


# ── List ──────────────────────────────────────────────────────────────────────


@router.get("")
def list_users(
    current_user: Annotated[object, AdminUsersDep],
    db: DbDep,
    role: str | None = Query(None),
    branch_id: Annotated[uuid.UUID | None, Query()] = None,
    q: str | None = Query(None),
    is_active: bool | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    conditions = ["1=1"]
    params: dict = {}
    if role:
        conditions.append("role = :role")
        params["role"] = role
    if branch_id:
        conditions.append("branch_id = :branch_id")
        params["branch_id"] = str(branch_id)
    if q:
        conditions.append("(full_name ILIKE :q OR officer_id ILIKE :q OR email ILIKE :q)")
        params["q"] = f"%{q}%"
    if is_active is not None:
        conditions.append("is_active = :is_active")
        params["is_active"] = is_active

    where = " AND ".join(conditions)
    total = db.execute(text(f"SELECT COUNT(*) FROM users WHERE {where}"), params).scalar()
    offset = (page - 1) * page_size
    rows = (
        db.execute(
            text(
                f"SELECT id, officer_id, full_name, email, rank_title, phone, role, "
                f"branch_id, is_active, must_change_password, totp_enabled, last_login_at, created_at "
                f"FROM users WHERE {where} ORDER BY created_at DESC LIMIT :lim OFFSET :off"
            ),
            params | {"lim": page_size, "off": offset},
        )
        .mappings()
        .fetchall()
    )
    return {
        "items": [dict(r) for r in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


# ── Create ────────────────────────────────────────────────────────────────────


class CreateUserRequest(BaseModel):
    officer_id: str
    full_name: str
    email: str | None = None
    rank_title: str | None = None
    phone: str | None = None
    role: str
    branch_id: uuid.UUID | None = None
    model_config = {"extra": "forbid"}


@router.post("", status_code=201)
def create_user(
    body: CreateUserRequest,
    current_user: CurrentUser,
    _: Annotated[object, AdminUsersDep],
    db: DbDep,
):
    if body.role not in (
        "station_operator",
        "investigating_officer",
        "crime_analyst",
        "administrator",
    ):
        raise AppError(400, "BAD_REQUEST", "Invalid role.")

    temp_password = _gen_temp_password()
    user = User(
        officer_id=body.officer_id,
        full_name=body.full_name,
        email=body.email,
        rank_title=body.rank_title,
        phone=body.phone,
        password_hash=hash_password(temp_password),
        role=body.role,
        branch_id=body.branch_id,
        must_change_password=True,
        created_by=current_user.id,
    )
    db.add(user)
    try:
        db.flush()
    except Exception:
        db.rollback()
        raise AppError(409, "CONFLICT", "officer_id or email already exists.") from None

    write_audit(
        db,
        action="user.create",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="user",
        object_id=str(user.id),
        details={"officer_id": body.officer_id, "role": body.role},
    )
    db.commit()
    db.refresh(user)
    return _serialize_user(user, include_temp_password=temp_password)


# ── Patch ─────────────────────────────────────────────────────────────────────


class PatchUserRequest(BaseModel):
    full_name: str | None = None
    email: str | None = None
    rank_title: str | None = None
    phone: str | None = None
    role: str | None = None
    branch_id: uuid.UUID | None = None
    model_config = {"extra": "forbid"}


@router.patch("/{user_id}")
def patch_user(
    user_id: uuid.UUID,
    body: PatchUserRequest,
    current_user: CurrentUser,
    _: Annotated[object, AdminUsersDep],
    db: DbDep,
):
    user = db.get(User, user_id)
    if user is None:
        raise AppError(404, "NOT_FOUND", "User not found.")

    bump_tv = False
    if body.full_name is not None:
        user.full_name = body.full_name
    if body.email is not None:
        user.email = body.email
    if body.rank_title is not None:
        user.rank_title = body.rank_title
    if body.phone is not None:
        user.phone = body.phone
    if body.role is not None:
        user.role = body.role
        bump_tv = True
    if body.branch_id is not None:
        user.branch_id = body.branch_id
        bump_tv = True

    if bump_tv:
        user.token_version += 1
        db.execute(text("SELECT pg_notify('user_updated', :uid)"), {"uid": str(user.id)})
        # evict cache
        try:
            import redis as _redis

            from app.config import get_settings

            r = _redis.from_url(get_settings().REDIS_URL, decode_responses=True)
            r.delete(f"user:{user.id}", f"perms:{user.role}")
        except Exception:
            pass

    user.updated_at = datetime.now(tz=UTC)  # type: ignore[assignment]
    write_audit(
        db,
        action="user.update",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="user",
        object_id=str(user.id),
    )
    db.commit()
    db.refresh(user)
    return _serialize_user(user)


# ── Reset password ────────────────────────────────────────────────────────────


@router.post("/{user_id}/reset-password")
def reset_password(
    user_id: uuid.UUID,
    current_user: CurrentUser,
    _: Annotated[object, AdminUsersDep],
    db: DbDep,
):
    user = db.get(User, user_id)
    if user is None:
        raise AppError(404, "NOT_FOUND", "User not found.")

    temp_password = _gen_temp_password()
    user.password_hash = hash_password(temp_password)
    user.must_change_password = True
    user.token_version += 1

    write_audit(
        db,
        action="user.reset_password",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="user",
        object_id=str(user.id),
    )
    db.commit()
    return {"temporary_password": temp_password}


# ── Revoke sessions ───────────────────────────────────────────────────────────


@router.post("/{user_id}/revoke-sessions", status_code=204)
def revoke_sessions(
    user_id: uuid.UUID,
    current_user: CurrentUser,
    _: Annotated[object, AdminUsersDep],
    db: DbDep,
):
    user = db.get(User, user_id)
    if user is None:
        raise AppError(404, "NOT_FOUND", "User not found.")
    db.execute(
        text(
            "UPDATE refresh_tokens SET revoked_at = now() WHERE user_id = :uid AND revoked_at IS NULL"
        ),
        {"uid": str(user_id)},
    )
    db.execute(
        text("UPDATE users SET token_version = token_version + 1 WHERE id = :uid"),
        {"uid": str(user_id)},
    )
    write_audit(
        db,
        action="user.revoke_sessions",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="user",
        object_id=str(user_id),
    )
    db.commit()
    try:
        import redis as _redis

        from app.config import get_settings

        r = _redis.from_url(get_settings().REDIS_URL, decode_responses=True)
        r.delete(f"user:{user_id}")
    except Exception:
        pass


# ── Deactivate / Activate ─────────────────────────────────────────────────────


@router.post("/{user_id}/deactivate", status_code=204)
def deactivate_user(
    user_id: uuid.UUID,
    current_user: CurrentUser,
    _: Annotated[object, AdminUsersDep],
    db: DbDep,
):
    if user_id == current_user.id:
        raise AppError(400, "BAD_REQUEST", "You cannot deactivate yourself.")
    # Check there's another active administrator
    user = db.get(User, user_id)
    if user is None:
        raise AppError(404, "NOT_FOUND", "User not found.")
    if user.role == "administrator":
        count = db.execute(
            text("SELECT COUNT(*) FROM users WHERE role = 'administrator' AND is_active = true")
        ).scalar()
        if count <= 1:
            raise AppError(400, "BAD_REQUEST", "Cannot deactivate the last active administrator.")
    user.is_active = False
    db.execute(
        text(
            "UPDATE refresh_tokens SET revoked_at = now() WHERE user_id = :uid AND revoked_at IS NULL"
        ),
        {"uid": str(user_id)},
    )
    write_audit(
        db,
        action="user.deactivate",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="user",
        object_id=str(user_id),
    )
    db.commit()


@router.post("/{user_id}/activate", status_code=204)
def activate_user(
    user_id: uuid.UUID,
    current_user: CurrentUser,
    _: Annotated[object, AdminUsersDep],
    db: DbDep,
):
    user = db.get(User, user_id)
    if user is None:
        raise AppError(404, "NOT_FOUND", "User not found.")
    user.is_active = True
    write_audit(
        db,
        action="user.update",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="user",
        object_id=str(user_id),
        details={"activated": True},
    )
    db.commit()
