"""Evidence upload, listing, download, reprocess, and soft delete (spec §9.7)."""

from __future__ import annotations

import hashlib
import io
import mimetypes
import re
import uuid
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.config import get_settings
from app.core.audit import write_audit
from app.core.errors import AppError
from app.core.events import write_change_event
from app.core.permissions import CASE_WRITE, EVIDENCE_DELETE, EVIDENCE_READ, EVIDENCE_UPLOAD
from app.core.scoping import can_edit_case, can_view_case
from app.core.settings_store import get_setting
from app.db.models.cases import Case, Evidence
from app.db.models.config import DictionaryTerm
from app.db.models.registry import Person
from app.db.models.user import User
from app.db.mongo import get_mongo_db
from app.deps import CurrentUser, DbDep, require_permission
from app.pipeline.graph_load import rekey_person_graph
from app.services.case_service import require_case_edit, resolve_case_or_404
from app.storage.minio_client import get_minio_client

router = APIRouter(tags=["evidence"])

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._\-]+")


def _safe_filename(name: str) -> str:
    base = Path(name or "upload.bin").name
    cleaned = _SAFE_NAME_RE.sub("_", base).strip("._")
    return cleaned or "upload.bin"


def _store_evidence_bytes(object_key: str, data: bytes, content_type: str) -> None:
    settings = get_settings()
    try:
        client = get_minio_client()
        client.put_object(
            Bucket=settings.MINIO_BUCKET_EVIDENCE,
            Key=object_key,
            Body=data,
            ContentType=content_type or "application/octet-stream",
        )
    except Exception:
        fallback = Path("/tmp/netragraph_uploads") / object_key
        fallback.parent.mkdir(parents=True, exist_ok=True)
        fallback.write_bytes(data)


def _read_evidence_bytes(object_key: str) -> bytes:
    fallback = Path("/tmp/netragraph_uploads") / object_key
    if fallback.exists():
        return fallback.read_bytes()
    settings = get_settings()
    client = get_minio_client()
    obj = client.get_object(Bucket=settings.MINIO_BUCKET_EVIDENCE, Key=object_key)
    return obj["Body"].read()


def _serialize_evidence(ev: Evidence, uploader: User | None = None) -> dict[str, Any]:
    return {
        "id": str(ev.id),
        "case_id": str(ev.case_id),
        "doc_type": ev.doc_type,
        "label": ev.label,
        "original_filename": ev.original_filename,
        "mime_type": ev.mime_type,
        "size_bytes": ev.size_bytes,
        "sha256": ev.sha256,
        "ingest_status": ev.ingest_status,
        "ingest_error": ev.ingest_error,
        "ingest_started_at": ev.ingest_started_at.isoformat() if ev.ingest_started_at else None,
        "ingest_finished_at": ev.ingest_finished_at.isoformat() if ev.ingest_finished_at else None,
        "page_count": ev.page_count,
        "extracted_chars": ev.extracted_chars,
        "row_count": ev.row_count,
        "uploaded_by": str(ev.uploaded_by),
        "uploaded_by_name": uploader.full_name if uploader else None,
        "uploaded_at": ev.uploaded_at.isoformat(),
    }


def _resolve_evidence_or_404(db: DbDep, evidence_id: str, user: User) -> tuple[Evidence, Case]:
    ev = db.get(Evidence, uuid.UUID(evidence_id))
    if ev is None or ev.is_deleted:
        raise AppError(404, "NOT_FOUND", "Evidence not found.")
    case = db.get(Case, ev.case_id)
    if case is None or case.is_deleted or not can_view_case(db, user, case):
        raise AppError(403, "FORBIDDEN", "You do not have access to this evidence.")
    return ev, case


class PasteTextIn(BaseModel):
    title: str
    text: str
    doc_type: str = "complaint"


@router.get("/cases/{case_id}/evidence", dependencies=[require_permission(EVIDENCE_READ)])
def list_case_evidence(
    case_id: str,
    current_user: CurrentUser,
    db: DbDep,
    doc_type: str | None = Query(None),
    ingest_status: str | None = Query(None),
) -> dict[str, Any]:
    case = resolve_case_or_404(db, case_id, current_user)
    q = (
        db.query(Evidence, User)
        .join(User, User.id == Evidence.uploaded_by)
        .filter(Evidence.case_id == case.id, Evidence.is_deleted.is_(False))
    )
    if doc_type:
        q = q.filter(Evidence.doc_type == doc_type)
    if ingest_status:
        q = q.filter(Evidence.ingest_status == ingest_status)
    rows = q.order_by(Evidence.uploaded_at.desc()).all()
    return {"items": [_serialize_evidence(ev, u) for ev, u in rows]}


@router.post(
    "/cases/{case_id}/evidence",
    status_code=202,
    dependencies=[require_permission(EVIDENCE_UPLOAD)],
)
async def upload_evidence(
    case_id: str,
    current_user: CurrentUser,
    db: DbDep,
    files: Annotated[list[UploadFile], File(...)],
    doc_type: str = Form("other"),
    labels: Annotated[list[str] | None, Form()] = None,
) -> dict[str, Any]:
    case = require_case_edit(db, case_id, current_user)

    allowed_raw = get_setting(
        "ingest.allowed_types",
        default=["pdf", "docx", "txt", "csv", "xlsx", "json", "jpg", "jpeg", "png"],
        db=db,
    )
    if isinstance(allowed_raw, str):
        allowed_exts = {x.strip().lower().lstrip(".") for x in allowed_raw.split(",") if x.strip()}
    else:
        allowed_exts = {str(x).strip().lower().lstrip(".") for x in allowed_raw}
    allowed_exts.update({"mp4", "mov", "avi", "mkv", "webm"})

    max_mb = int(get_setting("ingest.max_file_mb", default=50, db=db) or 50)
    max_bytes = max_mb * 1024 * 1024

    items: list[dict[str, Any]] = []
    warnings: list[str] = []

    expanded_entries: list[tuple[str, bytes, str, str | None]] = []

    for idx, f in enumerate(files):
        raw_name = f.filename or "upload.bin"
        ext = Path(raw_name).suffix.lower().lstrip(".")
        label_val = labels[idx] if labels and idx < len(labels) else None
        data = await f.read()
        if len(data) > max_bytes:
            raise AppError(
                413,
                "FILE_TOO_LARGE",
                f"File '{raw_name}' exceeds {max_mb} MB limit.",
            )

        if ext == "zip":
            try:
                zf = zipfile.ZipFile(io.BytesIO(data))
            except zipfile.BadZipFile as exc:
                raise AppError(
                    422, "INVALID_ZIP", f"'{raw_name}' is not a valid ZIP archive."
                ) from exc
            total_uncompressed = 0
            max_uncompressed = max_bytes * 5
            with zf:
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    inner_name = Path(info.filename).name
                    if (
                        not inner_name
                        or info.filename.startswith("__MACOSX/")
                        or inner_name.startswith("._")
                    ):
                        continue
                    inner_ext = Path(inner_name).suffix.lower().lstrip(".")
                    if allowed_exts and inner_ext not in allowed_exts:
                        warnings.append(
                            f"Skipped '{info.filename}' inside '{raw_name}': unsupported type '.{inner_ext}'."
                        )
                        continue
                    total_uncompressed += info.file_size
                    if total_uncompressed > max_uncompressed:
                        raise AppError(
                            413,
                            "FILE_TOO_LARGE",
                            f"Uncompressed contents of '{raw_name}' exceed {max_mb * 5} MB limit.",
                        )
                    entry_bytes = zf.read(info.filename)
                    entry_mime = mimetypes.guess_type(inner_name)[0] or "application/octet-stream"
                    expanded_entries.append((inner_name, entry_bytes, entry_mime, label_val))
            continue

        if allowed_exts and ext not in allowed_exts:
            raise AppError(
                422,
                "UNSUPPORTED_TYPE",
                f"File type '.{ext}' is not allowed.",
            )
        expanded_entries.append(
            (raw_name, data, f.content_type or "application/octet-stream", label_val)
        )

    for raw_name, data, mime, label_val in expanded_entries:
        sha = hashlib.sha256(data).hexdigest()
        ev_id = uuid.uuid4()
        safe = _safe_filename(raw_name)
        object_key = f"evidence/{case.id}/{ev_id}/{safe}"
        _store_evidence_bytes(object_key, data, mime)

        ev = Evidence(
            id=ev_id,
            case_id=case.id,
            doc_type=doc_type,
            label=label_val,
            original_filename=raw_name,
            mime_type=mime,
            size_bytes=len(data),
            sha256=sha,
            object_key=object_key,
            ingest_status="pending",
            uploaded_by=current_user.id,
        )
        db.add(ev)
        db.flush()

        write_audit(
            db,
            action="evidence.upload",
            user_id=current_user.id,
            officer_id=current_user.officer_id,
            object_type="evidence",
            object_id=str(ev.id),
            details={"case_id": str(case.id), "filename": raw_name, "doc_type": doc_type},
        )
        write_change_event(
            db,
            kind="evidence.uploaded",
            case_id=case.id,
            entity_ref=str(ev.id),
            payload={"evidence_id": str(ev.id), "case_id": str(case.id)},
        )
        items.append({"id": str(ev.id), "ingest_status": "pending", "filename": raw_name})

    db.commit()
    return {"items": items, "warnings": warnings}


@router.post(
    "/cases/{case_id}/evidence/paste",
    status_code=202,
    dependencies=[require_permission(EVIDENCE_UPLOAD)],
)
def paste_text_evidence(
    case_id: str,
    body: PasteTextIn,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    case = require_case_edit(db, case_id, current_user)
    clean_text = (body.text or "").strip()
    if not clean_text:
        raise AppError(422, "VALIDATION_ERROR", "Text content cannot be empty.")

    data = clean_text.encode("utf-8")
    sha = hashlib.sha256(data).hexdigest()
    ev_id = uuid.uuid4()
    safe = _safe_filename(f"{body.title or 'pasted_note'}.txt")
    if not safe.endswith(".txt"):
        safe += ".txt"
    object_key = f"evidence/{case.id}/{ev_id}/{safe}"
    _store_evidence_bytes(object_key, data, "text/plain")

    ev = Evidence(
        id=ev_id,
        case_id=case.id,
        doc_type=body.doc_type or "complaint",
        label=body.title,
        original_filename=safe,
        mime_type="text/plain",
        size_bytes=len(data),
        sha256=sha,
        object_key=object_key,
        ingest_status="pending",
        uploaded_by=current_user.id,
    )
    db.add(ev)
    db.flush()
    write_audit(
        db,
        action="evidence.upload",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="evidence",
        object_id=str(ev.id),
        details={"case_id": str(case.id), "filename": safe, "pasted": True},
    )
    write_change_event(
        db,
        kind="evidence.uploaded",
        case_id=case.id,
        entity_ref=str(ev.id),
        payload={"evidence_id": str(ev.id), "case_id": str(case.id)},
    )
    db.commit()
    return {
        "items": [{"id": str(ev.id), "ingest_status": "pending", "filename": safe}],
        "warnings": [],
    }


@router.get("/evidence/{evidence_id}", dependencies=[require_permission(EVIDENCE_READ)])
def get_evidence_detail(
    evidence_id: str,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    ev, _ = _resolve_evidence_or_404(db, evidence_id, current_user)
    uploader = db.get(User, ev.uploaded_by)
    data = _serialize_evidence(ev, uploader)
    data["entity_count"] = 0
    data["relation_count"] = 0
    try:
        mdb = get_mongo_db()
        raw_doc = mdb.raw_documents.find_one({"evidence_id": str(ev.id)}, {"_id": 0})
        log_doc = mdb.ingest_logs.find_one({"evidence_id": str(ev.id)}, {"_id": 0})
        data["raw_document"] = raw_doc
        data["ingest_log"] = log_doc.get("steps", []) if log_doc else []
    except Exception:
        data["raw_document"] = None
        data["ingest_log"] = []
    return data


@router.get("/evidence/{evidence_id}/download", dependencies=[require_permission(EVIDENCE_READ)])
def download_evidence(
    evidence_id: str,
    current_user: CurrentUser,
    db: DbDep,
) -> StreamingResponse:
    ev, _ = _resolve_evidence_or_404(db, evidence_id, current_user)
    data = _read_evidence_bytes(ev.object_key)
    write_audit(
        db,
        action="evidence.download",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="evidence",
        object_id=str(ev.id),
        details={"case_id": str(ev.case_id), "filename": ev.original_filename},
    )
    db.commit()
    return StreamingResponse(
        io.BytesIO(data),
        media_type=ev.mime_type or "application/octet-stream",
        headers={"Content-Disposition": f'inline; filename="{ev.original_filename}"'},
    )


@router.post(
    "/evidence/{evidence_id}/reprocess", dependencies=[require_permission(EVIDENCE_UPLOAD)]
)
def reprocess_evidence(
    evidence_id: str,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    ev, case = _resolve_evidence_or_404(db, evidence_id, current_user)
    if not can_edit_case(db, current_user, case):
        raise AppError(403, "FORBIDDEN", "Write access to this case is required.")
    ev.ingest_status = "pending"
    ev.ingest_error = None
    write_audit(
        db,
        action="evidence.reprocess",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="evidence",
        object_id=str(ev.id),
        details={"case_id": str(case.id)},
    )
    write_change_event(
        db,
        kind="evidence.reprocess",
        case_id=case.id,
        entity_ref=str(ev.id),
        payload={"evidence_id": str(ev.id), "case_id": str(case.id)},
    )
    db.commit()
    return {"id": str(ev.id), "ingest_status": "pending"}


@router.delete("/evidence/{evidence_id}", dependencies=[require_permission(EVIDENCE_DELETE)])
def delete_evidence(
    evidence_id: str,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    ev, case = _resolve_evidence_or_404(db, evidence_id, current_user)
    if not can_edit_case(db, current_user, case):
        raise AppError(403, "FORBIDDEN", "Write access to this case is required.")
    ev.is_deleted = True
    write_audit(
        db,
        action="evidence.delete",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="evidence",
        object_id=str(ev.id),
        details={"case_id": str(case.id), "filename": ev.original_filename},
    )
    write_change_event(
        db,
        kind="evidence.deleted",
        case_id=case.id,
        entity_ref=str(ev.id),
        payload={"evidence_id": str(ev.id), "case_id": str(case.id)},
    )
    db.commit()
    return {"deleted": True, "id": str(ev.id)}


class EntityCorrectIn(BaseModel):
    action: str
    new_type: str | None = None
    person_code: str | None = None


@router.get("/evidence/{evidence_id}/extraction", dependencies=[require_permission(EVIDENCE_READ)])
def get_evidence_extraction(
    evidence_id: str,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    ev, _ = _resolve_evidence_or_404(db, evidence_id, current_user)
    mdb = get_mongo_db()
    doc = mdb.extraction_results.find_one({"evidence_id": str(ev.id)}, {"_id": 0})
    if not doc:
        return {"evidence_id": str(ev.id), "entities": [], "relations": [], "stats": {}}
    return doc


@router.post(
    "/evidence/{evidence_id}/entities/{entity_id}/correct",
    dependencies=[require_permission(CASE_WRITE)],
)
def correct_extracted_entity(
    evidence_id: str,
    entity_id: str,
    body: EntityCorrectIn,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    if body.action not in ("reject", "retype", "link_person", "add"):
        raise AppError(422, "VALIDATION_ERROR", "Invalid correction action.")

    ev, case = _resolve_evidence_or_404(db, evidence_id, current_user)
    if not can_edit_case(db, current_user, case):
        raise AppError(403, "FORBIDDEN", "Write access to this case is required.")

    mdb = get_mongo_db()
    doc = mdb.extraction_results.find_one({"evidence_id": str(ev.id)})
    if not doc:
        raise AppError(404, "NOT_FOUND", "Extraction result not found.")

    entities = doc.get("entities", [])
    target_ent = next((e for e in entities if e.get("id") == entity_id), None)
    if target_ent is None:
        raise AppError(404, "NOT_FOUND", "Entity not found in extraction.")

    mdb.entity_corrections.insert_one(
        {
            "case_id": str(case.id),
            "evidence_id": str(ev.id),
            "text": target_ent.get("text"),
            "normalized": target_ent.get("normalized"),
            "action": body.action,
            "new_type": body.new_type,
            "person_code": body.person_code,
            "user_id": str(current_user.id),
            "created_at": datetime.now(UTC),
        }
    )

    if body.action == "link_person" and body.person_code:
        person = (
            db.query(Person)
            .filter(Person.person_code == body.person_code, Person.is_deleted.is_(False))
            .first()
        )
        if person is None:
            raise AppError(404, "NOT_FOUND", "Target registry person not found.")
        old_key = target_ent.get("graph_key")
        target_ent["graph_key"] = person.person_code
        target_ent["person_id"] = str(person.id)
        target_ent["person_status"] = person.status
        target_ent["resolution_status"] = "resolved"
        target_ent["matched_by"] = "manual"
        mdb.extraction_results.update_one(
            {"evidence_id": str(ev.id)},
            {"$set": {"entities": entities}},
        )
        if old_key and old_key.startswith("U:"):
            rekey_person_graph(
                old_key,
                person.person_code,
                person_id=str(person.id),
                name=person.full_name,
                status=person.status,
            )
        # Feed learning dictionary (§10.6c)
        term_text = (target_ent.get("text") or "").strip()
        if term_text:
            exists_term = (
                db.query(DictionaryTerm)
                .filter(
                    DictionaryTerm.dictionary == "aliases",
                    DictionaryTerm.term == term_text,
                    DictionaryTerm.canonical == person.person_code,
                )
                .first()
            )
            if not exists_term:
                db.add(
                    DictionaryTerm(
                        dictionary="aliases",
                        term=term_text,
                        canonical=person.person_code,
                        entity_type="Person",
                        source="learned",
                    )
                )
    elif body.action == "retype" and body.new_type:
        target_ent["type"] = body.new_type
        mdb.extraction_results.update_one(
            {"evidence_id": str(ev.id)},
            {"$set": {"entities": entities}},
        )
    elif body.action == "reject":
        target_ent["resolution_status"] = "rejected"
        mdb.extraction_results.update_one(
            {"evidence_id": str(ev.id)},
            {"$set": {"entities": entities}},
        )

    write_audit(
        db,
        action="entity.correct",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="evidence",
        object_id=str(ev.id),
        details={"entity_id": entity_id, "action": body.action, "person_code": body.person_code},
    )
    write_change_event(
        db,
        kind="case.people_changed",
        case_id=case.id,
        entity_ref=str(ev.id),
        payload={"case_id": str(case.id), "evidence_id": str(ev.id)},
    )
    db.commit()
    return {"ok": True, "entity": target_ent}
