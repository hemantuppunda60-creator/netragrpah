"""Setup wizard endpoints.

GET  /api/setup/status   – public, returns {needs_setup: bool}
POST /api/setup/complete – public with setup_token, creates the first administrator
"""

from __future__ import annotations

import json as _json
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.audit import write_audit
from app.core.errors import AppError
from app.core.permissions import get_default_permissions
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
)
from app.core.setup_state import get_setup_token, is_setup_done
from app.db.models.config import RolePermission
from app.db.models.user import RefreshToken, User
from app.deps import get_client_ip, get_db

log = structlog.get_logger()

router = APIRouter(prefix="/setup", tags=["setup"])

DbDep = Annotated[Session, Depends(get_db)]


class SetupCompleteRequest(BaseModel):
    setup_token: str
    org_name: str
    full_name: str
    officer_id: str
    email: str
    password: str
    timezone: str = "Asia/Kolkata"

    model_config = {"extra": "forbid"}


@router.get("/status")
def get_setup_status(db: DbDep):
    """Return whether the system still needs to be set up."""
    return {"needs_setup": not is_setup_done(db)}


@router.post("/complete")
def complete_setup(body: SetupCompleteRequest, request: Request, db: DbDep):
    """Create the first administrator and seed initial configuration."""
    if is_setup_done(db):
        raise AppError(404, "SETUP_DONE", "Setup has already been completed.")

    expected_token = get_setup_token()
    if not secrets.compare_digest(body.setup_token, expected_token):
        raise AppError(401, "AUTH_INVALID_CREDENTIALS", "Invalid setup token.")

    settings = get_settings()

    # Create administrator user
    admin = User(
        officer_id=body.officer_id,
        full_name=body.full_name,
        email=body.email,
        password_hash=hash_password(body.password),
        role="administrator",
        must_change_password=False,
    )
    db.add(admin)
    db.flush()  # get admin.id

    # Seed default permissions for all roles
    for role, keys in {
        "station_operator": get_default_permissions("station_operator"),
        "investigating_officer": get_default_permissions("investigating_officer"),
        "crime_analyst": get_default_permissions("crime_analyst"),
        "administrator": get_default_permissions("administrator"),
    }.items():
        for key in keys:
            rp = RolePermission(role=role, permission_key=key)
            db.merge(rp)

    # Seed core system settings
    _seed_settings(db, body.org_name, body.timezone)

    # Write audit row
    write_audit(
        db,
        action="setup.complete",
        user_id=admin.id,
        officer_id=admin.officer_id,
        role="administrator",
        ip=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=getattr(request.state, "request_id", None),
        details={"org_name": body.org_name},
    )

    db.commit()
    db.refresh(admin)

    # Issue tokens
    access_token, exp = create_access_token(
        sub=str(admin.id),
        role=admin.role,
        branch=None,
        tv=admin.token_version,
    )
    opaque = generate_refresh_token()
    refresh_hash = hash_refresh_token(opaque)
    rt = RefreshToken(
        user_id=admin.id,
        token_hash=refresh_hash,
        expires_at=datetime.now(tz=UTC) + timedelta(hours=settings.REFRESH_TOKEN_HOURS),
        ip=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    db.add(rt)
    db.commit()

    log.info("setup_complete", org_name=body.org_name, admin_id=str(admin.id))

    return {
        "access_token": access_token,
        "expires_in": settings.ACCESS_TOKEN_MINUTES * 60,
        "user": {
            "id": str(admin.id),
            "officer_id": admin.officer_id,
            "full_name": admin.full_name,
            "role": admin.role,
            "branch": None,
            "must_change_password": admin.must_change_password,
            "preferences": admin.preferences,
        },
        "refresh_token": opaque,  # frontend will store in HttpOnly cookie via gateway
    }


# ── Settings seed helper ──────────────────────────────────────────────────────

_DEFAULT_SETTINGS = [
    ("general.org_name", "string", "general", "Organisation name", None, None),
    ("general.default_timezone", "string", "general", "Default timezone", None, None),
    ("general.default_language", "string", "general", "Default language", None, None),
    ("general.map_tile_url", "string", "general", "Map tile URL", None, None),
    ("general.map_center", "json", "general", "Map centre [lat,lng]", None, None),
    ("general.map_zoom", "int", "general", "Map zoom", 2, 18),
    ("security.password_min_length", "int", "security", "Minimum password length", 8, 64),
    ("security.max_failed_attempts", "int", "security", "Max failed login attempts", 3, 20),
    ("security.lockout_minutes", "int", "security", "Lockout duration (minutes)", 1, 1440),
    ("security.idle_timeout_minutes", "int", "security", "Idle timeout (minutes)", 5, 120),
    ("security.access_grant_days", "int", "security", "Default access grant days", 1, 90),
    ("security.require_totp", "bool", "security", "Require TOTP for all users", None, None),
    ("security.photos_enabled", "bool", "security", "Enable person photos", None, None),
    (
        "security.mask_identifiers_in_alerts",
        "bool",
        "security",
        "Mask identifiers in alerts",
        None,
        None,
    ),
    ("ingest.max_upload_mb", "int", "ingest", "Max upload size (MB)", 1, 200),
    ("ingest.allowed_extensions", "json", "ingest", "Allowed file extensions", None, None),
    ("ingest.ocr_enabled", "bool", "ingest", "Enable OCR", None, None),
    ("ingest.entity_min_confidence", "number", "ingest", "Min entity confidence", 0, 1),
    ("ingest.timeout_seconds", "int", "ingest", "Ingest timeout (seconds)", 30, 3600),
    ("dedupe.candidate_threshold", "number", "dedupe", "Duplicate candidate threshold", 0.5, 1),
    ("dedupe.weight_name", "number", "dedupe", "Name weight", 0, 1),
    ("dedupe.weight_dob", "number", "dedupe", "DOB weight", 0, 1),
    ("dedupe.weight_identifier", "number", "dedupe", "Identifier weight", 0, 1),
    ("dedupe.weight_address", "number", "dedupe", "Address weight", 0, 1),
    ("graph.initial_nodes", "int", "graph", "Initial nodes shown", 20, 500),
    ("graph.hard_limit_nodes", "int", "graph", "Hard node limit", 200, 10000),
    ("graph.community_resolution", "number", "graph", "Louvain resolution", 0.1, 3),
    ("graph.prediction_min_score", "number", "graph", "Min prediction score", 0, 1),
    ("graph.prediction_top_n", "int", "graph", "Max predictions per case", 1, 200),
    ("ranking.weight_pagerank", "number", "ranking", "PageRank weight", 0, 1),
    ("ranking.weight_betweenness", "number", "ranking", "Betweenness weight", 0, 1),
    ("ranking.weight_shared_cases", "number", "ranking", "Shared cases weight", 0, 1),
    ("ranking.weight_flags", "number", "ranking", "Flags weight", 0, 1),
    ("ranking.top_n", "int", "ranking", "Attention list size", 3, 100),
    ("llm.enabled", "bool", "llm", "Enable LLM", None, None),
    ("llm.model", "string", "llm", "LLM model name", None, None),
    ("llm.temperature", "number", "llm", "LLM temperature", 0, 1),
    ("llm.max_tokens", "int", "llm", "LLM max tokens", 100, 4000),
    (
        "notifications.retention_days",
        "int",
        "notifications",
        "Notification retention days",
        7,
        3650,
    ),
]

_DEFAULT_VALUES: dict[str, object] = {
    "general.org_name": "",
    "general.default_timezone": "Asia/Kolkata",
    "general.default_language": "en",
    "general.map_tile_url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    "general.map_center": [20.5937, 78.9629],
    "general.map_zoom": 5,
    "security.password_min_length": 12,
    "security.max_failed_attempts": 5,
    "security.lockout_minutes": 15,
    "security.idle_timeout_minutes": 15,
    "security.access_grant_days": 7,
    "security.require_totp": False,
    "security.photos_enabled": False,
    "security.mask_identifiers_in_alerts": True,
    "ingest.max_upload_mb": 25,
    "ingest.allowed_extensions": [
        "pdf",
        "docx",
        "txt",
        "csv",
        "xlsx",
        "json",
        "jpg",
        "jpeg",
        "png",
    ],
    "ingest.ocr_enabled": True,
    "ingest.entity_min_confidence": 0.5,
    "ingest.timeout_seconds": 300,
    "dedupe.candidate_threshold": 0.75,
    "dedupe.weight_name": 0.45,
    "dedupe.weight_dob": 0.20,
    "dedupe.weight_identifier": 0.25,
    "dedupe.weight_address": 0.10,
    "graph.initial_nodes": 150,
    "graph.hard_limit_nodes": 2000,
    "graph.community_resolution": 1.0,
    "graph.prediction_min_score": 0.35,
    "graph.prediction_top_n": 20,
    "ranking.weight_pagerank": 0.35,
    "ranking.weight_betweenness": 0.25,
    "ranking.weight_shared_cases": 0.20,
    "ranking.weight_flags": 0.20,
    "ranking.top_n": 10,
    "llm.enabled": False,
    "llm.model": "",
    "llm.temperature": 0.2,
    "llm.max_tokens": 800,
    "notifications.retention_days": 90,
}


def _seed_settings(db: Session, org_name: str, tz: str) -> None:
    from sqlalchemy import text as _text

    for key, vtype, group, label, minv, maxv in _DEFAULT_SETTINGS:
        default = _DEFAULT_VALUES.get(key)
        if key == "general.org_name":
            default = org_name
        elif key == "general.default_timezone":
            default = tz

        db.execute(
            _text("""
                INSERT INTO system_settings (key, value, value_type, group_name, label, min_value, max_value)
                VALUES (:key, :value, :vtype, :group, :label, :minv, :maxv)
                ON CONFLICT (key) DO NOTHING
                """),
            {
                "key": key,
                "value": _json.dumps(default),
                "vtype": vtype,
                "group": group,
                "label": label,
                "minv": minv,
                "maxv": maxv,
            },
        )
