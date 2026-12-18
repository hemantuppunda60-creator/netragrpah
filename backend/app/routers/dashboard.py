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
    present_keys = {w["key"] for w in visible_widgets}
    if "task.update" in granted and "my_tasks" not in present_keys:
        visible_widgets.append({"key": "my_tasks", "size": "md", "props": {}})
    if "task.stats_view" in granted and "task_status_counts" not in present_keys:
        visible_widgets.append({"key": "task_status_counts", "size": "md", "props": {}})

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

    if widget_key == "kpi_alerts":
        from app.db.models.alerts import AccessRequest, CrossAlert

        vis_ids = [c.id for c in db.scalars(visible_cases_query(db, current_user)).all()]
        new_alerts = (
            db.query(CrossAlert)
            .filter(CrossAlert.case_id.in_(vis_ids), CrossAlert.state == "open")
            .count()
            if vis_ids
            else 0
        )
        pending_reqs = (
            db.query(AccessRequest)
            .filter(AccessRequest.requester_id == current_user.id, AccessRequest.state == "pending")
            .count()
        )
        if new_alerts == 0 and pending_reqs == 0:
            return {
                "state": "empty",
                "data": {"new_alerts": 0, "pending_requests": 0},
                "generated_at": now_iso,
            }
        return {
            "state": "ok",
            "data": {"new_alerts": new_alerts, "pending_requests": pending_reqs},
            "generated_at": now_iso,
        }

    if widget_key == "my_cases":
        from app.db.models.cases import CaseMember

        member_cids = {
            cid
            for (cid,) in db.query(CaseMember.case_id)
            .filter(CaseMember.user_id == current_user.id)
            .all()
        }
        vis = db.scalars(
            visible_cases_query(db, current_user).order_by(Case.updated_at.desc())
        ).all()
        mine = [c for c in vis if c.created_by == current_user.id or c.id in member_cids][:8]
        if not mine:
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
                        "updated_at": c.updated_at.isoformat(),
                    }
                    for c in mine
                ]
            },
            "generated_at": now_iso,
        }

    if widget_key == "recent_activity":
        from app.db.models.analysis import AnalysisRun
        from app.db.models.cases import Evidence

        vis_map = {c.id: c for c in db.scalars(visible_cases_query(db, current_user)).all()}
        if not vis_map:
            return {"state": "empty", "data": {"items": []}, "generated_at": now_iso}
        events: list[dict[str, Any]] = []
        evs = (
            db.query(Evidence)
            .filter(Evidence.case_id.in_(list(vis_map.keys())), Evidence.is_deleted.is_(False))
            .order_by(Evidence.uploaded_at.desc())
            .limit(10)
            .all()
        )
        for ev in evs:
            c = vis_map[ev.case_id]
            events.append(
                {
                    "id": str(ev.id),
                    "kind": f"evidence.{ev.ingest_status}",
                    "case_code": c.case_code,
                    "label": f"{ev.original_filename} ({ev.ingest_status})",
                    "ts": ev.uploaded_at.isoformat(),
                }
            )
        runs = (
            db.query(AnalysisRun)
            .filter(AnalysisRun.case_id.in_(list(vis_map.keys())))
            .order_by(AnalysisRun.started_at.desc())
            .limit(10)
            .all()
        )
        for run in runs:
            c = vis_map[run.case_id]
            events.append(
                {
                    "id": str(run.id),
                    "kind": f"analysis.{run.state}",
                    "case_code": c.case_code,
                    "label": f"Analysis {run.state} ({run.trigger})",
                    "ts": (run.finished_at or run.started_at).isoformat(),
                }
            )
        events.sort(key=lambda x: x["ts"], reverse=True)
        events = events[:10]
        if not events:
            return {"state": "empty", "data": {"items": []}, "generated_at": now_iso}
        return {"state": "ok", "data": {"items": events}, "generated_at": now_iso}

    if widget_key == "attention_people":
        from app.neo.client import get_neo4j_driver

        vis_map = {str(c.id): c for c in db.scalars(visible_cases_query(db, current_user)).all()}
        if not vis_map:
            return {"state": "empty", "data": {"items": []}, "generated_at": now_iso}
        try:
            with get_neo4j_driver().session() as session:
                rows = session.run(
                    """
                    MATCH (c:Case)-[i:INCLUDES]->(e)
                    WHERE c.case_id IN $cids AND i.attention IS NOT NULL
                    RETURN c.case_id AS case_id, e.key AS key, labels(e)[0] AS type,
                           coalesce(e.name, e.value, e.key) AS label,
                           i.attention AS attention, i.attention_reasons AS reasons
                    ORDER BY i.attention DESC LIMIT 8
                    """,
                    cids=list(vis_map.keys()),
                ).data()
        except Exception:
            rows = []
        if not rows:
            return {"state": "empty", "data": {"items": []}, "generated_at": now_iso}
        return {
            "state": "ok",
            "data": {
                "items": [
                    {
                        "key": r["key"],
                        "type": r["type"],
                        "label": r["label"],
                        "case_code": vis_map[r["case_id"]].case_code,
                        "attention": round(float(r["attention"] or 0.0), 3),
                        "reasons": list(r.get("reasons") or []),
                    }
                    for r in rows
                ]
            },
            "generated_at": now_iso,
        }

    if widget_key == "flagged_patterns":
        from app.db.models.analysis import AnalysisFlag

        vis_map = {c.id: c for c in db.scalars(visible_cases_query(db, current_user)).all()}
        if not vis_map:
            return {"state": "empty", "data": {"items": []}, "generated_at": now_iso}
        flags = (
            db.query(AnalysisFlag)
            .filter(AnalysisFlag.case_id.in_(list(vis_map.keys())), AnalysisFlag.state == "open")
            .order_by(AnalysisFlag.created_at.desc())
            .limit(12)
            .all()
        )
        if not flags:
            return {"state": "empty", "data": {"items": []}, "generated_at": now_iso}
        by_kind: dict[str, int] = {}
        for fl in flags:
            by_kind[fl.kind] = by_kind.get(fl.kind, 0) + 1
        return {
            "state": "ok",
            "data": {
                "by_kind": by_kind,
                "items": [
                    {
                        "id": str(fl.id),
                        "kind": fl.kind,
                        "case_code": vis_map[fl.case_id].case_code,
                        "subject": fl.subject_label or fl.subject_key,
                        "reason": fl.reasons[0] if fl.reasons else fl.kind,
                    }
                    for fl in flags[:8]
                ],
            },
            "generated_at": now_iso,
        }

    if widget_key == "cases_by_status":
        if current_user.role == "administrator":
            rows = db.execute(
                text("SELECT status, COUNT(*) FROM cases WHERE NOT is_deleted GROUP BY status")
            ).fetchall()
            counts = {str(r[0]): int(r[1]) for r in rows}
        else:
            vis = db.scalars(visible_cases_query(db, current_user)).all()
            counts = {}
            for c in vis:
                counts[c.status] = counts.get(c.status, 0) + 1
        if not counts:
            return {"state": "empty", "data": {"items": []}, "generated_at": now_iso}
        opt_rows = db.execute(
            text("SELECT value, label FROM option_lists WHERE list_key = 'case_status'")
        ).fetchall()
        labels = {str(r[0]): str(r[1]) for r in opt_rows}
        return {
            "state": "ok",
            "data": {
                "items": [
                    {"key": k, "label": labels.get(k, k), "count": v}
                    for k, v in sorted(counts.items())
                ]
            },
            "generated_at": now_iso,
        }

    if widget_key == "crimes_over_time":
        vis = db.scalars(visible_cases_query(db, current_user)).all()
        if not vis:
            return {"state": "empty", "data": {"points": []}, "generated_at": now_iso}
        buckets: dict[str, int] = {}
        for c in vis:
            dt = c.occurred_at or c.created_at
            m = dt.strftime("%Y-%m")
            buckets[m] = buckets.get(m, 0) + 1
        return {
            "state": "ok",
            "data": {
                "points": [{"period": k, "count": buckets[k]} for k in sorted(buckets.keys())]
            },
            "generated_at": now_iso,
        }

    if widget_key == "crime_types":
        vis = db.scalars(visible_cases_query(db, current_user)).all()
        if not vis:
            return {"state": "empty", "data": {"items": []}, "generated_at": now_iso}
        counts: dict[str, int] = {}
        for c in vis:
            cat = (c.category or "uncategorised").strip().lower()
            counts[cat] = counts.get(cat, 0) + 1
        items = [
            {"key": k, "label": k.replace("_", " ").title(), "count": v}
            for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ]
        return {"state": "ok", "data": {"items": items}, "generated_at": now_iso}

    if widget_key == "my_tasks":
        from app.db.models.cases import CaseTask

        today = datetime.now(tz=UTC).date()
        rows = (
            db.query(CaseTask, Case)
            .join(Case, Case.id == CaseTask.case_id)
            .filter(CaseTask.assigned_to == current_user.id, Case.is_deleted.is_(False))
            .order_by(CaseTask.due_date.asc().nullslast(), CaseTask.created_at.desc())
            .limit(12)
            .all()
        )
        if not rows:
            return {
                "state": "empty",
                "data": {"items": [], "overdue_count": 0},
                "generated_at": now_iso,
            }
        items = [
            {
                "id": str(t.id),
                "case_id": str(c.id),
                "case_code": c.case_code,
                "case_title": c.title,
                "title": t.title,
                "priority": t.priority,
                "status": t.status,
                "due_date": t.due_date.isoformat() if t.due_date else None,
                "is_overdue": bool(t.due_date and t.due_date < today and t.status != "Completed"),
            }
            for t, c in rows
        ]
        return {
            "state": "ok",
            "data": {
                "items": items,
                "overdue_count": sum(1 for i in items if i["is_overdue"]),
            },
            "generated_at": now_iso,
        }

    if widget_key == "task_status_counts":
        from sqlalchemy import func

        from app.db.models.cases import CaseTask

        counts = {"To Do": 0, "In Progress": 0, "Testing": 0, "Completed": 0}
        rows = (
            db.query(CaseTask.status, func.count(CaseTask.id))
            .join(Case, Case.id == CaseTask.case_id)
            .filter(Case.is_deleted.is_(False))
            .group_by(CaseTask.status)
            .all()
        )
        for st, cnt in rows:
            if st in counts:
                counts[st] = int(cnt)
        today = datetime.now(tz=UTC).date()
        overdue = (
            db.query(func.count(CaseTask.id))
            .join(Case, Case.id == CaseTask.case_id)
            .filter(
                Case.is_deleted.is_(False),
                CaseTask.due_date.isnot(None),
                CaseTask.due_date < today,
                CaseTask.status != "Completed",
            )
            .scalar()
            or 0
        )
        total = sum(counts.values())
        return {
            "state": "ok" if total > 0 else "empty",
            "data": {"counts": counts, "total": total, "overdue": int(overdue)},
            "generated_at": now_iso,
        }

    return {"state": "empty", "data": {}, "generated_at": now_iso}
