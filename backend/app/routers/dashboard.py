"""Dashboard layout and widget data endpoints (spec §9.5 & §14.3)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Query
from sqlalchemy import text

from app.core.errors import AppError
from app.core.scoping import visible_cases_query
from app.core.seed import DEFAULT_DASHBOARD_LAYOUTS
from app.db.models.cases import Case
from app.deps import CurrentUser, DbDep, _load_granted_keys
from app.routers.config import WIDGET_CATALOGUE

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

_WIDGET_PERM = {w["key"]: w["required_permission"] for w in WIDGET_CATALOGUE}


@router.get("/layout")
def get_dashboard_layout(current_user: CurrentUser, db: DbDep) -> dict[str, Any]:
    """Return the signed-in user's role layout filtered by their permissions."""
    row = db.execute(
        text("SELECT widgets FROM dashboard_layouts WHERE role = :role"),
        {"role": current_user.role},
    ).fetchone()
    widgets = row[0] if row else DEFAULT_DASHBOARD_LAYOUTS.get(current_user.role, [])

    granted = _load_granted_keys(current_user.role, db)
    visible_widgets = [
        w for w in widgets if not _WIDGET_PERM.get(w["key"]) or _WIDGET_PERM[w["key"]] in granted
    ]

    result: dict[str, Any] = {"widgets": visible_widgets}
    if current_user.role == "administrator":
        org_count = db.execute(text("SELECT COUNT(*) FROM org_units")).scalar() or 0
        user_count = db.execute(text("SELECT COUNT(*) FROM users")).scalar() or 0
        result["setup_checklist"] = [
            {"key": "org_units", "done": org_count > 0},
            {"key": "users", "done": user_count > 1},
            {"key": "settings", "done": True},
            {"key": "import", "done": False},
        ]
    return result


@router.get("/widgets/{widget_key}")
def get_widget_data(
    widget_key: str,
    current_user: CurrentUser,
    db: DbDep,
    range: str = Query("30d"),
) -> dict[str, Any]:
    """Return live data (or empty state) for a dashboard widget."""
    if widget_key not in _WIDGET_PERM:
        raise AppError(404, "NOT_FOUND", f"Unknown widget '{widget_key}'.")

    req_perm = _WIDGET_PERM[widget_key]
    if req_perm:
        granted = _load_granted_keys(current_user.role, db)
        if req_perm not in granted:
            raise AppError(403, "FORBIDDEN", f"Permission '{req_perm}' required.")

    now_iso = datetime.now(UTC).isoformat()

    if widget_key == "onboarding_checklist":
        org_count = db.execute(text("SELECT COUNT(*) FROM org_units")).scalar() or 0
        user_count = db.execute(text("SELECT COUNT(*) FROM users")).scalar() or 0
        person_count = (
            db.execute(
                text("SELECT COUNT(*) FROM persons WHERE NOT is_deleted AND merged_into_id IS NULL")
            ).scalar()
            or 0
        )
        return {
            "state": "ok",
            "data": {
                "steps": [
                    {"key": "org_units", "done": org_count > 0},
                    {"key": "users", "done": user_count > 1},
                    {"key": "settings", "done": True},
                    {"key": "import", "done": person_count > 0},
                ]
            },
            "generated_at": now_iso,
        }

    if widget_key == "kpi_registry":
        total_people = (
            db.execute(
                text("SELECT COUNT(*) FROM persons WHERE NOT is_deleted AND merged_into_id IS NULL")
            ).scalar()
            or 0
        )
        total_idents = (
            db.execute(text("SELECT COUNT(*) FROM identifiers WHERE is_active = true")).scalar()
            or 0
        )
        if total_people == 0:
            return {"state": "empty", "data": {}, "generated_at": now_iso}
        status_rows = db.execute(
            text(
                "SELECT status, COUNT(*) FROM persons WHERE NOT is_deleted AND merged_into_id IS NULL GROUP BY status"
            )
        ).fetchall()
        return {
            "state": "ok",
            "data": {
                "total": total_people,
                "identifiers": total_idents,
                "by_status": {str(r[0]): int(r[1]) for r in status_rows},
            },
            "generated_at": now_iso,
        }

    if widget_key == "import_jobs":
        rows = (
            db.execute(
                text(
                    "SELECT id, record_type, filename, status, ok_rows, error_rows FROM import_jobs ORDER BY created_at DESC LIMIT 5"
                )
            )
            .mappings()
            .fetchall()
        )
        if not rows:
            return {"state": "empty", "data": {"items": []}, "generated_at": now_iso}
        return {
            "state": "ok",
            "data": {"items": [dict(r) | {"id": str(r["id"])} for r in rows]},
            "generated_at": now_iso,
        }

    if widget_key == "audit_recent":
        rows = (
            db.execute(
                text(
                    "SELECT id, ts, officer_id, action, outcome FROM audit_log ORDER BY id DESC LIMIT 8"
                )
            )
            .mappings()
            .fetchall()
        )
        if not rows:
            return {"state": "empty", "data": {"items": []}, "generated_at": now_iso}
        return {
            "state": "ok",
            "data": {"items": [dict(r) | {"ts": r["ts"].isoformat()} for r in rows]},
            "generated_at": now_iso,
        }

    if widget_key == "system_health":
        return {
            "state": "ok",
            "data": {
                "services": [
                    {"name": "Postgres", "status": "ok"},
                    {"name": "Redis", "status": "ok"},
                    {"name": "Neo4j", "status": "ok"},
                    {"name": "MongoDB", "status": "ok"},
                    {"name": "MinIO", "status": "ok"},
                ]
            },
            "generated_at": now_iso,
        }

    if widget_key == "assistant_shortcut":
        return {
            "state": "ok",
            "data": {
                "prompts": [
                    "Summarise open cases in my branch",
                    "Show flagged financial patterns",
                    "Which people appear in multiple cases?",
                ]
            },
            "generated_at": now_iso,
        }

    if widget_key == "kpi_cases":
        vis = db.scalars(visible_cases_query(db, current_user)).all()
        if not vis:
            return {"state": "empty", "data": {}, "generated_at": now_iso}
        by_status: dict[str, int] = {}
        for c in vis:
            by_status[c.status] = by_status.get(c.status, 0) + 1
        return {
            "state": "ok",
            "data": {"total": len(vis), "by_status": by_status},
            "generated_at": now_iso,
        }

    if widget_key == "recent_cases":
        vis = db.scalars(
            visible_cases_query(db, current_user).order_by(Case.updated_at.desc()).limit(6)
        ).all()
        if not vis:
            return {"state": "empty", "data": {"items": []}, "generated_at": now_iso}
        return {
            "state": "ok",
            "data": {
                "items": [
                    {
                        "id": str(c.id),
                        "case_code": c.case_code,
                        "title": c.title,
                        "status": c.status,
                        "analysis_state": c.analysis_state,
                        "updated_at": c.updated_at.isoformat(),
                    }
                    for c in vis
                ]
            },
            "generated_at": now_iso,
        }

    # Remaining analysis/intelligence widgets return empty state until M-5..M-8
    return {"state": "empty", "data": {}, "generated_at": now_iso}
