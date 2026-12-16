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
from app.db.models.analysis import AnalysisFlag, AnalysisRun, LinkPrediction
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
                Evidence.size_bytes > 0,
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

        if ev.doc_type in ("complaint", "fir") and full_text.strip():
            parent_case = db.get(Case, ev.case_id)
            if parent_case is not None and not (parent_case.description or "").strip():
                parent_case.description = full_text.strip()[:500]
                db.commit()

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


def _restore_accepted_predictions(db: Session, cid: uuid.UUID, case_id: str) -> None:
    """Ensure accepted LinkPrediction rows in PostgreSQL exist as verified :LINK edges in Neo4j."""
    from app.neo.client import get_neo4j_driver

    accepted_preds = [
        {
            "id": str(lp.id),
            "src_key": lp.src_key,
            "dst_key": lp.dst_key,
            "pair": f"{lp.src_key}->{lp.dst_key}",
            "score": float(lp.score),
        }
        for lp in db.query(LinkPrediction)
        .filter(LinkPrediction.case_id == cid, LinkPrediction.state == "accepted")
        .all()
    ]
    if not accepted_preds:
        return
    driver = get_neo4j_driver()
    with driver.session() as session:
        session.run(
            """
            UNWIND $rows AS row
            MATCH (a {key: row.src_key}), (b {key: row.dst_key})
            MERGE (a)-[l:LINK {case_id: $cid, rel_type: 'associated_with', pair: row.pair}]->(b)
              ON CREATE SET l.id = row.id,
                            l.verified = true,
                            l.origin = 'prediction_accepted',
                            l.created_at = datetime()
            SET l.directed = false, l.weight = 1, l.confidence = row.score
            """,
            rows=accepted_preds,
            cid=case_id,
        )


def run_analyse_case(
    db: Session,
    case_id: str,
    *,
    mode: str = "full",
    trigger: str = "evidence",
) -> dict[str, Any]:
    """Execute §10.9 & §11.1–11.6 case analysis, persisting Neo4j scores and Postgres runs/flags/predictions."""
    from app.neo.client import get_neo4j_driver
    from app.pipeline.analytics.centrality import compute_centralities
    from app.pipeline.analytics.communities import detect_communities
    from app.pipeline.analytics.link_prediction import predict_links
    from app.pipeline.analytics.ranking import compute_attention_ranking
    from app.pipeline.analytics.subgraph import load_analysis_subgraph

    cid = uuid.UUID(case_id)
    case = db.get(Case, cid)
    if case is None or case.is_deleted:
        return {"status": "missing"}

    has_prev_run = (
        db.query(AnalysisRun)
        .filter(AnalysisRun.case_id == cid, AnalysisRun.state == "done")
        .first()
        is not None
    )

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
        from app.pipeline.analytics.cross_case import detect_cross_case_matches
        from app.pipeline.analytics.finance import detect_finance_patterns

        fin_stats = detect_finance_patterns(db, cid, run_id=run.id)
        cross_stats = detect_cross_case_matches(db, cid)

        sub = load_analysis_subgraph(db, case_id)
        G = sub["G"]
        node_meta = sub["node_meta"]
        prev_communities = sub["prev_communities"]

        # Restore accepted predictions before enough_data early return so small cases keep them
        _restore_accepted_predictions(db, cid, case_id)

        if not sub["enough_data"]:
            case.graph_version = int(case.graph_version or 0) + 1
            case.analysis_state = "idle"
            case.analysis_updated_at = _utc_now()
            run.state = "done"
            run.finished_at = _utc_now()
            run.stats = {
                "nodes": G.number_of_nodes(),
                "edges": G.number_of_edges(),
                "flags_added": fin_stats["flags_added"],
                "alerts_created": cross_stats["alerts_created"],
                "mode": mode,
                "message": sub["message"],
            }
            run.diff = {
                "new_nodes": G.number_of_nodes(),
                "new_links": G.number_of_edges(),
                "flags_added": fin_stats["flags_added"],
            }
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

        centralities = compute_centralities(G)
        bt_n_map = {k: v["bt_n"] for k, v in centralities.items()}

        comm_res = float(get_setting("graph.community_resolution", default=1.0, db=db) or 1.0)
        comm_out = detect_communities(
            G,
            resolution=comm_res,
            prev_communities=prev_communities,
            bt_n=bt_n_map,
            has_prev_run=has_prev_run,
        )
        communities = comm_out["communities"]
        comm_flags = comm_out["flags"]

        # Upsert community & bridge flags
        flags_added = 0
        for fl in comm_flags:
            existing_fl = (
                db.query(AnalysisFlag)
                .filter(
                    AnalysisFlag.case_id == cid,
                    AnalysisFlag.kind == fl["kind"],
                    AnalysisFlag.fingerprint == fl["fingerprint"],
                )
                .first()
            )
            if existing_fl is None:
                db.add(
                    AnalysisFlag(
                        case_id=cid,
                        run_id=run.id,
                        kind=fl["kind"],
                        subject_key=fl["subject_key"],
                        subject_label=fl["subject_label"],
                        fingerprint=fl["fingerprint"],
                        score=fl["score"],
                        reasons=fl["reasons"],
                        data=fl["data"],
                    )
                )
                flags_added += 1
            elif existing_fl.state == "open":
                existing_fl.run_id = run.id
                existing_fl.score = fl["score"]
                existing_fl.reasons = fl["reasons"]
                existing_fl.data = fl["data"]
        db.flush()

        # Other case counts from Neo4j & open flag counts from Postgres
        driver = get_neo4j_driver()
        other_case_counts: dict[str, int] = {}
        node_keys = list(node_meta.keys())
        with driver.session() as session:
            oc_res = session.run(
                """
                MATCH (c:Case)-[:INCLUDES]->(e)
                WHERE e.key IN $keys AND c.case_id <> $cid
                RETURN e.key AS key, count(DISTINCT c) AS cnt
                """,
                keys=node_keys,
                cid=case_id,
            )
            for rec in oc_res:
                other_case_counts[rec["key"]] = int(rec["cnt"])

        open_flag_counts: dict[str, int] = {}
        for fl_row in (
            db.query(AnalysisFlag)
            .filter(AnalysisFlag.case_id == cid, AnalysisFlag.state == "open")
            .all()
        ):
            open_flag_counts[fl_row.subject_key] = open_flag_counts.get(fl_row.subject_key, 0) + 1

        w_pr = float(get_setting("ranking.weight_pagerank", default=0.35, db=db) or 0.35)
        w_bt = float(get_setting("ranking.weight_betweenness", default=0.30, db=db) or 0.30)
        w_sh = float(get_setting("ranking.weight_shared_cases", default=0.20, db=db) or 0.20)
        w_fl = float(get_setting("ranking.weight_flags", default=0.15, db=db) or 0.15)

        ranked = compute_attention_ranking(
            G,
            node_meta=node_meta,
            centralities=centralities,
            communities=communities,
            other_case_counts=other_case_counts,
            open_flag_counts=open_flag_counts,
            weights=(w_pr, w_bt, w_sh, w_fl),
        )
        attention_map = {r["key"]: r for r in ranked}

        # Link prediction (full mode only)
        pending_preds: list[dict[str, Any]] = []
        if mode != "light":
            rejected_rows = (
                db.query(LinkPrediction)
                .filter(
                    LinkPrediction.case_id == cid,
                    LinkPrediction.state.in_(("rejected", "accepted")),
                )
                .all()
            )
            rejected_pairs = {(r.src_key, r.dst_key) for r in rejected_rows}
            pred_min = float(get_setting("graph.prediction_min_score", default=0.45, db=db) or 0.45)
            pred_top = int(get_setting("graph.prediction_top_n", default=25, db=db) or 25)

            preds = predict_links(
                G,
                node_meta=node_meta,
                rejected_pairs=rejected_pairs,
                min_score=pred_min,
                top_n=pred_top,
            )
            # Replace pending rows, keep reviewed rows
            db.query(LinkPrediction).filter(
                LinkPrediction.case_id == cid, LinkPrediction.state == "pending"
            ).delete()
            db.flush()
            for pr in preds:
                lp = LinkPrediction(
                    case_id=cid,
                    src_key=pr["src_key"],
                    dst_key=pr["dst_key"],
                    method=pr["method"],
                    score=pr["score"],
                    explanation=pr["explanation"],
                    state="pending",
                )
                db.add(lp)
                db.flush()
                pending_preds.append(
                    {
                        "id": str(lp.id),
                        "src_key": lp.src_key,
                        "dst_key": lp.dst_key,
                        "score": float(lp.score),
                        "method": lp.method,
                    }
                )
        else:
            for lp in (
                db.query(LinkPrediction)
                .filter(LinkPrediction.case_id == cid, LinkPrediction.state == "pending")
                .all()
            ):
                pending_preds.append(
                    {
                        "id": str(lp.id),
                        "src_key": lp.src_key,
                        "dst_key": lp.dst_key,
                        "score": float(lp.score),
                        "method": lp.method,
                    }
                )

        # Write INCLUDES properties & PREDICTED edges in one Neo4j transaction
        inc_rows = []
        for k in node_keys:
            c_info = centralities.get(k, {})
            att_info = attention_map.get(k, {})
            inc_rows.append(
                {
                    "key": k,
                    "pagerank": float(c_info.get("pr_n", 0.0)),
                    "betweenness": float(c_info.get("bt_n", 0.0)),
                    "degree": int(c_info.get("degree", 0)),
                    "community": int(communities.get(k, -1)),
                    "attention": float(att_info.get("attention", 0.0)),
                    "attention_reasons": list(att_info.get("reasons", [])),
                }
            )

        def _write_neo(tx: Any) -> None:
            tx.run(
                """
                UNWIND $rows AS row
                MATCH (c:Case {case_id: $cid})-[i:INCLUDES]->(e {key: row.key})
                SET i.pagerank = row.pagerank,
                    i.betweenness = row.betweenness,
                    i.degree = row.degree,
                    i.community = row.community,
                    i.attention = row.attention,
                    i.attention_reasons = row.attention_reasons
                """,
                rows=inc_rows,
                cid=case_id,
            )
            tx.run("MATCH ()-[p:PREDICTED {case_id: $cid}]->() DELETE p", cid=case_id)
            if pending_preds:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MATCH (a {key: row.src_key}), (b {key: row.dst_key})
                    MERGE (a)-[p:PREDICTED {case_id: $cid, prediction_id: row.id}]->(b)
                    SET p.score = row.score, p.method = row.method
                    """,
                    rows=pending_preds,
                    cid=case_id,
                )

        with driver.session() as session:
            session.execute_write(_write_neo)

        case.graph_version = int(case.graph_version or 0) + 1
        case.analysis_state = "idle"
        case.analysis_updated_at = _utc_now()
        run.state = "done"
        run.finished_at = _utc_now()
        run.stats = {
            "nodes": G.number_of_nodes(),
            "edges": G.number_of_edges(),
            "communities": len(comm_out["groups"]),
            "predictions": len(pending_preds),
            "flags_added": flags_added + fin_stats["flags_added"],
            "alerts_created": cross_stats["alerts_created"],
            "mode": mode,
        }
        run.diff = {
            "new_nodes": G.number_of_nodes(),
            "new_links": G.number_of_edges(),
            "communities": len(comm_out["groups"]),
            "flags_added": flags_added + fin_stats["flags_added"],
        }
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


def run_expire_access_requests(db: Session) -> int:
    """Expire approved access_requests past expires_at and write audit entries (§8.5)."""
    from app.core.audit import write_audit
    from app.db.models.alerts import AccessRequest

    now = _utc_now()
    rows = (
        db.query(AccessRequest)
        .filter(
            AccessRequest.state == "approved",
            AccessRequest.expires_at.isnot(None),
            AccessRequest.expires_at <= now,
        )
        .all()
    )
    count = 0
    for req in rows:
        req.state = "expired"
        write_audit(
            db,
            action="access.expire",
            object_type="access_request",
            object_id=str(req.id),
            details={"case_id": str(req.case_id), "requester_id": str(req.requester_id)},
        )
        write_change_event(
            db,
            kind="access.changed",
            case_id=req.case_id,
            entity_ref=str(req.id),
            payload={"request_id": str(req.id), "state": "expired"},
        )
        count += 1
    if count:
        db.commit()
    return count


@celery_app.task(name="app.pipeline.tasks.expire_access_requests", queue="default")
def expire_access_requests() -> dict[str, int]:
    """Scheduled task to expire time-limited access grants (§8.5)."""
    db = SessionLocal()
    try:
        return {"expired": run_expire_access_requests(db)}
    finally:
        db.close()
