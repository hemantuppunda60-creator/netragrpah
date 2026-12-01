"""Celery tasks for evidence ingestion and case pipeline (spec §10.2)."""

from __future__ import annotations

import contextlib
import os
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import structlog
from sqlalchemy import and_
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.events import publish_live, write_change_event
from app.core.settings_store import get_setting
from app.db.models.analysis import AnalysisRun
from app.db.models.cases import (
    CallRecord,
    Case,
    Evidence,
    LocationEvent,
    Transaction,
)
from app.db.mongo import ensure_mongo_indexes, get_mongo_db
from app.db.session import SessionLocal
from app.pipeline.cleaning import normalize_text
from app.pipeline.extract import extract_entities, extract_relations, extract_structured_edges
from app.pipeline.graph_load import load_evidence_graph
from app.pipeline.parsers import ParseError, parse_evidence_file
from app.pipeline.resolve import resolve_entities
from app.storage.minio_client import get_minio_client
from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _emit_progress(case_id: uuid.UUID, evidence_id: uuid.UUID, step: str, percent: int) -> None:
    publish_live(
        "ingest.progress",
        {
            "case_id": str(case_id),
            "evidence_id": str(evidence_id),
            "step": step,
            "percent": percent,
        },
        case_id=str(case_id),
    )


def _fetch_evidence_to_temp(object_key: str, filename: str) -> Path:
    settings = get_settings()
    suffix = Path(filename).suffix or ".bin"
    fd, tmp_name = tempfile.mkstemp(prefix="ng_ev_", suffix=suffix)
    os.close(fd)
    tmp_path = Path(tmp_name)

    local_fallback = Path("/tmp/netragraph_uploads") / object_key
    if local_fallback.exists():
        tmp_path.write_bytes(local_fallback.read_bytes())
        return tmp_path

    client = get_minio_client()
    client.download_file(settings.MINIO_BUCKET_EVIDENCE, object_key, str(tmp_path))
    return tmp_path


def _write_ingest_log(evidence_id: uuid.UUID, steps: list[dict[str, Any]]) -> None:
    try:
        ensure_mongo_indexes()
        mdb = get_mongo_db()
        mdb.ingest_logs.update_one(
            {"evidence_id": str(evidence_id)},
            {"$set": {"evidence_id": str(evidence_id), "steps": steps}},
            upsert=True,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("ingest_log_mongo_failed", evidence_id=str(evidence_id), error=str(exc))


def run_ingest_evidence(db: Session, evidence_id: str) -> dict[str, Any]:
    """Execute the §10.2 ingestion steps for one evidence record."""
    ev_uuid = uuid.UUID(evidence_id)
    ev = db.get(Evidence, ev_uuid)
    if ev is None or ev.is_deleted:
        return {"status": "missing"}

    steps_log: list[dict[str, Any]] = []
    settings = get_settings()

    def _record_step(name: str, started: datetime, ok: bool, detail: str = "") -> None:
        steps_log.append(
            {
                "name": name,
                "started_at": started.isoformat(),
                "finished_at": _utc_now().isoformat(),
                "ok": ok,
                "detail": detail,
            }
        )

    # Duplicate SHA-256 check within same case (§10.2)
    dup = (
        db.query(Evidence)
        .filter(
            and_(
                Evidence.case_id == ev.case_id,
                Evidence.sha256 == ev.sha256,
                Evidence.id != ev.id,
                Evidence.is_deleted.is_(False),
                Evidence.ingest_status == "done",
            )
        )
        .first()
    )
    if dup is not None:
        t0 = _utc_now()
        ev.ingest_status = "skipped"
        ev.ingest_error = f"Duplicate file (already ingested as {dup.original_filename})"
        ev.ingest_started_at = ev.ingest_started_at or t0
        ev.ingest_finished_at = _utc_now()
        db.commit()
        _record_step("dedup_check", t0, True, ev.ingest_error)
        _write_ingest_log(ev.id, steps_log)
        publish_live(
            "evidence.changed",
            {"case_id": str(ev.case_id), "evidence_id": str(ev.id), "status": "skipped"},
            case_id=str(ev.case_id),
        )
        return {"status": "skipped"}

    tmp_path: Path | None = None
    try:
        # Step 1: Start (5%)
        t_start = _utc_now()
        ev.ingest_status = "processing"
        ev.ingest_error = None
        ev.ingest_started_at = t_start
        case = db.get(Case, ev.case_id)
        if case is not None:
            case.analysis_state = "queued"
        db.commit()
        _record_step("start", t_start, True, "Processing started")
        _emit_progress(ev.case_id, ev.id, "start", 5)

        # Step 2: Fetch (10%)
        t_fetch = _utc_now()
        tmp_path = _fetch_evidence_to_temp(ev.object_key, ev.original_filename)
        _record_step("fetch", t_fetch, True, f"Fetched {ev.size_bytes} bytes")
        _emit_progress(ev.case_id, ev.id, "fetch", 10)

        # Step 3: Parse (30%)
        t_parse = _utc_now()
        ocr_enabled = bool(get_setting("ingest.ocr_enabled", default=True, db=db))
        default_cc = str(get_setting("general.default_country_code", default="91", db=db))
        parsed = parse_evidence_file(
            tmp_path,
            filename=ev.original_filename,
            doc_type=ev.doc_type,
            file_label=ev.label,
            ocr_enabled=ocr_enabled,
            tesseract_langs=settings.TESSERACT_LANGS,
            default_cc=default_cc,
            tz=settings.DEFAULT_TIMEZONE,
        )
        _record_step(
            "parse",
            t_parse,
            True,
            f"pages={len(parsed.get('pages', []))}, rows={parsed.get('row_count', 0)}",
        )
        _emit_progress(ev.case_id, ev.id, "parse", 30)

        # Step 4: Clean & store raw_documents in MongoDB (40%)
        t_clean = _utc_now()
        pages = parsed.get("pages", [])
        cleaned_pages: list[dict[str, Any]] = []
        for p in pages:
            cleaned_pages.append(
                {
                    "page": p["page"],
                    "text": normalize_text(p.get("text", "")),
                    "ocr": bool(p.get("ocr", False)),
                    "ocr_confidence": p.get("ocr_confidence"),
                }
            )
        full_text = "\n\n".join(p["text"] for p in cleaned_pages if p["text"])
        ev.page_count = len(cleaned_pages)
        ev.extracted_chars = len(full_text)
        ev.row_count = parsed.get("row_count")

        ensure_mongo_indexes()
        mdb = get_mongo_db()
        mdb.raw_documents.update_one(
            {"evidence_id": str(ev.id)},
            {
                "$set": {
                    "evidence_id": str(ev.id),
                    "case_id": str(ev.case_id),
                    "filename": ev.original_filename,
                    "doc_type": ev.doc_type,
                    "language": "en",
                    "pages": cleaned_pages,
                    "full_text": full_text,
                    "tables": parsed.get("tables", []),
                    "warnings": parsed.get("warnings", []),
                    "created_at": _utc_now(),
                }
            },
            upsert=True,
        )
        _record_step("clean", t_clean, True, f"extracted_chars={ev.extracted_chars}")
        _emit_progress(ev.case_id, ev.id, "clean", 40)

        # Step 5: Structured data (50%)
        t_struct = _utc_now()
        # Clear any prior rows from this evidence (for reprocess idempotency)
        db.query(CallRecord).filter(CallRecord.evidence_id == ev.id).delete()
        db.query(Transaction).filter(Transaction.evidence_id == ev.id).delete()
        db.query(LocationEvent).filter(LocationEvent.evidence_id == ev.id).delete()

        call_rows = parsed.get("call_records", [])
        if call_rows:
            db.bulk_insert_mappings(
                CallRecord,
                [{"case_id": ev.case_id, "evidence_id": ev.id, **r} for r in call_rows],
            )
        txn_rows = parsed.get("transactions", [])
        if txn_rows:
            db.bulk_insert_mappings(
                Transaction,
                [{"case_id": ev.case_id, "evidence_id": ev.id, **r} for r in txn_rows],
            )
        loc_rows = parsed.get("location_events", [])
        if loc_rows:
            db.bulk_insert_mappings(
                LocationEvent,
                [{"case_id": ev.case_id, "evidence_id": ev.id, **r} for r in loc_rows],
            )
        db.flush()
        _record_step(
            "structured_data",
            t_struct,
            True,
            f"calls={len(call_rows)}, txns={len(txn_rows)}, locs={len(loc_rows)}",
        )
        _emit_progress(ev.case_id, ev.id, "structured_data", 50)

        # Step 6: Extract entities (65%)
        t_ent = _utc_now()
        entities = extract_entities(db, case_id=ev.case_id, pages=cleaned_pages)
        _record_step("extract_entities", t_ent, True, f"entities={len(entities)}")
        _emit_progress(ev.case_id, ev.id, "extract_entities", 65)

        # Step 7: Extract relations (75%)
        t_rel = _utc_now()
        relations = extract_relations(db, pages=cleaned_pages, entities=entities)
        structured_edges = extract_structured_edges(db, case_id=ev.case_id, evidence_id=ev.id)
        _record_step(
            "extract_relations",
            t_rel,
            True,
            f"relations={len(relations)}, structured={len(structured_edges)}",
        )
        _emit_progress(ev.case_id, ev.id, "extract_relations", 75)

        # Step 8: Resolve (85%)
        t_res = _utc_now()
        entities, registry_links = resolve_entities(
            db, case_id=ev.case_id, entities=entities, relations=relations
        )
        mdb.extraction_results.update_one(
            {"evidence_id": str(ev.id)},
            {
                "$set": {
                    "evidence_id": str(ev.id),
                    "case_id": str(ev.case_id),
                    "run_id": None,
                    "status": "done",
                    "entities": entities,
                    "relations": relations,
                    "stats": {
                        "entity_count": len(entities),
                        "relation_count": len(relations),
                        "structured_edge_count": len(structured_edges),
                        "unresolved_people": sum(
                            1 for e in entities if e.get("resolution_status") == "unresolved"
                        ),
                    },
                    "created_at": _utc_now(),
                }
            },
            upsert=True,
        )
        _record_step(
            "resolve",
            t_res,
            True,
            f"registry_links={len(registry_links)}",
        )
        _emit_progress(ev.case_id, ev.id, "resolve", 85)

        # Step 9: Load graph (95%)
        t_grp = _utc_now()
        if case is not None:
            g_stats = load_evidence_graph(
                db,
                case=case,
                evidence_id=ev.id,
                entities=entities,
                relations=relations,
                structured_edges=structured_edges,
                registry_links=registry_links,
            )
            _record_step(
                "load_graph",
                t_grp,
                True,
                f"nodes={g_stats['nodes']}, links={g_stats['links']}",
            )
        _emit_progress(ev.case_id, ev.id, "load_graph", 95)

        # Step 10: Finish (100%)
        t_fin = _utc_now()
        ev.ingest_status = "done"
        ev.ingest_finished_at = t_fin
        write_change_event(
            db,
            kind="graph.loaded",
            case_id=ev.case_id,
            entity_ref=str(ev.id),
            payload={"evidence_id": str(ev.id), "case_id": str(ev.case_id)},
        )
        db.commit()
        _record_step("finish", t_fin, True, "Ingestion complete")
        _write_ingest_log(ev.id, steps_log)

        publish_live(
            "ingest.done",
            {"case_id": str(ev.case_id), "evidence_id": str(ev.id)},
            case_id=str(ev.case_id),
        )
        publish_live(
            "evidence.changed",
            {"case_id": str(ev.case_id), "evidence_id": str(ev.id), "status": "done"},
            case_id=str(ev.case_id),
        )
        return {"status": "done", "evidence_id": str(ev.id)}

    except ParseError as exc:
        ev = db.get(Evidence, ev_uuid)
        if ev is not None:
            ev.ingest_status = "failed"
            ev.ingest_error = str(exc)
            ev.ingest_finished_at = _utc_now()
            db.commit()
            _record_step("parse", _utc_now(), False, str(exc))
            _write_ingest_log(ev.id, steps_log)
            publish_live(
                "ingest.failed",
                {"case_id": str(ev.case_id), "evidence_id": str(ev.id), "error": str(exc)},
                case_id=str(ev.case_id),
            )
            publish_live(
                "evidence.changed",
                {"case_id": str(ev.case_id), "evidence_id": str(ev.id), "status": "failed"},
                case_id=str(ev.case_id),
            )
        return {"status": "failed", "error": str(exc), "retryable": False}

    except Exception as exc:
        db.rollback()
        _record_step("error", _utc_now(), False, str(exc))
        _write_ingest_log(ev_uuid, steps_log)
        raise

    finally:
        if tmp_path is not None and tmp_path.exists():
            with contextlib.suppress(OSError):
                tmp_path.unlink()


@celery_app.task(
    name="app.pipeline.tasks.ingest_evidence", queue="ingest", bind=True, max_retries=2
)
def ingest_evidence(self: Any, evidence_id: str) -> dict[str, Any]:
    """Celery wrapper around run_ingest_evidence with Redis lock and retry."""
    settings = get_settings()
    lock = None
    try:
        import redis

        r = redis.from_url(settings.REDIS_URL)
        lock = r.lock(f"lock:evidence:{evidence_id}", timeout=600)
        if not lock.acquire(blocking=False):
            return {"status": "locked"}
    except Exception:
        lock = None

    db = SessionLocal()
    try:
        return run_ingest_evidence(db, evidence_id)
    except Exception as exc:
        retries = getattr(self.request, "retries", 0)
        if retries < 2:
            delay = 30 if retries == 0 else 300
            raise self.retry(exc=exc, countdown=delay) from exc
        ev = db.get(Evidence, uuid.UUID(evidence_id))
        if ev is not None:
            ev.ingest_status = "failed"
            ev.ingest_error = f"Infrastructure error: {exc}"
            ev.ingest_finished_at = _utc_now()
            db.commit()
            publish_live(
                "ingest.failed",
                {"case_id": str(ev.case_id), "evidence_id": str(ev.id), "error": ev.ingest_error},
                case_id=str(ev.case_id),
            )
        return {"status": "failed", "error": str(exc)}
    finally:
        db.close()
        if lock is not None:
            with contextlib.suppress(Exception):
                lock.release()


def run_analyse_case(
    db: Session,
    case_id: str,
    *,
    mode: str = "full",
    trigger: str = "evidence",
) -> dict[str, Any]:
    """Execute §10.9 case analysis skeleton (graph version + run tracking + live events)."""
    cid = uuid.UUID(case_id)
    case = db.get(Case, cid)
    if case is None or case.is_deleted:
        return {"status": "missing"}

    run = AnalysisRun(case_id=cid, trigger=trigger, state="running")
    db.add(run)
    case.analysis_state = "running"
    db.commit()
    db.refresh(run)

    publish_live(
        "analysis.started",
        {"case_id": case_id, "run_id": str(run.id), "mode": mode},
        case_id=case_id,
    )

    try:
        from app.neo.client import get_neo4j_driver

        driver = get_neo4j_driver()
        with driver.session() as session:
            rec = session.run(
                """
                MATCH (c:Case {case_id: $cid})-[:INCLUDES]->(e)
                WITH count(DISTINCT e) AS node_count
                OPTIONAL MATCH ()-[l:LINK {case_id: $cid}]->()
                RETURN node_count, count(DISTINCT l) AS edge_count
                """,
                cid=case_id,
            ).single()
            node_count = int(rec["node_count"]) if rec else 0
            edge_count = int(rec["edge_count"]) if rec else 0

        case.graph_version = int(case.graph_version or 0) + 1
        case.analysis_state = "idle"
        case.analysis_updated_at = _utc_now()
        run.state = "done"
        run.finished_at = _utc_now()
        run.stats = {"nodes": node_count, "edges": edge_count, "mode": mode}
        run.diff = {"new_nodes": node_count, "new_links": edge_count}
        db.commit()

        publish_live(
            "analysis.done",
            {
                "case_id": case_id,
                "run_id": str(run.id),
                "graph_version": case.graph_version,
                "stats": run.stats,
            },
            case_id=case_id,
        )
        return {"status": "done", "run_id": str(run.id), "graph_version": case.graph_version}
    except Exception as exc:
        case.analysis_state = "failed"
        run.state = "failed"
        run.finished_at = _utc_now()
        run.error = str(exc)[:500]
        db.commit()
        return {"status": "failed", "error": str(exc)}


@celery_app.task(name="app.pipeline.tasks.analyse_case", queue="analytics", bind=True)
def analyse_case(
    self: Any, case_id: str, mode: str = "full", trigger: str = "evidence"
) -> dict[str, Any]:
    """Celery wrapper for run_analyse_case with Redis lock and rerun coalescing (§10.9)."""
    settings = get_settings()
    r = None
    lock = None
    try:
        import redis

        r = redis.from_url(settings.REDIS_URL)
        lock = r.lock(f"lock:case:{case_id}:analysis", timeout=600)
        if not lock.acquire(blocking=False):
            r.set(f"rerun:{case_id}", mode, ex=600)
            return {"status": "coalesced"}
    except Exception:
        lock = None

    db = SessionLocal()
    try:
        res = run_analyse_case(db, case_id, mode=mode, trigger=trigger)
        if r is not None:
            rerun_mode = r.get(f"rerun:{case_id}")
            if rerun_mode:
                r.delete(f"rerun:{case_id}")
                res = run_analyse_case(
                    db,
                    case_id,
                    mode=rerun_mode.decode() if isinstance(rerun_mode, bytes) else str(rerun_mode),
                    trigger="coalesced",
                )
        return res
    finally:
        db.close()
        if lock is not None:
            with contextlib.suppress(Exception):
                lock.release()
