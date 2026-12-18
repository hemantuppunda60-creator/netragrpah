"""Dynamic configuration endpoints (spec §9.4)."""

from __future__ import annotations

import json
import re
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, field_validator
from sqlalchemy import text

from app.config import get_settings
from app.core.audit import write_audit
from app.core.errors import AppError
from app.core.events import write_change_event
from app.core.option_store import evict_options_cache, get_all_active_options
from app.core.permissions import (
    ADMIN_CONFIG,
    ADMIN_DASHBOARDS,
    ADMIN_PERMISSIONS,
    ALL_PERMISSIONS,
)
from app.core.settings_store import set_setting
from app.deps import CurrentUser, DbDep, get_client_ip, require_permission

router = APIRouter(prefix="/config", tags=["config"])

AdminConfigDep = require_permission(ADMIN_CONFIG)
AdminPermDep = require_permission(ADMIN_PERMISSIONS)
AdminDashDep = require_permission(ADMIN_DASHBOARDS)

ROLES = ["station_operator", "investigating_officer", "crime_analyst", "administrator"]

WIDGET_CATALOGUE: list[dict[str, Any]] = [
    {
        "key": "onboarding_checklist",
        "title": "Setup checklist",
        "allowed_sizes": ["lg"],
        "required_permission": "admin.config",
    },
    {
        "key": "kpi_cases",
        "title": "Cases KPI",
        "allowed_sizes": ["sm", "md"],
        "required_permission": "case.read",
    },
    {
        "key": "kpi_registry",
        "title": "Registry KPI",
        "allowed_sizes": ["sm", "md"],
        "required_permission": "registry.read",
    },
    {
        "key": "kpi_alerts",
        "title": "Alerts KPI",
        "allowed_sizes": ["sm", "md"],
        "required_permission": "alerts.view",
    },
    {
        "key": "my_cases",
        "title": "My recent cases",
        "allowed_sizes": ["md", "lg"],
        "required_permission": "case.read",
    },
    {
        "key": "recent_activity",
        "title": "Recent activity",
        "allowed_sizes": ["md", "lg"],
        "required_permission": "case.read",
    },
    {
        "key": "attention_people",
        "title": "Attention ranking",
        "allowed_sizes": ["md", "lg"],
        "required_permission": "analysis.view_advanced",
    },
    {
        "key": "flagged_patterns",
        "title": "Flagged patterns",
        "allowed_sizes": ["md", "lg"],
        "required_permission": "flags.review",
    },
    {
        "key": "cases_by_status",
        "title": "Cases by status",
        "allowed_sizes": ["md"],
        "required_permission": None,
    },
    {
        "key": "crimes_over_time",
        "title": "Crimes over time",
        "allowed_sizes": ["md", "lg"],
        "required_permission": "trends.view",
    },
    {
        "key": "crime_types",
        "title": "Crime types",
        "allowed_sizes": ["md"],
        "required_permission": "trends.view",
    },
    {
        "key": "hotspot_mini",
        "title": "Hotspot map",
        "allowed_sizes": ["md", "lg"],
        "required_permission": "hotspots.view",
    },
    {
        "key": "ingest_queue",
        "title": "Ingest queue",
        "allowed_sizes": ["md", "lg"],
        "required_permission": "evidence.read",
    },
    {
        "key": "import_jobs",
        "title": "Recent imports",
        "allowed_sizes": ["md", "lg"],
        "required_permission": "admin.import",
    },
    {
        "key": "system_health",
        "title": "System health",
        "allowed_sizes": ["md"],
        "required_permission": "admin.health",
    },
    {
        "key": "audit_recent",
        "title": "Recent audit entries",
        "allowed_sizes": ["md", "lg"],
        "required_permission": "audit.view",
    },
    {
        "key": "assistant_shortcut",
        "title": "Assistant shortcuts",
        "allowed_sizes": ["md"],
        "required_permission": "chat.use",
    },
    {
        "key": "my_tasks",
        "title": "My tasks",
        "allowed_sizes": ["md", "lg"],
        "required_permission": "task.update",
    },
    {
        "key": "task_status_counts",
        "title": "Task status counts",
        "allowed_sizes": ["md", "lg"],
        "required_permission": "task.stats_view",
    },
]

_WIDGET_BY_KEY = {w["key"]: w for w in WIDGET_CATALOGUE}


# ── Public config (auth) ──────────────────────────────────────────────────────


@router.get("/public")
def get_public_config(current_user: CurrentUser, db: DbDep) -> dict[str, Any]:
    """Return active option lists and role-visible custom field definitions."""
    options = get_all_active_options(db)
    fields_rows = db.execute(text("""
                SELECT id, entity, key, label, field_type, choices, is_required,
                       CAST(view_roles AS text[]) AS view_roles,
                       CAST(edit_roles AS text[]) AS edit_roles,
                       sort_order
                FROM custom_field_defs
                WHERE is_active = true
                ORDER BY entity, sort_order, label
                """)).mappings().fetchall()
    custom_fields: dict[str, list[dict[str, Any]]] = {"person": [], "case": []}
    for r in fields_rows:
        view_roles = list(r["view_roles"] or [])
        if not view_roles or current_user.role in view_roles:
            custom_fields[r["entity"]].append(
                {
                    "id": str(r["id"]),
                    "key": r["key"],
                    "label": r["label"],
                    "field_type": r["field_type"],
                    "choices": r["choices"],
                    "is_required": r["is_required"],
                    "editable": not r["edit_roles"] or current_user.role in list(r["edit_roles"]),
                }
            )
    return {
        "option_lists": options,
        "custom_fields": custom_fields,
        "relationship_types": options.get("relationship_type", []),
    }


@router.get("/options/{list_key}")
def get_options_for_list(
    list_key: str,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    """Return active option items for a single list key."""
    _ = current_user
    options = get_all_active_options(db)
    return {"items": options.get(list_key, [])}


# ── Settings ──────────────────────────────────────────────────────────────────


@router.get("/settings")
def list_settings(
    _: Annotated[object, AdminConfigDep],
    db: DbDep,
) -> dict[str, list[dict[str, Any]]]:
    rows = db.execute(text("""
                SELECT key, value, value_type, min_value, max_value,
                       group_name, label, description, updated_at
                FROM system_settings
                ORDER BY group_name, key
                """)).mappings().fetchall()
    grouped: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        item = dict(r)
        if item["min_value"] is not None:
            item["min_value"] = float(item["min_value"])
        if item["max_value"] is not None:
            item["max_value"] = float(item["max_value"])
        grouped.setdefault(r["group_name"], []).append(item)
    return grouped


class UpdateSettingsRequest(BaseModel):
    values: dict[str, Any]
    model_config = {"extra": "forbid"}


@router.put("/settings")
def update_settings(
    body: UpdateSettingsRequest,
    request: Request,
    current_user: CurrentUser,
    _: Annotated[object, AdminConfigDep],
    db: DbDep,
) -> dict[str, Any]:
    changes: dict[str, dict[str, Any]] = {}
    for key, val in body.values.items():
        old_v, new_v = set_setting(db, key, val, current_user.id)
        changes[key] = {"old": old_v, "new": new_v}

    write_audit(
        db,
        action="config.update",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        role=current_user.role,
        object_type="system_settings",
        ip=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=getattr(request.state, "request_id", None),
        details={"changes": changes},
    )
    write_change_event(db, "setting.changed", {"keys": list(body.values.keys())})
    db.commit()
    return {"updated": list(body.values.keys())}


@router.get("/settings/history")
def get_settings_history(
    _: Annotated[object, AdminConfigDep],
    db: DbDep,
    key: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
) -> dict[str, Any]:
    where = "WHERE key = :k" if key else ""
    params: dict[str, Any] = {"k": key} if key else {}
    total = (
        db.execute(text(f"SELECT COUNT(*) FROM system_settings_history {where}"), params).scalar()
        or 0
    )
    rows = (
        db.execute(
            text(f"""
                SELECT h.id, h.key, h.old_value, h.new_value, h.changed_at, u.officer_id AS changed_by_officer
                FROM system_settings_history h
                LEFT JOIN users u ON u.id = h.changed_by
                {where}
                ORDER BY h.changed_at DESC
                LIMIT :lim OFFSET :off
                """),
            params | {"lim": page_size, "off": (page - 1) * page_size},
        )
        .mappings()
        .fetchall()
    )
    return {"items": [dict(r) for r in rows], "total": total, "page": page, "page_size": page_size}


# ── Option lists ──────────────────────────────────────────────────────────────


@router.get("/option-lists")
def list_options(
    _: Annotated[object, AdminConfigDep],
    db: DbDep,
    list_key: str | None = Query(None),
) -> list[dict[str, Any]]:
    where = "WHERE list_key = :lk" if list_key else ""
    params = {"lk": list_key} if list_key else {}
    rows = (
        db.execute(
            text(f"""
                SELECT id, list_key, value, label, sort_order, is_active, is_system, meta
                FROM option_lists
                {where}
                ORDER BY list_key, sort_order, label
                """),
            params,
        )
        .mappings()
        .fetchall()
    )
    return [dict(r) | {"id": str(r["id"])} for r in rows]


class CreateOptionRequest(BaseModel):
    list_key: str
    value: str
    label: str
    sort_order: int = 0
    meta: dict[str, Any] = {}
    model_config = {"extra": "forbid"}

    @field_validator("value")
    @classmethod
    def _snake(cls, v: str) -> str:
        v = v.strip().lower()
        if not re.match(r"^[a-z0-9_]{1,64}$", v):
            raise ValueError("value must be snake_case (lowercase letters, digits, underscores).")
        return v


@router.post("/option-lists", status_code=201)
def create_option(
    body: CreateOptionRequest,
    request: Request,
    current_user: CurrentUser,
    _: Annotated[object, AdminConfigDep],
    db: DbDep,
) -> dict[str, Any]:
    opt_id = uuid.uuid4()
    try:
        db.execute(
            text("""
                INSERT INTO option_lists (id, list_key, value, label, sort_order, is_active, is_system, meta)
                VALUES (:id, :lk, :val, :lbl, :ord, true, false, :meta)
                """),
            {
                "id": str(opt_id),
                "lk": body.list_key,
                "val": body.value,
                "lbl": body.label.strip(),
                "ord": body.sort_order,
                "meta": json.dumps(body.meta),
            },
        )
    except Exception:
        db.rollback()
        raise AppError(
            409, "CONFLICT", f"Option '{body.value}' already exists in '{body.list_key}'."
        ) from None

    evict_options_cache(body.list_key)
    write_audit(
        db,
        action="config.update",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="option_list",
        object_id=str(opt_id),
        ip=get_client_ip(request),
        details={"list_key": body.list_key, "value": body.value, "label": body.label},
    )
    write_change_event(db, "option.changed", {"list_key": body.list_key})
    db.commit()
    return {
        "id": str(opt_id),
        "list_key": body.list_key,
        "value": body.value,
        "label": body.label.strip(),
        "sort_order": body.sort_order,
        "is_active": True,
        "is_system": False,
        "meta": body.meta,
    }


class PatchOptionRequest(BaseModel):
    label: str | None = None
    sort_order: int | None = None
    is_active: bool | None = None
    meta: dict[str, Any] | None = None
    model_config = {"extra": "forbid"}


@router.patch("/option-lists/{option_id}")
def patch_option(
    option_id: uuid.UUID,
    body: PatchOptionRequest,
    request: Request,
    current_user: CurrentUser,
    _: Annotated[object, AdminConfigDep],
    db: DbDep,
) -> dict[str, Any]:
    row = (
        db.execute(
            text("SELECT * FROM option_lists WHERE id = :id"),
            {"id": str(option_id)},
        )
        .mappings()
        .fetchone()
    )
    if row is None:
        raise AppError(404, "NOT_FOUND", "Option not found.")
    if row["is_system"] and body.is_active is False:
        raise AppError(409, "CONFLICT", "System options cannot be deactivated.")

    new_label = body.label.strip() if body.label is not None else row["label"]
    new_order = body.sort_order if body.sort_order is not None else row["sort_order"]
    new_active = body.is_active if body.is_active is not None else row["is_active"]
    new_meta = body.meta if body.meta is not None else row["meta"]

    db.execute(
        text("""
            UPDATE option_lists
            SET label = :lbl, sort_order = :ord, is_active = :act, meta = :meta
            WHERE id = :id
            """),
        {
            "id": str(option_id),
            "lbl": new_label,
            "ord": new_order,
            "act": new_active,
            "meta": json.dumps(new_meta),
        },
    )
    evict_options_cache(row["list_key"])
    write_audit(
        db,
        action="config.update",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="option_list",
        object_id=str(option_id),
        ip=get_client_ip(request),
        details={"list_key": row["list_key"], "label": new_label, "is_active": new_active},
    )
    write_change_event(db, "option.changed", {"list_key": row["list_key"]})
    db.commit()
    return dict(row) | {
        "id": str(option_id),
        "label": new_label,
        "sort_order": new_order,
        "is_active": new_active,
        "meta": new_meta,
    }


class ReorderOptionsRequest(BaseModel):
    list_key: str
    ids: list[uuid.UUID]
    model_config = {"extra": "forbid"}


@router.post("/option-lists/reorder", status_code=204)
def reorder_options(
    body: ReorderOptionsRequest,
    current_user: CurrentUser,
    _: Annotated[object, AdminConfigDep],
    db: DbDep,
) -> Response:
    for idx, oid in enumerate(body.ids):
        db.execute(
            text("UPDATE option_lists SET sort_order = :ord WHERE id = :id AND list_key = :lk"),
            {"ord": (idx + 1) * 10, "id": str(oid), "lk": body.list_key},
        )
    evict_options_cache(body.list_key)
    write_change_event(db, "option.changed", {"list_key": body.list_key})
    db.commit()
    return Response(status_code=204)


# ── Custom fields ─────────────────────────────────────────────────────────────


@router.get("/custom-fields")
def list_custom_fields(
    _: Annotated[object, AdminConfigDep],
    db: DbDep,
    entity: str | None = Query(None),
) -> list[dict[str, Any]]:
    where = "WHERE entity = :e" if entity else ""
    params = {"e": entity} if entity else {}
    rows = (
        db.execute(
            text(f"""
                SELECT id, entity, key, label, field_type, choices, is_required,
                       CAST(view_roles AS text[]) AS view_roles,
                       CAST(edit_roles AS text[]) AS edit_roles,
                       sort_order, is_active
                FROM custom_field_defs {where} ORDER BY entity, sort_order, label
                """),
            params,
        )
        .mappings()
        .fetchall()
    )
    return [dict(r) | {"id": str(r["id"])} for r in rows]


class CreateCustomFieldRequest(BaseModel):
    entity: str
    key: str
    label: str
    field_type: str
    choices: list[dict[str, str]] | None = None
    is_required: bool = False
    view_roles: list[str] = []
    edit_roles: list[str] = []
    sort_order: int = 0
    model_config = {"extra": "forbid"}

    @field_validator("entity")
    @classmethod
    def _ent(cls, v: str) -> str:
        if v not in ("person", "case"):
            raise ValueError("entity must be 'person' or 'case'.")
        return v

    @field_validator("field_type")
    @classmethod
    def _ft(cls, v: str) -> str:
        if v not in ("text", "number", "date", "choice", "boolean"):
            raise ValueError("Invalid field_type.")
        return v


@router.post("/custom-fields", status_code=201)
def create_custom_field(
    body: CreateCustomFieldRequest,
    request: Request,
    current_user: CurrentUser,
    _: Annotated[object, AdminConfigDep],
    db: DbDep,
) -> dict[str, Any]:
    fid = uuid.uuid4()
    try:
        db.execute(
            text("""
                INSERT INTO custom_field_defs
                    (id, entity, key, label, field_type, choices, is_required, view_roles, edit_roles, sort_order)
                VALUES
                    (:id, :ent, :key, :lbl, :ft, :ch, :req, CAST(:vr AS role_code[]), CAST(:er AS role_code[]), :ord)
                """),
            {
                "id": str(fid),
                "ent": body.entity,
                "key": body.key.strip().lower(),
                "lbl": body.label.strip(),
                "ft": body.field_type,
                "ch": json.dumps(body.choices) if body.choices is not None else None,
                "req": body.is_required,
                "vr": body.view_roles,
                "er": body.edit_roles,
                "ord": body.sort_order,
            },
        )
    except Exception:
        db.rollback()
        raise AppError(
            409, "CONFLICT", f"Custom field '{body.key}' already exists on '{body.entity}'."
        ) from None

    write_audit(
        db,
        action="config.update",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="custom_field_def",
        object_id=str(fid),
        ip=get_client_ip(request),
        details={"entity": body.entity, "key": body.key},
    )
    write_change_event(db, "field.changed", {"entity": body.entity, "key": body.key})
    db.commit()
    return body.model_dump() | {"id": str(fid), "is_active": True}


class PatchCustomFieldRequest(BaseModel):
    label: str | None = None
    choices: list[dict[str, str]] | None = None
    is_required: bool | None = None
    view_roles: list[str] | None = None
    edit_roles: list[str] | None = None
    sort_order: int | None = None
    is_active: bool | None = None
    model_config = {"extra": "forbid"}


@router.patch("/custom-fields/{field_id}")
def patch_custom_field(
    field_id: uuid.UUID,
    body: PatchCustomFieldRequest,
    request: Request,
    current_user: CurrentUser,
    _: Annotated[object, AdminConfigDep],
    db: DbDep,
) -> dict[str, Any]:
    row = (
        db.execute(
            text("""
                SELECT id, entity, key, label, field_type, choices, is_required,
                       CAST(view_roles AS text[]) AS view_roles,
                       CAST(edit_roles AS text[]) AS edit_roles,
                       sort_order, is_active
                FROM custom_field_defs WHERE id = :id
                """),
            {"id": str(field_id)},
        )
        .mappings()
        .fetchone()
    )
    if row is None:
        raise AppError(404, "NOT_FOUND", "Custom field not found.")

    lbl = body.label if body.label is not None else row["label"]
    ch = body.choices if body.choices is not None else row["choices"]
    req = body.is_required if body.is_required is not None else row["is_required"]
    vr = body.view_roles if body.view_roles is not None else list(row["view_roles"] or [])
    er = body.edit_roles if body.edit_roles is not None else list(row["edit_roles"] or [])
    ord_v = body.sort_order if body.sort_order is not None else row["sort_order"]
    act = body.is_active if body.is_active is not None else row["is_active"]

    db.execute(
        text("""
            UPDATE custom_field_defs
            SET label = :lbl, choices = :ch, is_required = :req,
                view_roles = CAST(:vr AS role_code[]), edit_roles = CAST(:er AS role_code[]),
                sort_order = :ord, is_active = :act
            WHERE id = :id
            """),
        {
            "id": str(field_id),
            "lbl": lbl,
            "ch": json.dumps(ch) if ch is not None else None,
            "req": req,
            "vr": vr,
            "er": er,
            "ord": ord_v,
            "act": act,
        },
    )
    write_audit(
        db,
        action="config.update",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="custom_field_def",
        object_id=str(field_id),
        ip=get_client_ip(request),
    )
    write_change_event(db, "field.changed", {"entity": row["entity"], "key": row["key"]})
    db.commit()
    return dict(row) | {
        "id": str(field_id),
        "label": lbl,
        "choices": ch,
        "is_required": req,
        "view_roles": vr,
        "edit_roles": er,
        "sort_order": ord_v,
        "is_active": act,
    }


# ── Extraction rules & dictionary terms ───────────────────────────────────────


@router.get("/extraction-rules")
def list_extraction_rules(
    _: Annotated[object, AdminConfigDep],
    db: DbDep,
) -> list[dict[str, Any]]:
    rows = (
        db.execute(text("SELECT * FROM extraction_rules ORDER BY entity_type, name"))
        .mappings()
        .fetchall()
    )
    return [dict(r) | {"id": str(r["id"]), "confidence": float(r["confidence"])} for r in rows]


class ExtractionRuleRequest(BaseModel):
    name: str
    entity_type: str
    kind: str = "regex"
    pattern: str | None = None
    normaliser: str = "none"
    confidence: float = 0.8
    is_active: bool = True
    model_config = {"extra": "forbid"}


@router.post("/extraction-rules", status_code=201)
def create_extraction_rule(
    body: ExtractionRuleRequest,
    current_user: CurrentUser,
    _: Annotated[object, AdminConfigDep],
    db: DbDep,
) -> dict[str, Any]:
    if body.kind == "regex" and body.pattern:
        try:
            re.compile(body.pattern)
        except re.error as exc:
            raise AppError(422, "VALIDATION_ERROR", f"Invalid regex: {exc}") from None

    rid = uuid.uuid4()
    db.execute(
        text("""
            INSERT INTO extraction_rules
                (id, name, entity_type, kind, pattern, normaliser, confidence, is_active, is_system, updated_by)
            VALUES
                (:id, :name, :et, :kind, :pat, :norm, :conf, :act, false, :uid)
            """),
        {
            "id": str(rid),
            "name": body.name,
            "et": body.entity_type,
            "kind": body.kind,
            "pat": body.pattern,
            "norm": body.normaliser,
            "conf": body.confidence,
            "act": body.is_active,
            "uid": str(current_user.id),
        },
    )
    write_change_event(db, "rule.changed", {"kind": body.kind})
    db.commit()
    return body.model_dump() | {"id": str(rid), "is_system": False}


@router.patch("/extraction-rules/{rule_id}")
def patch_extraction_rule(
    rule_id: uuid.UUID,
    body: ExtractionRuleRequest,
    current_user: CurrentUser,
    _: Annotated[object, AdminConfigDep],
    db: DbDep,
) -> dict[str, Any]:
    if body.kind == "regex" and body.pattern:
        try:
            re.compile(body.pattern)
        except re.error as exc:
            raise AppError(422, "VALIDATION_ERROR", f"Invalid regex: {exc}") from None

    res = db.execute(
        text("""
            UPDATE extraction_rules
            SET name = :name, entity_type = :et, kind = :kind, pattern = :pat,
                normaliser = :norm, confidence = :conf, is_active = :act,
                updated_by = :uid, updated_at = now()
            WHERE id = :id
            """),
        {
            "id": str(rule_id),
            "name": body.name,
            "et": body.entity_type,
            "kind": body.kind,
            "pat": body.pattern,
            "norm": body.normaliser,
            "conf": body.confidence,
            "act": body.is_active,
            "uid": str(current_user.id),
        },
    )
    if res.rowcount == 0:
        raise AppError(404, "NOT_FOUND", "Extraction rule not found.")
    write_change_event(db, "rule.changed", {"kind": body.kind})
    db.commit()
    return body.model_dump() | {"id": str(rule_id)}


class TestRuleRequest(BaseModel):
    text: str
    rule_id: uuid.UUID | None = None
    model_config = {"extra": "forbid"}


@router.post("/extraction-rules/test")
def test_extraction_rules(
    body: TestRuleRequest,
    _: Annotated[object, AdminConfigDep],
    db: DbDep,
) -> dict[str, list[dict[str, Any]]]:
    if body.rule_id:
        rules = (
            db.execute(
                text(
                    "SELECT name, entity_type, pattern, normaliser FROM extraction_rules WHERE id = :id"
                ),
                {"id": str(body.rule_id)},
            )
            .mappings()
            .fetchall()
        )
    else:
        rules = (
            db.execute(
                text(
                    "SELECT name, entity_type, pattern, normaliser FROM extraction_rules WHERE is_active = true AND kind = 'regex'"
                )
            )
            .mappings()
            .fetchall()
        )

    matches: list[dict[str, Any]] = []
    for r in rules:
        if not r["pattern"]:
            continue
        try:
            for m in re.finditer(r["pattern"], body.text):
                raw = m.group(1) if m.lastindex else m.group(0)
                matches.append(
                    {
                        "rule": r["name"],
                        "type": r["entity_type"],
                        "text": raw,
                        "normalized": raw.strip(),
                        "start": m.start(),
                        "end": m.end(),
                    }
                )
        except re.error:
            continue
    return {"matches": matches}


@router.get("/dictionary-terms")
def list_dictionary_terms(
    _: Annotated[object, AdminConfigDep],
    db: DbDep,
) -> list[dict[str, Any]]:
    rows = (
        db.execute(text("SELECT * FROM dictionary_terms ORDER BY dictionary, term"))
        .mappings()
        .fetchall()
    )
    return [dict(r) | {"id": str(r["id"])} for r in rows]


class CreateDictTermRequest(BaseModel):
    dictionary: str
    term: str
    canonical: str | None = None
    entity_type: str
    model_config = {"extra": "forbid"}


@router.post("/dictionary-terms", status_code=201)
def create_dictionary_term(
    body: CreateDictTermRequest,
    _: Annotated[object, AdminConfigDep],
    db: DbDep,
) -> dict[str, Any]:
    tid = uuid.uuid4()
    try:
        db.execute(
            text("""
                INSERT INTO dictionary_terms (id, dictionary, term, canonical, entity_type, source)
                VALUES (:id, :dict, :term, :can, :et, 'admin')
                """),
            {
                "id": str(tid),
                "dict": body.dictionary,
                "term": body.term,
                "can": body.canonical,
                "et": body.entity_type,
            },
        )
    except Exception:
        db.rollback()
        raise AppError(409, "CONFLICT", "Term already exists in dictionary.") from None
    write_change_event(db, "rule.changed", {"kind": "dictionary"})
    db.commit()
    return body.model_dump() | {"id": str(tid), "source": "admin"}


@router.delete("/dictionary-terms/{term_id}", status_code=204)
def delete_dictionary_term(
    term_id: uuid.UUID,
    _: Annotated[object, AdminConfigDep],
    db: DbDep,
) -> Response:
    db.execute(text("DELETE FROM dictionary_terms WHERE id = :id"), {"id": str(term_id)})
    write_change_event(db, "rule.changed", {"kind": "dictionary"})
    db.commit()
    return Response(status_code=204)


# ── Permission matrix ─────────────────────────────────────────────────────────


@router.get("/permissions")
def get_permissions_matrix(
    _: Annotated[object, AdminPermDep],
    db: DbDep,
) -> dict[str, Any]:
    rows = db.execute(text("SELECT role, permission_key FROM role_permissions")).fetchall()
    matrix: dict[str, list[str]] = {r: [] for r in ROLES}
    for role, perm in rows:
        matrix.setdefault(role, []).append(perm)
    for r in matrix:
        matrix[r].sort()

    perms_meta = [
        {
            "key": k,
            "group": k.split(".", 1)[0],
            "description": k.replace(".", " ").replace("_", " ").capitalize(),
        }
        for k in ALL_PERMISSIONS
    ]
    return {"roles": ROLES, "permissions": perms_meta, "matrix": matrix}


class UpdatePermissionsRequest(BaseModel):
    matrix: dict[str, list[str]]
    model_config = {"extra": "forbid"}


@router.put("/permissions")
def update_permissions_matrix(
    body: UpdatePermissionsRequest,
    request: Request,
    current_user: CurrentUser,
    _: Annotated[object, AdminPermDep],
    db: DbDep,
) -> dict[str, Any]:
    admin_perms = set(body.matrix.get("administrator", []))
    if ADMIN_PERMISSIONS not in admin_perms:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "Cannot remove 'admin.permissions' from the administrator role.",
        )

    valid_keys = set(ALL_PERMISSIONS)
    for role, keys in body.matrix.items():
        if role not in ROLES:
            raise AppError(422, "VALIDATION_ERROR", f"Unknown role '{role}'.")
        unknown = set(keys) - valid_keys
        if unknown:
            raise AppError(422, "VALIDATION_ERROR", f"Unknown permission keys: {sorted(unknown)}")

    db.execute(text("DELETE FROM role_permissions"))
    for role, keys in body.matrix.items():
        for perm_key in set(keys):
            db.execute(
                text("INSERT INTO role_permissions (role, permission_key) VALUES (:r, :p)"),
                {"r": role, "p": perm_key},
            )

    # Evict Redis permission cache
    try:
        import redis as _redis

        r = _redis.from_url(get_settings().REDIS_URL, decode_responses=True)
        for role in ROLES:
            r.delete(f"perms:{role}")
    except Exception:
        pass

    write_audit(
        db,
        action="permissions.update",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        role=current_user.role,
        object_type="role_permissions",
        ip=get_client_ip(request),
        details={"counts": {role: len(set(keys)) for role, keys in body.matrix.items()}},
    )
    write_change_event(db, "permissions.changed", {})
    db.commit()
    return {"matrix": {role: sorted(set(keys)) for role, keys in body.matrix.items()}}


# ── Dashboard layouts & widget catalogue ──────────────────────────────────────


@router.get("/widget-catalogue")
def get_widget_catalogue(_: Annotated[object, AdminDashDep]) -> list[dict[str, Any]]:
    return WIDGET_CATALOGUE


@router.get("/dashboard-layouts")
def get_all_dashboard_layouts(
    _: Annotated[object, AdminDashDep],
    db: DbDep,
) -> dict[str, list[dict[str, Any]]]:
    rows = db.execute(text("SELECT role, widgets FROM dashboard_layouts")).fetchall()
    return {r[0]: r[1] for r in rows}


class WidgetLayoutItem(BaseModel):
    key: str
    size: str = "md"
    props: dict[str, Any] = {}
    model_config = {"extra": "forbid"}


class UpdateDashboardLayoutRequest(BaseModel):
    widgets: list[WidgetLayoutItem]
    model_config = {"extra": "forbid"}


@router.put("/dashboard-layouts/{role}")
def update_dashboard_layout(
    role: str,
    body: UpdateDashboardLayoutRequest,
    request: Request,
    current_user: CurrentUser,
    _: Annotated[object, AdminDashDep],
    db: DbDep,
) -> dict[str, Any]:
    if role not in ROLES:
        raise AppError(404, "NOT_FOUND", f"Unknown role '{role}'.")

    role_perms = {
        r[0]
        for r in db.execute(
            text("SELECT permission_key FROM role_permissions WHERE role = :r"),
            {"r": role},
        ).fetchall()
    }

    for w in body.widgets:
        meta = _WIDGET_BY_KEY.get(w.key)
        if meta is None:
            raise AppError(422, "VALIDATION_ERROR", f"Unknown widget '{w.key}'.")
        if w.size not in meta["allowed_sizes"]:
            raise AppError(422, "VALIDATION_ERROR", f"Size '{w.size}' not allowed for '{w.key}'.")
        req_perm = meta["required_permission"]
        if req_perm and req_perm not in role_perms:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                f"Role '{role}' lacks permission '{req_perm}' required by widget '{w.key}'.",
            )

    widgets_json = [w.model_dump() for w in body.widgets]
    db.execute(
        text("""
            INSERT INTO dashboard_layouts (role, widgets)
            VALUES (:r, :w)
            ON CONFLICT (role) DO UPDATE SET widgets = EXCLUDED.widgets
            """),
        {"r": role, "w": json.dumps(widgets_json)},
    )
    write_audit(
        db,
        action="config.update",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="dashboard_layout",
        object_id=role,
        ip=get_client_ip(request),
    )
    write_change_event(db, "layout.changed", {"role": role})
    db.commit()
    return {"role": role, "widgets": widgets_json}
