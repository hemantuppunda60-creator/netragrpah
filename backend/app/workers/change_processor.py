"""Change processor – polls change_events outbox and dispatches live updates / tasks."""

from __future__ import annotations

import signal
import time
from typing import Any

import structlog
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.events import publish_live
from app.core.logging import configure_logging
from app.core.option_store import evict_options_cache
from app.core.settings_store import evict_settings_cache
from app.db.session import SessionLocal

logger = structlog.get_logger(__name__)

_CONFIG_SCOPE_MAP: dict[str, str] = {
    "setting.changed": "settings",
    "option.changed": "options",
    "field.changed": "fields",
    "rule.changed": "rules",
    "permissions.changed": "permissions",
    "layout.changed": "layouts",
}


_STALE_PREFIXES = ("graph.", "ranking.", "finance.")


def mark_cases_stale_for_settings(db: Session, keys: list[str], *, queue_runs: bool = True) -> int:
    """Mark open cases stale when analysis settings change (§10.1)."""
    if not any(k.startswith(_STALE_PREFIXES) for k in keys):
        return 0
    rows = db.execute(
        text(
            "UPDATE cases SET analysis_state = 'stale' "
            "WHERE NOT is_deleted AND closed_at IS NULL "
            "RETURNING id"
        )
    ).fetchall()
    db.commit()
    if queue_runs and rows:
        from app.pipeline.tasks import analyse_case

        for r in rows:
            analyse_case.delay(str(r[0]), "full", "setting")
    return len(rows)


def dispatch_event(kind: str, case_id: str | None, payload: dict[str, Any]) -> None:
    """Handle one change_events row (idempotent)."""
    if kind in _CONFIG_SCOPE_MAP:
        scope = _CONFIG_SCOPE_MAP[kind]
        if kind == "setting.changed":
            evict_settings_cache()
            keys = payload.get("keys") or []
            if any(str(k).startswith(_STALE_PREFIXES) for k in keys):
                with SessionLocal() as sdb:
                    mark_cases_stale_for_settings(sdb, [str(k) for k in keys], queue_runs=True)
        elif kind == "option.changed":
            evict_options_cache(payload.get("list_key"))
        publish_live("config.changed", {"scope": scope})
        return

    if kind == "audit.created":
        publish_live("audit.created", payload, target_role="administrator")
        return

    if kind in ("person.created", "person.updated", "person.status_changed", "person.merged"):
        publish_live("registry.changed", payload)
        return

    if kind == "import.finished":
        publish_live("registry.changed", payload)
        publish_live("import.done", payload)
        if payload.get("case_ids"):
            for cid in payload["case_ids"]:
                publish_live("case.changed", {"case_id": cid}, case_id=str(cid))
        return

    if kind in ("evidence.uploaded", "evidence.reprocess"):
        ev_id = payload.get("evidence_id")
        if ev_id:
            from app.pipeline.tasks import ingest_evidence

            ingest_evidence.delay(str(ev_id))
        if case_id:
            publish_live("evidence.changed", {"case_id": case_id, **payload}, case_id=case_id)
        return

    if kind == "evidence.deleted":
        ev_id = payload.get("evidence_id")
        if ev_id:
            from app.pipeline.graph_load import remove_evidence_links

            remove_evidence_links(str(ev_id))
        if case_id:
            from app.pipeline.tasks import analyse_case

            analyse_case.delay(case_id, "full", "evidence")
            publish_live("evidence.changed", {"case_id": case_id, **payload}, case_id=case_id)
            publish_live("case.changed", {"case_id": case_id}, case_id=case_id)
        return

    if kind == "graph.loaded":
        if case_id:
            from app.pipeline.tasks import analyse_case

            analyse_case.delay(case_id, "full", "evidence")
        return

    if kind in ("case.updated", "case.people_changed"):
        if case_id:
            if kind == "case.people_changed":
                from app.pipeline.tasks import analyse_case

                analyse_case.delay(case_id, "full", "edit")
            publish_live("case.changed", {"case_id": case_id, **payload}, case_id=case_id)
        return

    logger.debug("change_event_handled", kind=kind, case_id=case_id)


def process_batch(db: Session) -> int:
    """Claim and process up to 50 pending change_events rows."""
    rows = db.execute(text("""
                SELECT id, kind, case_id, entity_ref, payload, attempts
                FROM change_events
                WHERE done_at IS NULL
                  AND (picked_at IS NULL OR picked_at < now() - interval '10 minutes')
                ORDER BY id
                FOR UPDATE SKIP LOCKED
                LIMIT 50
                """)).mappings().fetchall()

    if not rows:
        db.rollback()
        return 0

    ids = [r["id"] for r in rows]
    db.execute(
        text("UPDATE change_events SET picked_at = now() WHERE id = ANY(:ids)"),
        {"ids": ids},
    )
    db.commit()

    processed = 0
    for r in rows:
        ev_id = r["id"]
        kind = r["kind"]
        case_id = str(r["case_id"]) if r["case_id"] else None
        payload = r["payload"] if isinstance(r["payload"], dict) else {}
        try:
            dispatch_event(kind, case_id, payload)
            db.execute(
                text("UPDATE change_events SET done_at = now() WHERE id = :id"),
                {"id": ev_id},
            )
            db.commit()
            processed += 1
        except Exception as exc:  # noqa: BLE001
            attempts = (r["attempts"] or 0) + 1
            logger.error(
                "change_event_failed", id=ev_id, kind=kind, attempts=attempts, error=str(exc)
            )
            if attempts >= 5:
                db.execute(
                    text(
                        "UPDATE change_events SET attempts = :a, last_error = :err, done_at = now() WHERE id = :id"
                    ),
                    {"a": attempts, "err": str(exc)[:500], "id": ev_id},
                )
            else:
                db.execute(
                    text(
                        "UPDATE change_events SET attempts = :a, last_error = :err, picked_at = NULL WHERE id = :id"
                    ),
                    {"a": attempts, "err": str(exc)[:500], "id": ev_id},
                )
            db.commit()

    return processed


def run() -> None:
    """Main loop for the change processor."""
    settings = get_settings()
    configure_logging(settings.APP_ENV)

    logger.info("change_processor starting")
    stop = False

    def _handle_signal(sig: int, frame: object) -> None:
        nonlocal stop
        logger.info("change_processor stopping", signal=sig)
        stop = True

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    while not stop:
        try:
            with SessionLocal() as db:
                count = process_batch(db)
            if count == 0:
                time.sleep(1)
        except Exception as exc:  # noqa: BLE001
            logger.error("change_processor_loop_error", error=str(exc))
            time.sleep(2)

    logger.info("change_processor stopped")


if __name__ == "__main__":
    run()
