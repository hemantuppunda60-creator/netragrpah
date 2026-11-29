"""Organisation unit endpoints.

GET  /api/org-units/tree      – auth, nested tree of active units
GET  /api/org-units           – admin.org, paged list
POST /api/org-units           – admin.org, create unit
PATCH /api/org-units/{id}     – admin.org, edit unit
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Annotated

import structlog
from fastapi import APIRouter, Query
from pydantic import BaseModel, field_validator
from sqlalchemy import text

from app.core.audit import write_audit
from app.core.errors import AppError
from app.core.permissions import ADMIN_ORG
from app.db.models.org import OrgUnit
from app.deps import CurrentUser, DbDep, require_permission

log = structlog.get_logger()
router = APIRouter(prefix="/org-units", tags=["org"])

AdminOrgDep = require_permission(ADMIN_ORG)


# ── Tree ──────────────────────────────────────────────────────────────────────


@router.get("/tree")
def get_org_tree(current_user: CurrentUser, db: DbDep):
    """Return a nested tree of active org units (used by pickers)."""
    rows = (
        db.execute(
            text(
                "SELECT id, level, parent_id, name, code, address, lat, lng, is_active "
                "FROM org_units WHERE is_active = true ORDER BY level, name"
            )
        )
        .mappings()
        .fetchall()
    )

    nodes = {str(r["id"]): dict(r) | {"children": []} for r in rows}
    roots = []
    for node in nodes.values():
        pid = node.get("parent_id")
        if pid and str(pid) in nodes:
            nodes[str(pid)]["children"].append(node)
        else:
            roots.append(node)
    return roots


# ── List ──────────────────────────────────────────────────────────────────────


@router.get("")
def list_org_units(
    current_user: Annotated[object, AdminOrgDep],
    db: DbDep,
    level: str | None = Query(None),
    parent_id: Annotated[uuid.UUID | None, Query()] = None,
    q: str | None = Query(None),
    is_active: bool | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    conditions = ["1=1"]
    params: dict = {}
    if level:
        conditions.append("level = :level")
        params["level"] = level
    if parent_id:
        conditions.append("parent_id = :parent_id")
        params["parent_id"] = str(parent_id)
    if q:
        conditions.append("(name ILIKE :q OR code ILIKE :q)")
        params["q"] = f"%{q}%"
    if is_active is not None:
        conditions.append("is_active = :is_active")
        params["is_active"] = is_active

    where = " AND ".join(conditions)
    total = db.execute(text(f"SELECT COUNT(*) FROM org_units WHERE {where}"), params).scalar()
    offset = (page - 1) * page_size
    rows = (
        db.execute(
            text(
                f"SELECT * FROM org_units WHERE {where} ORDER BY level, name "
                f"LIMIT :lim OFFSET :off"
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


class CreateOrgUnitRequest(BaseModel):
    level: str
    parent_id: uuid.UUID | None = None
    name: str
    code: str
    address: str | None = None
    lat: float | None = None
    lng: float | None = None
    model_config = {"extra": "forbid"}

    @field_validator("code")
    @classmethod
    def _validate_code(cls, v: str) -> str:
        v = v.upper().strip()
        if not re.match(r"^[A-Z0-9]{2,10}$", v):
            raise ValueError("Code must be 2-10 uppercase letters and digits.")
        return v

    @field_validator("level")
    @classmethod
    def _validate_level(cls, v: str) -> str:
        if v not in ("state", "district", "branch"):
            raise ValueError("level must be state, district or branch.")
        return v


@router.post("", status_code=201)
def create_org_unit(
    body: CreateOrgUnitRequest,
    current_user: Annotated[object, AdminOrgDep],
    db: DbDep,
):
    from app.deps import CurrentUser as _CU  # noqa: F401

    _user = current_user  # type: ignore[assignment]

    if body.level != "state" and body.parent_id is None:
        raise AppError(400, "BAD_REQUEST", "parent_id is required for district and branch units.")
    if body.level == "state" and body.parent_id is not None:
        raise AppError(400, "BAD_REQUEST", "State units cannot have a parent.")

    # Resolve state_id and district_id
    state_id: uuid.UUID | None = None
    district_id: uuid.UUID | None = None
    if body.parent_id:
        parent = db.get(OrgUnit, body.parent_id)
        if parent is None:
            raise AppError(404, "NOT_FOUND", "Parent unit not found.")
        if body.level == "district":
            if parent.level != "state":
                raise AppError(400, "BAD_REQUEST", "District parent must be a state unit.")
            state_id = parent.id
        elif body.level == "branch":
            if parent.level == "state":
                state_id = parent.id
            elif parent.level == "district":
                state_id = parent.state_id
                district_id = parent.id
            else:
                raise AppError(400, "BAD_REQUEST", "Branch parent must be state or district.")

    unit = OrgUnit(
        level=body.level,
        parent_id=body.parent_id,
        state_id=state_id,
        district_id=district_id,
        name=body.name,
        code=body.code,
        address=body.address,
        lat=body.lat,
        lng=body.lng,
    )
    db.add(unit)
    try:
        db.flush()
    except Exception:
        db.rollback()
        raise AppError(409, "CONFLICT", f"Code '{body.code}' already exists.") from None

    write_audit(
        db,
        action="org.create",
        object_type="org_unit",
        object_id=str(unit.id),
        details={"level": body.level, "code": body.code, "name": body.name},
    )
    db.commit()
    db.refresh(unit)
    return unit


# ── Patch ─────────────────────────────────────────────────────────────────────


class PatchOrgUnitRequest(BaseModel):
    name: str | None = None
    address: str | None = None
    lat: float | None = None
    lng: float | None = None
    is_active: bool | None = None
    model_config = {"extra": "forbid"}


@router.patch("/{unit_id}")
def patch_org_unit(
    unit_id: uuid.UUID,
    body: PatchOrgUnitRequest,
    current_user: Annotated[object, AdminOrgDep],
    db: DbDep,
):
    unit = db.get(OrgUnit, unit_id)
    if unit is None:
        raise AppError(404, "NOT_FOUND", "Organisation unit not found.")

    if body.name is not None:
        unit.name = body.name
    if body.address is not None:
        unit.address = body.address
    if body.lat is not None:
        unit.lat = body.lat  # type: ignore[assignment]
    if body.lng is not None:
        unit.lng = body.lng  # type: ignore[assignment]
    if body.is_active is not None:
        unit.is_active = body.is_active
    unit.updated_at = datetime.now(tz=UTC)  # type: ignore[assignment]

    write_audit(db, action="org.update", object_type="org_unit", object_id=str(unit.id))
    db.commit()
    db.refresh(unit)
    return unit
