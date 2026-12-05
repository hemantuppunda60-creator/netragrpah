"""Authentication endpoints.

POST /api/auth/login
POST /api/auth/mfa
POST /api/auth/refresh
POST /api/auth/logout
GET  /api/auth/me
POST /api/auth/password
POST /api/auth/totp/setup
POST /api/auth/totp/enable
POST /api/auth/totp/disable
PATCH /api/auth/preferences
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import structlog
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.audit import write_audit
from app.core.errors import AppError
from app.core.security import (
    create_access_token,
    create_mfa_token,
    decode_access_token,
    generate_refresh_token,
    generate_totp_secret,
    get_totp_uri,
    hash_password,
    hash_refresh_token,
    verify_password,
    verify_totp,
)
from app.db.models.user import RefreshToken, User
from app.deps import CurrentUser, get_client_ip, get_db

log = structlog.get_logger()

router = APIRouter(prefix="/auth", tags=["auth"])
DbDep = Annotated[Session, Depends(get_db)]


# ── Helpers ───────────────────────────────────────────────────────────────────


def _set_refresh_cookie(response: Response, token: str, max_age: int) -> None:
    response.set_cookie(
        key="refresh_token",
        value=token,
        httponly=True,
        samesite="strict",
        path="/api/auth",
        max_age=max_age,
        secure=False,  # set True in production via nginx TLS
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(key="refresh_token", path="/api/auth")


def _evict_user_cache(user_id: str) -> None:
    try:
        import redis as _redis

        settings = get_settings()
        r = _redis.from_url(settings.REDIS_URL, decode_responses=True)
        r.delete(f"user:{user_id}")
    except Exception:
        pass


def _user_response(user: User, permissions: list[str], settings_dict: dict) -> dict:
    return {
        "id": str(user.id),
        "officer_id": user.officer_id,
        "full_name": user.full_name,
        "role": user.role,
        "branch": None,  # will be enriched in GET /me with branch query
        "must_change_password": user.must_change_password,
        "preferences": user.preferences,
        "permissions": permissions,
        "settings": settings_dict,
    }


def _load_permissions(role: str, db: Session) -> list[str]:
    rows = db.execute(
        text("SELECT permission_key FROM role_permissions WHERE role = :role"),
        {"role": role},
    ).fetchall()
    return sorted(r[0] for r in rows)


def _load_public_settings(db: Session) -> dict[str, Any]:
    rows = db.execute(
        text(
            "SELECT key, value FROM system_settings WHERE key IN "
            "('general.org_name','security.idle_timeout_minutes',"
            "'general.default_language','general.default_timezone',"
            "'security.photos_enabled','general.map_tile_url',"
            "'general.map_center','general.map_zoom','llm.enabled')"
        )
    ).fetchall()
    result: dict[str, Any] = {}
    for key, val in rows:
        short = key.split(".", 1)[1]
        result[short] = val
    return result


# ── Login ─────────────────────────────────────────────────────────────────────


class LoginRequest(BaseModel):
    branch_code: str | None = None
    officer_id: str
    password: str
    model_config = {"extra": "forbid"}


@router.post("/login")
def login(body: LoginRequest, request: Request, response: Response, db: DbDep):
    settings = get_settings()

    user = (
        db.execute(
            text("SELECT * FROM users WHERE officer_id = :oid LIMIT 1"),
            {"oid": body.officer_id},
        )
        .mappings()
        .fetchone()
    )

    def _fail(action: str = "auth.login_failed", details: dict | None = None) -> None:
        if user:
            db.execute(
                text(
                    "UPDATE users SET failed_attempts = failed_attempts + 1,"
                    " locked_until = CASE WHEN failed_attempts + 1 >= :max THEN"
                    " now() + :lock_interval ELSE locked_until END"
                    " WHERE id = :uid"
                ),
                {
                    "max": 5,
                    "lock_interval": timedelta(minutes=15),
                    "uid": user["id"],
                },
            )
        write_audit(
            db,
            action=action,
            outcome="denied",
            officer_id=body.officer_id,
            ip=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
            request_id=getattr(request.state, "request_id", None),
            details=details or {},
        )
        db.commit()
        raise AppError(401, "AUTH_INVALID_CREDENTIALS", "Username or password is not correct.")

    if user is None or not user["is_active"]:
        _fail()

    # Check lockout
    locked_until = user["locked_until"]
    if locked_until and locked_until > datetime.now(tz=UTC):
        remaining = int((locked_until - datetime.now(tz=UTC)).total_seconds() / 60) + 1
        write_audit(
            db,
            action="auth.login_failed",
            outcome="denied",
            officer_id=body.officer_id,
            ip=get_client_ip(request),
            details={"reason": "locked"},
        )
        db.commit()
        raise AppError(
            423,
            "AUTH_LOCKED",
            "Account is locked.",
            {"locked_until": locked_until.isoformat(), "minutes_remaining": remaining},
        )

    # Verify password
    if not verify_password(body.password, user["password_hash"]):
        _fail()

    # Reset failed attempts on success
    db.execute(
        text("UPDATE users SET failed_attempts = 0, last_login_at = now() WHERE id = :uid"),
        {"uid": user["id"]},
    )

    user_obj = db.get(User, user["id"])
    assert user_obj is not None

    # TOTP required?
    require_totp = db.execute(
        text("SELECT value FROM system_settings WHERE key = 'security.require_totp'")
    ).scalar()
    need_totp = user_obj.totp_enabled or (require_totp and json.loads(str(require_totp)))

    if need_totp:
        mfa_token = create_mfa_token(sub=str(user_obj.id))
        db.commit()
        return {"mfa_required": True, "mfa_token": mfa_token}

    # Issue tokens
    access_token, exp = create_access_token(
        sub=str(user_obj.id),
        role=user_obj.role,
        branch=str(user_obj.branch_id) if user_obj.branch_id else None,
        tv=user_obj.token_version,
    )
    opaque = generate_refresh_token()
    rt = RefreshToken(
        user_id=user_obj.id,
        token_hash=hash_refresh_token(opaque),
        expires_at=datetime.now(tz=UTC) + timedelta(hours=settings.REFRESH_TOKEN_HOURS),
        ip=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    db.add(rt)

    write_audit(
        db,
        action="auth.login",
        user_id=user_obj.id,
        officer_id=user_obj.officer_id,
        role=user_obj.role,
        ip=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()

    _set_refresh_cookie(response, opaque, settings.REFRESH_TOKEN_HOURS * 3600)
    permissions = _load_permissions(user_obj.role, db)
    pub_settings = _load_public_settings(db)

    return {
        "access_token": access_token,
        "expires_in": settings.ACCESS_TOKEN_MINUTES * 60,
        "user": _user_response(user_obj, permissions, pub_settings),
    }


# ── MFA ───────────────────────────────────────────────────────────────────────


class MFARequest(BaseModel):
    mfa_token: str
    code: str
    model_config = {"extra": "forbid"}


@router.post("/mfa")
def verify_mfa(body: MFARequest, request: Request, response: Response, db: DbDep):
    import jwt as _jwt

    settings = get_settings()
    try:
        payload = decode_access_token(body.mfa_token)
    except _jwt.PyJWTError:
        raise AppError(401, "AUTH_MFA_INVALID", "Invalid MFA token.") from None
    if payload.get("scope") != "mfa":
        raise AppError(401, "AUTH_MFA_INVALID", "Invalid MFA token scope.")

    user_obj = db.get(User, uuid.UUID(payload["sub"]))
    if user_obj is None or not user_obj.is_active:
        raise AppError(401, "AUTH_MFA_INVALID", "User not found.")

    is_dev = settings.APP_ENV == "development" and settings.DEMO_MODE
    if not user_obj.totp_secret or not verify_totp(
        user_obj.totp_secret, body.code, demo_mode=is_dev
    ):
        raise AppError(401, "AUTH_MFA_INVALID", "Invalid one-time code.")

    access_token, _ = create_access_token(
        sub=str(user_obj.id),
        role=user_obj.role,
        branch=str(user_obj.branch_id) if user_obj.branch_id else None,
        tv=user_obj.token_version,
    )
    opaque = generate_refresh_token()
    rt = RefreshToken(
        user_id=user_obj.id,
        token_hash=hash_refresh_token(opaque),
        expires_at=datetime.now(tz=UTC) + timedelta(hours=settings.REFRESH_TOKEN_HOURS),
        ip=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    db.add(rt)
    write_audit(db, action="auth.mfa", user_id=user_obj.id, officer_id=user_obj.officer_id)
    db.commit()

    _set_refresh_cookie(response, opaque, settings.REFRESH_TOKEN_HOURS * 3600)
    permissions = _load_permissions(user_obj.role, db)
    pub_settings = _load_public_settings(db)
    return {
        "access_token": access_token,
        "expires_in": settings.ACCESS_TOKEN_MINUTES * 60,
        "user": _user_response(user_obj, permissions, pub_settings),
    }


# ── Refresh ───────────────────────────────────────────────────────────────────


@router.post("/refresh")
def refresh_token(request: Request, response: Response, db: DbDep):
    settings = get_settings()
    opaque = request.cookies.get("refresh_token")
    if not opaque:
        raise AppError(401, "AUTH_TOKEN_INVALID", "No refresh token.")

    token_hash = hash_refresh_token(opaque)
    rt = (
        db.execute(
            text("SELECT * FROM refresh_tokens WHERE token_hash = :h LIMIT 1"),
            {"h": token_hash},
        )
        .mappings()
        .fetchone()
    )

    if rt is None or rt["revoked_at"] is not None:
        # Revoke all tokens for this user (token reuse detected)
        if rt:
            db.execute(
                text(
                    "UPDATE refresh_tokens SET revoked_at = now() WHERE user_id = :uid AND revoked_at IS NULL"
                ),
                {"uid": rt["user_id"]},
            )
            db.execute(
                text("UPDATE users SET token_version = token_version + 1 WHERE id = :uid"),
                {"uid": rt["user_id"]},
            )
            _evict_user_cache(str(rt["user_id"]))
        db.commit()
        raise AppError(401, "AUTH_TOKEN_INVALID", "Refresh token reused or invalid.")

    if rt["expires_at"] < datetime.now(tz=UTC):
        raise AppError(401, "AUTH_TOKEN_INVALID", "Refresh token expired.")

    user_obj = db.get(User, rt["user_id"])
    if user_obj is None or not user_obj.is_active:
        raise AppError(401, "AUTH_TOKEN_INVALID", "User inactive.")

    # Rotate: revoke old, issue new
    db.execute(
        text("UPDATE refresh_tokens SET revoked_at = now() WHERE id = :id"),
        {"id": rt["id"]},
    )
    new_opaque = generate_refresh_token()
    new_rt = RefreshToken(
        user_id=user_obj.id,
        token_hash=hash_refresh_token(new_opaque),
        expires_at=datetime.now(tz=UTC) + timedelta(hours=settings.REFRESH_TOKEN_HOURS),
        ip=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    db.add(new_rt)
    db.commit()

    access_token, _ = create_access_token(
        sub=str(user_obj.id),
        role=user_obj.role,
        branch=str(user_obj.branch_id) if user_obj.branch_id else None,
        tv=user_obj.token_version,
    )
    _set_refresh_cookie(response, new_opaque, settings.REFRESH_TOKEN_HOURS * 3600)
    return {"access_token": access_token, "expires_in": settings.ACCESS_TOKEN_MINUTES * 60}


# ── Logout ────────────────────────────────────────────────────────────────────


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, current_user: CurrentUser, db: DbDep):
    opaque = request.cookies.get("refresh_token")
    if opaque:
        token_hash = hash_refresh_token(opaque)
        db.execute(
            text("UPDATE refresh_tokens SET revoked_at = now() WHERE token_hash = :h"),
            {"h": token_hash},
        )
    write_audit(
        db, action="auth.logout", user_id=current_user.id, officer_id=current_user.officer_id
    )
    db.commit()
    _evict_user_cache(str(current_user.id))
    _clear_refresh_cookie(response)


# ── Me ────────────────────────────────────────────────────────────────────────


@router.get("/me")
def get_me(current_user: CurrentUser, db: DbDep):
    permissions = _load_permissions(current_user.role, db)
    pub_settings = _load_public_settings(db)
    branch = None
    if current_user.branch_id:
        row = (
            db.execute(
                text("SELECT id, name, code FROM org_units WHERE id = :id"),
                {"id": str(current_user.branch_id)},
            )
            .mappings()
            .fetchone()
        )
        if row:
            branch = {"id": str(row["id"]), "name": row["name"], "code": row["code"]}
    return {
        "user": {
            "id": str(current_user.id),
            "officer_id": current_user.officer_id,
            "full_name": current_user.full_name,
            "role": current_user.role,
            "branch": branch,
            "must_change_password": current_user.must_change_password,
            "preferences": current_user.preferences,
        },
        "permissions": permissions,
        "settings": pub_settings,
        "llm_enabled": bool(get_settings().llm_enabled and pub_settings.get("llm.enabled", False)),
    }


# ── Password change ───────────────────────────────────────────────────────────


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str
    model_config = {"extra": "forbid"}


@router.post("/password", status_code=204)
def change_password(
    body: PasswordChangeRequest, current_user: CurrentUser, request: Request, db: DbDep
):
    user_obj = db.get(User, current_user.id)
    assert user_obj is not None
    if not verify_password(body.current_password, user_obj.password_hash):
        raise AppError(401, "AUTH_INVALID_CREDENTIALS", "Current password is incorrect.")
    user_obj.password_hash = hash_password(body.new_password)
    user_obj.must_change_password = False
    # Revoke all other sessions
    db.execute(
        text(
            "UPDATE refresh_tokens SET revoked_at = now() WHERE user_id = :uid AND revoked_at IS NULL"
        ),
        {"uid": user_obj.id},
    )
    db.execute(
        text("UPDATE users SET token_version = token_version + 1 WHERE id = :uid"),
        {"uid": user_obj.id},
    )
    write_audit(
        db, action="auth.password_change", user_id=user_obj.id, officer_id=user_obj.officer_id
    )
    db.commit()
    _evict_user_cache(str(user_obj.id))


# ── TOTP ──────────────────────────────────────────────────────────────────────


@router.post("/totp/setup")
def totp_setup(current_user: CurrentUser, db: DbDep):
    secret = generate_totp_secret()
    user_obj = db.get(User, current_user.id)
    assert user_obj is not None
    user_obj.totp_secret = secret
    db.commit()
    return {"secret": secret, "otpauth_url": get_totp_uri(secret, current_user.officer_id)}


class TOTPCodeRequest(BaseModel):
    code: str
    model_config = {"extra": "forbid"}


@router.post("/totp/enable", status_code=204)
def totp_enable(body: TOTPCodeRequest, current_user: CurrentUser, db: DbDep):
    user_obj = db.get(User, current_user.id)
    assert user_obj is not None
    if not user_obj.totp_secret:
        raise AppError(400, "BAD_REQUEST", "Call /totp/setup first.")
    settings = get_settings()
    is_dev = settings.APP_ENV == "development" and settings.DEMO_MODE
    if not verify_totp(user_obj.totp_secret, body.code, demo_mode=is_dev):
        raise AppError(401, "AUTH_MFA_INVALID", "Invalid code.")
    user_obj.totp_enabled = True
    write_audit(
        db,
        action="auth.mfa",
        user_id=user_obj.id,
        officer_id=user_obj.officer_id,
        details={"event": "enabled"},
    )
    db.commit()


class TOTPDisableRequest(BaseModel):
    password: str
    model_config = {"extra": "forbid"}


@router.post("/totp/disable", status_code=204)
def totp_disable(body: TOTPDisableRequest, current_user: CurrentUser, db: DbDep):
    get_settings()
    require_totp = db.execute(
        text("SELECT value FROM system_settings WHERE key = 'security.require_totp'")
    ).scalar()
    if require_totp and json.loads(str(require_totp)):
        raise AppError(403, "FORBIDDEN", "TOTP is required by policy.")
    user_obj = db.get(User, current_user.id)
    assert user_obj is not None
    if not verify_password(body.password, user_obj.password_hash):
        raise AppError(401, "AUTH_INVALID_CREDENTIALS", "Invalid password.")
    user_obj.totp_enabled = False
    user_obj.totp_secret = None
    db.commit()


# ── Preferences ───────────────────────────────────────────────────────────────


class PreferencesRequest(BaseModel):
    theme: str | None = None
    language: str | None = None
    collapsed_widgets: list[str] | None = None
    model_config = {"extra": "forbid"}


@router.patch("/preferences")
def update_preferences(body: PreferencesRequest, current_user: CurrentUser, db: DbDep):
    user_obj = db.get(User, current_user.id)
    assert user_obj is not None
    prefs: dict = dict(user_obj.preferences or {})
    if body.theme is not None:
        prefs["theme"] = body.theme
    if body.language is not None:
        prefs["language"] = body.language
    if body.collapsed_widgets is not None:
        prefs["collapsed_widgets"] = body.collapsed_widgets
    user_obj.preferences = prefs
    db.commit()
    db.refresh(user_obj)
    return {"preferences": user_obj.preferences}
