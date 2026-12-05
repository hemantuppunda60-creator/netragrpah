"""Case summary generation and ReportLab PDF report export API (spec §9.11 & §12.3)."""

from __future__ import annotations

import hashlib
import io
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.config import get_settings
from app.core.audit import write_audit
from app.core.errors import AppError
from app.core.permissions import REPORT_EXPORT, SUMMARY_GENERATE
from app.core.scoping import can_view_case
from app.core.settings_store import get_setting
from app.db.models.analysis import AnalysisFlag
from app.db.models.cases import Case, Evidence
from app.db.models.chat_reports import Report
from app.db.models.org import OrgUnit
from app.deps import CurrentUser, DbDep, require_permission
from app.neo.client import get_neo4j_driver
from app.pipeline.pdf_report import build_case_pdf_bytes
from app.pipeline.summary import build_case_summary
from app.storage.minio_client import get_minio_client

router = APIRouter(tags=["reports"])


def _resolve_case(db: DbDep, case_id: str, user: CurrentUser) -> Case:
    try:
        cid = uuid.UUID(case_id)
    except ValueError as exc:
        raise AppError(404, "NOT_FOUND", "Case not found.") from exc
    case = db.get(Case, cid)
    if case is None or case.is_deleted or not can_view_case(db, user, case):
        raise AppError(404, "NOT_FOUND", "Case not found.")
    return case


def _store_report_pdf(object_key: str, data: bytes) -> None:
    settings = get_settings()
    try:
        client = get_minio_client()
        client.put_object(
            Bucket=settings.MINIO_BUCKET_REPORTS,
            Key=object_key,
            Body=data,
            ContentType="application/pdf",
        )
    except Exception:
        fallback = Path("/tmp/netragraph_reports") / object_key
        fallback.parent.mkdir(parents=True, exist_ok=True)
        fallback.write_bytes(data)


def _load_report_pdf(object_key: str) -> bytes:
    settings = get_settings()
    try:
        client = get_minio_client()
        obj = client.get_object(Bucket=settings.MINIO_BUCKET_REPORTS, Key=object_key)
        return obj["Body"].read()
    except Exception as exc:
        fallback = Path("/tmp/netragraph_reports") / object_key
        if fallback.exists():
            return fallback.read_bytes()
        raise AppError(404, "NOT_FOUND", "Report file not found.") from exc


class SummaryRequest(BaseModel):
    mode: str = "auto"


@router.post("/cases/{case_id}/summary", dependencies=[require_permission(SUMMARY_GENERATE)])
def generate_summary(
    case_id: str,
    body: SummaryRequest,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    case = _resolve_case(db, case_id, current_user)
    mode = body.mode if body.mode in ("auto", "template") else "auto"
    return build_case_summary(db, case, current_user, mode=mode)


class CreateReportRequest(BaseModel):
    include: list[str] = ["summary", "people", "flags", "evidence_list"]
    graph_png: str | None = None


@router.post(
    "/cases/{case_id}/reports", status_code=201, dependencies=[require_permission(REPORT_EXPORT)]
)
def create_report(
    case_id: str,
    body: CreateReportRequest,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    case = _resolve_case(db, case_id, current_user)
    report_id = uuid.uuid4()
    summary_data = build_case_summary(db, case, current_user, mode="auto")

    people_rows: list[list[str]] = []
    try:
        with get_neo4j_driver().session() as session:
            nodes = session.run(
                """
                MATCH (c:Case {case_id: $cid})-[i:INCLUDES]->(e)
                RETURN coalesce(e.name, e.value, e.key) AS label, labels(e)[0] AS type,
                       i.attention AS attention, i.attention_reasons AS reasons
                ORDER BY coalesce(i.attention, 0) DESC LIMIT 15
                """,
                cid=str(case.id),
            ).data()
            for n in nodes:
                people_rows.append(
                    [
                        str(n.get("label") or ""),
                        str(n.get("type") or ""),
                        f"{float(n.get('attention') or 0.0):.3f}",
                        "; ".join(n.get("reasons") or [])[:90],
                    ]
                )
    except Exception:
        pass

    flags = db.query(AnalysisFlag).filter(AnalysisFlag.case_id == case.id).all()
    flag_rows = [
        [
            fl.kind,
            fl.subject_label or fl.subject_key,
            str(fl.score or ""),
            (fl.reasons[0] if fl.reasons else "")[:90],
        ]
        for fl in flags
    ]

    evs = (
        db.query(Evidence).filter(Evidence.case_id == case.id, Evidence.is_deleted.is_(False)).all()
    )
    evidence_rows = [
        [
            ev.original_filename[:35],
            ev.doc_type,
            ev.uploaded_at.strftime("%Y-%m-%d"),
            (ev.sha256 or "")[:12],
        ]
        for ev in evs
    ]

    org_name = str(get_setting("org.name", "NetraGraph", db=db) or "NetraGraph")
    branch = db.get(OrgUnit, current_user.branch_id) if current_user.branch_id else None
    pdf_bytes = build_case_pdf_bytes(
        org_name=org_name,
        report_id=report_id,
        case_code=case.case_code,
        case_title=case.title,
        generated_by_name=current_user.full_name,
        generated_by_role=current_user.role,
        branch_name=branch.name if branch else "HQ",
        summary_data=summary_data,
        people_rows=people_rows,
        flag_rows=flag_rows,
        evidence_rows=evidence_rows,
        include=body.include,
        graph_png_b64=body.graph_png,
    )

    sha = hashlib.sha256(pdf_bytes).hexdigest()
    object_key = f"{case.id}/{report_id}.pdf"
    _store_report_pdf(object_key, pdf_bytes)

    rep = Report(
        id=report_id,
        case_id=case.id,
        kind="case_summary",
        object_key=object_key,
        params={
            "include": body.include,
            "sha256": sha,
            "generated_with": summary_data["generated_with"],
        },
        generated_by=current_user.id,
    )
    db.add(rep)
    write_audit(
        db,
        action="report.export",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="report",
        object_id=str(report_id),
        details={"case_id": str(case.id), "sha256": sha},
    )
    db.commit()
    return {
        "id": str(rep.id),
        "case_id": str(case.id),
        "sha256": sha,
        "generated_at": rep.generated_at.isoformat(),
    }


@router.get("/cases/{case_id}/reports", dependencies=[require_permission(REPORT_EXPORT)])
def list_case_reports(case_id: str, current_user: CurrentUser, db: DbDep) -> dict[str, Any]:
    case = _resolve_case(db, case_id, current_user)
    rows = (
        db.query(Report)
        .filter(Report.case_id == case.id)
        .order_by(Report.generated_at.desc())
        .all()
    )
    return {
        "items": [
            {
                "id": str(r.id),
                "kind": r.kind,
                "params": r.params,
                "generated_at": r.generated_at.isoformat(),
            }
            for r in rows
        ]
    }


@router.get("/reports/{report_id}/download", dependencies=[require_permission(REPORT_EXPORT)])
def download_report(report_id: str, current_user: CurrentUser, db: DbDep) -> StreamingResponse:
    try:
        rid = uuid.UUID(report_id)
    except ValueError as exc:
        raise AppError(404, "NOT_FOUND", "Report not found.") from exc
    rep = db.get(Report, rid)
    if rep is None:
        raise AppError(404, "NOT_FOUND", "Report not found.")
    case = _resolve_case(db, str(rep.case_id), current_user)
    pdf_bytes = _load_report_pdf(rep.object_key)
    write_audit(
        db,
        action="report.export",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="report",
        object_id=str(rep.id),
        details={"case_id": str(case.id), "download": True},
    )
    db.commit()
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{case.case_code.replace("/", "_")}_{rep.id}.pdf"',
            "X-Content-Type-Options": "nosniff",
        },
    )
