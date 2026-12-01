"""Import wizard endpoints (spec §9.13)."""

from __future__ import annotations

import csv
import io
import json
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import text

from app.core.errors import AppError
from app.core.permissions import ADMIN_IMPORT, REGISTRY_IMPORT
from app.deps import CurrentUser, DbDep, _load_granted_keys
from app.services.import_service import (
    RECORD_CATALOGUE,
    execute_import_job,
    load_import_bytes,
    parse_tabular_file,
    store_import_bytes,
    suggest_mapping,
    validate_import_rows,
)

router = APIRouter(prefix="/imports", tags=["imports"])


def _require_import_perm(
    current_user: CurrentUser, db: DbDep, record_type: str | None = None
) -> None:
    granted = _load_granted_keys(current_user.role, db)
    if record_type:
        meta = RECORD_CATALOGUE.get(record_type)
        if not meta:
            raise AppError(400, "BAD_REQUEST", f"Unsupported record type '{record_type}'.")
        if meta["permission"] not in granted:
            raise AppError(403, "FORBIDDEN", f"Permission '{meta['permission']}' required.")
    elif REGISTRY_IMPORT not in granted and ADMIN_IMPORT not in granted:
        raise AppError(403, "FORBIDDEN", "Import permission required.")


@router.get("/record-types")
def get_record_types(current_user: CurrentUser, db: DbDep) -> list[dict[str, Any]]:
    _require_import_perm(current_user, db)
    granted = _load_granted_keys(current_user.role, db)
    custom_rows = db.execute(
        text("SELECT entity, key FROM custom_field_defs WHERE is_active = true ORDER BY sort_order")
    ).fetchall()
    custom_by_entity: dict[str, list[str]] = {}
    for ent, key in custom_rows:
        custom_by_entity.setdefault(ent, []).append(key)

    out = []
    for rtype, meta in RECORD_CATALOGUE.items():
        if meta["permission"] in granted:
            fields = list(meta["fields"])
            if rtype == "persons":
                fields.extend(f"custom.{k}" for k in custom_by_entity.get("person", []))
            out.append(
                {
                    "record_type": rtype,
                    "required": meta["required"],
                    "fields": fields,
                }
            )
    return out


@router.get("/templates/{record_type}/download")
def download_empty_template(
    record_type: str,
    current_user: CurrentUser,
    db: DbDep,
) -> StreamingResponse:
    _require_import_perm(current_user, db, record_type)
    fields = list(RECORD_CATALOGUE[record_type]["fields"])
    if record_type == "persons":
        cf = db.execute(
            text("SELECT key FROM custom_field_defs WHERE entity = 'person' AND is_active = true")
        ).fetchall()
        fields.extend(f"custom.{r[0]}" for r in cf)

    buf = io.StringIO()
    csv.writer(buf).writerow(fields)
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{record_type}_template.csv"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/templates")
def list_templates(
    current_user: CurrentUser,
    db: DbDep,
    record_type: str | None = Query(None),
) -> list[dict[str, Any]]:
    _require_import_perm(current_user, db)
    where = "WHERE record_type = :rt" if record_type else ""
    params = {"rt": record_type} if record_type else {}
    rows = (
        db.execute(
            text(
                f"SELECT id, name, record_type, mapping, options FROM import_templates {where} ORDER BY name"
            ),
            params,
        )
        .mappings()
        .fetchall()
    )
    return [dict(r) | {"id": str(r["id"])} for r in rows]


@router.post("", status_code=201)
async def upload_import_file(
    current_user: CurrentUser,
    db: DbDep,
    file: Annotated[UploadFile, File()],
    record_type: Annotated[str, Form()],
    sheet: Annotated[str | None, Form()] = None,
) -> dict[str, Any]:
    _require_import_perm(current_user, db, record_type)
    raw_bytes = await file.read()
    filename = file.filename or "import.csv"

    cols, rows = parse_tabular_file(raw_bytes, filename, sheet)
    cf_keys: list[str] = []
    if record_type == "persons":
        cf_keys = [
            r[0]
            for r in db.execute(
                text(
                    "SELECT key FROM custom_field_defs WHERE entity = 'person' AND is_active = true"
                )
            ).fetchall()
        ]
    suggested, confidence = suggest_mapping(cols, record_type, cf_keys)

    job_id = uuid.uuid4()
    object_key = f"imports/{job_id}/{filename}"
    store_import_bytes(object_key, raw_bytes)

    db.execute(
        text("""
            INSERT INTO import_jobs (id, record_type, filename, object_key, mapping, status, total_rows, created_by)
            VALUES (:id, :rt, :fn, :ok, :map, 'uploaded', :tot, :cby)
            """),
        {
            "id": str(job_id),
            "rt": record_type,
            "fn": filename,
            "ok": object_key,
            "map": json.dumps(suggested),
            "tot": len(rows),
            "cby": str(current_user.id),
        },
    )
    db.commit()

    return {
        "id": str(job_id),
        "record_type": record_type,
        "filename": filename,
        "total_rows": len(rows),
        "columns": cols,
        "sample_rows": rows[:20],
        "suggested_mapping": suggested,
        "confidence": confidence,
    }


class SaveMappingRequest(BaseModel):
    mapping: dict[str, str | None]
    options: dict[str, Any] = {}
    save_template_name: str | None = None
    model_config = {"extra": "forbid"}


@router.put("/{job_id}/mapping")
def save_mapping(
    job_id: uuid.UUID,
    body: SaveMappingRequest,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    _require_import_perm(current_user, db)
    row = (
        db.execute(
            text("SELECT id, record_type FROM import_jobs WHERE id = :id"), {"id": str(job_id)}
        )
        .mappings()
        .fetchone()
    )
    if not row:
        raise AppError(404, "NOT_FOUND", "Import job not found.")

    db.execute(
        text("UPDATE import_jobs SET mapping = :m, options = :o WHERE id = :id"),
        {"id": str(job_id), "m": json.dumps(body.mapping), "o": json.dumps(body.options)},
    )
    if body.save_template_name:
        db.execute(
            text("""
                INSERT INTO import_templates (id, name, record_type, mapping, options, created_by)
                VALUES (:id, :name, :rt, :m, :o, :cby)
                ON CONFLICT (record_type, name)
                DO UPDATE SET mapping = EXCLUDED.mapping, options = EXCLUDED.options
                """),
            {
                "id": str(uuid.uuid4()),
                "name": body.save_template_name.strip(),
                "rt": row["record_type"],
                "m": json.dumps(body.mapping),
                "o": json.dumps(body.options),
                "cby": str(current_user.id),
            },
        )
    db.commit()
    return {"id": str(job_id), "mapping": body.mapping}


@router.post("/{job_id}/validate")
def validate_job(
    job_id: uuid.UUID,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    _require_import_perm(current_user, db)
    job = (
        db.execute(text("SELECT * FROM import_jobs WHERE id = :id"), {"id": str(job_id)})
        .mappings()
        .fetchone()
    )
    if not job:
        raise AppError(404, "NOT_FOUND", "Import job not found.")

    raw_bytes = load_import_bytes(job["object_key"])
    _, rows = parse_tabular_file(raw_bytes, job["filename"])
    ok_rows, err_rows, errors, preview = validate_import_rows(
        job["record_type"], rows, job["mapping"] or {}
    )
    db.execute(
        text("""
            UPDATE import_jobs
            SET status = 'validated', total_rows = :tot, ok_rows = :ok, error_rows = :err, errors = :errs
            WHERE id = :id
            """),
        {
            "id": str(job_id),
            "tot": len(rows),
            "ok": ok_rows,
            "err": err_rows,
            "errs": json.dumps(errors),
        },
    )
    db.commit()
    return {
        "total_rows": len(rows),
        "ok_rows": ok_rows,
        "error_rows": err_rows,
        "errors": errors,
        "preview": preview,
    }


class RunImportRequest(BaseModel):
    confirm: bool = True
    model_config = {"extra": "forbid"}


@router.post("/{job_id}/run", status_code=202)
def run_job(
    job_id: uuid.UUID,
    body: RunImportRequest,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    _require_import_perm(current_user, db)
    job = (
        db.execute(text("SELECT id, status FROM import_jobs WHERE id = :id"), {"id": str(job_id)})
        .mappings()
        .fetchone()
    )
    if not job:
        raise AppError(404, "NOT_FOUND", "Import job not found.")

    # Execute synchronously in M-3 (streaming 500-row chunks) for deterministic completion & testing
    counts = execute_import_job(db, job_id)
    return {
        "id": str(job_id),
        "status": "done",
        "ok_rows": counts["ok"],
        "error_rows": counts["error"],
    }


@router.get("")
def list_import_jobs(
    current_user: CurrentUser,
    db: DbDep,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
) -> dict[str, Any]:
    _require_import_perm(current_user, db)
    total = db.execute(text("SELECT COUNT(*) FROM import_jobs")).scalar() or 0
    rows = (
        db.execute(
            text("""
                SELECT id, record_type, filename, status, total_rows, ok_rows, error_rows, created_at, finished_at
                FROM import_jobs
                ORDER BY created_at DESC
                LIMIT :lim OFFSET :off
                """),
            {"lim": page_size, "off": (page - 1) * page_size},
        )
        .mappings()
        .fetchall()
    )
    return {
        "items": [
            dict(r)
            | {
                "id": str(r["id"]),
                "created_at": r["created_at"].isoformat() if r["created_at"] else None,
                "finished_at": r["finished_at"].isoformat() if r["finished_at"] else None,
            }
            for r in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/{job_id}")
def get_import_job(
    job_id: uuid.UUID,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    _require_import_perm(current_user, db)
    r = (
        db.execute(text("SELECT * FROM import_jobs WHERE id = :id"), {"id": str(job_id)})
        .mappings()
        .fetchone()
    )
    if not r:
        raise AppError(404, "NOT_FOUND", "Import job not found.")
    return dict(r) | {
        "id": str(r["id"]),
        "template_id": str(r["template_id"]) if r["template_id"] else None,
        "created_by": str(r["created_by"]),
        "created_at": r["created_at"].isoformat() if r["created_at"] else None,
        "finished_at": r["finished_at"].isoformat() if r["finished_at"] else None,
    }


@router.get("/{job_id}/errors.csv")
def download_job_errors(
    job_id: uuid.UUID,
    current_user: CurrentUser,
    db: DbDep,
) -> StreamingResponse:
    _require_import_perm(current_user, db)
    r = (
        db.execute(text("SELECT errors FROM import_jobs WHERE id = :id"), {"id": str(job_id)})
        .mappings()
        .fetchone()
    )
    if not r:
        raise AppError(404, "NOT_FOUND", "Import job not found.")

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["row", "field", "message"])
    for err in r["errors"] or []:
        writer.writerow([err.get("row", ""), err.get("field", ""), err.get("message", "")])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="import_{job_id}_errors.csv"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/{job_id}/cancel")
def cancel_import_job(
    job_id: uuid.UUID,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    _require_import_perm(current_user, db)
    db.execute(
        text(
            "UPDATE import_jobs SET status = 'cancelled' WHERE id = :id AND status IN ('uploaded','validated','running')"
        ),
        {"id": str(job_id)},
    )
    db.commit()
    return {"id": str(job_id), "status": "cancelled"}
