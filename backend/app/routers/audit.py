"""Audit log endpoints: list, verify hash chain, and CSV export (spec §9.12)."""

from __future__ import annotations

import csv
import hashlib
import io
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import text

from app.core.audit import _canonical_json, write_audit
from app.core.permissions import AUDIT_EXPORT, AUDIT_VIEW
from app.deps import CurrentUser, DbDep, get_client_ip, require_permission

router = APIRouter(prefix="/audit", tags=["audit"])

AuditViewDep = require_permission(AUDIT_VIEW)
AuditExportDep = require_permission(AUDIT_EXPORT)


def _build_audit_where(
    user_id: uuid.UUID | None,
    action: str | None,
    outcome: str | None,
    object_type: str | None,
    q: str | None,
) -> tuple[str, dict[str, Any]]:
    conditions = ["1=1"]
    params: dict[str, Any] = {}
    if user_id:
        conditions.append("user_id = :uid")
        params["uid"] = str(user_id)
    if action:
        conditions.append("action ILIKE :action")
        params["action"] = f"%{action}%"
    if outcome:
        conditions.append("outcome = :outcome")
        params["outcome"] = outcome
    if object_type:
        conditions.append("object_type = :otype")
        params["otype"] = object_type
    if q:
        conditions.append("(officer_id ILIKE :q OR action ILIKE :q OR request_id ILIKE :q)")
        params["q"] = f"%{q}%"
    return " AND ".join(conditions), params


@router.get("")
def list_audit_log(
    _: Annotated[object, AuditViewDep],
    db: DbDep,
    user_id: Annotated[uuid.UUID | None, Query()] = None,
    action: str | None = Query(None),
    outcome: str | None = Query(None),
    object_type: str | None = Query(None),
    q: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
) -> dict[str, Any]:
    where, params = _build_audit_where(user_id, action, outcome, object_type, q)
    total = db.execute(text(f"SELECT COUNT(*) FROM audit_log WHERE {where}"), params).scalar() or 0
    rows = (
        db.execute(
            text(f"""
                SELECT id, ts, user_id, officer_id, role, branch_id, action,
                       object_type, object_id, case_id, outcome, ip, request_id, details
                FROM audit_log
                WHERE {where}
                ORDER BY id DESC
                LIMIT :lim OFFSET :off
                """),
            params | {"lim": page_size, "off": (page - 1) * page_size},
        )
        .mappings()
        .fetchall()
    )
    items = []
    for r in rows:
        d = dict(r)
        d["ts"] = d["ts"].isoformat() if d["ts"] else None
        for uid_key in ("user_id", "branch_id", "case_id"):
            if d[uid_key] is not None:
                d[uid_key] = str(d[uid_key])
        if d["ip"] is not None:
            d["ip"] = str(d["ip"])
        items.append(d)
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/verify")
def verify_audit_chain(
    _: Annotated[object, AuditViewDep],
    db: DbDep,
) -> dict[str, Any]:
    """Recompute the SHA-256 hash chain over audit_log and return the first broken id if any."""
    rows = db.execute(text("""
                SELECT id, action, outcome, user_id, officer_id, role, branch_id,
                       object_type, object_id, case_id, ip, user_agent, request_id,
                       details, prev_hash, row_hash
                FROM audit_log
                ORDER BY id ASC
                """)).mappings().fetchall()

    prev_hash: str | None = None
    for idx, row in enumerate(rows):
        if idx > 0 and row["prev_hash"] != prev_hash:
            return {"ok": False, "checked": idx + 1, "first_broken_id": row["id"]}
        row_data = {
            "action": row["action"],
            "outcome": row["outcome"],
            "user_id": str(row["user_id"]) if row["user_id"] else None,
            "officer_id": row["officer_id"],
            "role": row["role"],
            "branch_id": str(row["branch_id"]) if row["branch_id"] else None,
            "object_type": row["object_type"],
            "object_id": row["object_id"],
            "case_id": str(row["case_id"]) if row["case_id"] else None,
            "ip": str(row["ip"]) if row["ip"] else None,
            "user_agent": row["user_agent"],
            "request_id": row["request_id"],
            "details": row["details"] or {},
            "prev_hash": row["prev_hash"],
        }
        expected = hashlib.sha256(
            ((row["prev_hash"] or "") + _canonical_json(row_data)).encode()
        ).hexdigest()
        if row["row_hash"] != expected:
            return {"ok": False, "checked": idx + 1, "first_broken_id": row["id"]}
        prev_hash = row["row_hash"]

    return {"ok": True, "checked": len(rows)}


@router.get("/export")
def export_audit_log(
    request: Request,
    current_user: CurrentUser,
    _: Annotated[object, AuditExportDep],
    db: DbDep,
    user_id: Annotated[uuid.UUID | None, Query()] = None,
    action: str | None = Query(None),
    outcome: str | None = Query(None),
    object_type: str | None = Query(None),
    q: str | None = Query(None),
) -> StreamingResponse:
    """Export filtered audit rows as CSV (itself an audited action)."""
    where, params = _build_audit_where(user_id, action, outcome, object_type, q)
    rows = (
        db.execute(
            text(f"""
                SELECT id, ts, officer_id, role, action, object_type, object_id, outcome, ip, request_id
                FROM audit_log
                WHERE {where}
                ORDER BY id DESC
                LIMIT 10000
                """),
            params,
        )
        .mappings()
        .fetchall()
    )

    write_audit(
        db,
        action="audit.export",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        role=current_user.role,
        ip=get_client_ip(request),
        request_id=getattr(request.state, "request_id", None),
        details={"exported_rows": len(rows)},
    )
    db.commit()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "id",
            "ts",
            "officer_id",
            "role",
            "action",
            "object_type",
            "object_id",
            "outcome",
            "ip",
            "request_id",
        ]
    )
    for r in rows:
        writer.writerow(
            [
                r["id"],
                r["ts"].isoformat() if r["ts"] else "",
                r["officer_id"] or "",
                r["role"] or "",
                r["action"],
                r["object_type"] or "",
                r["object_id"] or "",
                r["outcome"],
                str(r["ip"]) if r["ip"] else "",
                r["request_id"] or "",
            ]
        )
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="audit_log.csv"',
            "X-Content-Type-Options": "nosniff",
        },
    )
