"""Cross-case matching and bidirectional limited cross_alerts (spec §11.8 & §8.5)."""

from __future__ import annotations

import hashlib
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.events import write_change_event
from app.core.scoping import can_view_case, mask_value
from app.core.settings_store import get_setting
from app.db.models.alerts import CrossAlert, Notification
from app.db.models.cases import Case, CaseMember
from app.db.models.user import User
from app.neo.client import get_neo4j_driver

_IGNORED_TYPES = {"Location", "Organization"}


def _key_hash(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _display_value(props: dict[str, Any], key: str, should_mask: bool) -> str:
    raw = str(
        props.get("value")
        or props.get("plate")
        or props.get("account_no")
        or props.get("vpa")
        or props.get("name")
        or key.split(":", 1)[-1]
    )
    if should_mask:
        return mask_value(raw)
    return raw


def _notify_case_members(
    db: Session,
    *,
    case: Case,
    other_case: Case,
    alert: CrossAlert,
) -> None:
    """Create cross_alert notifications for case members without leaking restricted details."""
    member_ids = {
        uid for (uid,) in db.query(CaseMember.user_id).filter(CaseMember.case_id == case.id).all()
    }
    if getattr(case, "created_by", None):
        member_ids.add(case.created_by)

    for uid in member_ids:
        viewer = db.get(User, uid)
        if viewer is None or not viewer.is_active:
            continue
        can_open = can_view_case(db, viewer, other_case)
        data: dict[str, Any] = {
            "alert_id": str(alert.id),
            "case_id": str(case.id),
            "case_code": case.case_code,
            "entity_type": alert.entity_type,
            "masked_value": alert.masked_value,
            "matched_branch_id": str(other_case.branch_id),
            "can_open": can_open,
        }
        if can_open:
            data["matched_case_id"] = str(other_case.id)
            data["matched_case_code"] = other_case.case_code

        db.add(
            Notification(
                user_id=uid,
                kind="cross_alert",
                title="notifications.cross_alert.title",
                body="notifications.cross_alert.body",
                link="/alerts",
                data=data,
            )
        )


def detect_cross_case_matches(db: Session, case_id: uuid.UUID) -> dict[str, int]:
    """Find shared entities in Neo4j and upsert cross_alerts in both directions (spec §11.8)."""
    source_case = db.get(Case, case_id)
    if source_case is None or source_case.is_deleted:
        return {"alerts_created": 0, "alerts_removed": 0}

    ignore_raw = get_setting("alerts.ignore_keys", [], db=db) or []
    ignore_keys = {str(k).strip() for k in ignore_raw if str(k).strip()}
    should_mask = bool(get_setting("security.mask_identifiers_in_alerts", True, db=db))

    driver = get_neo4j_driver()
    with driver.session() as session:
        rows = session.run(
            """
            MATCH (c:Case {case_id: $cid})-[:INCLUDES]->(e)<-[:INCLUDES]-(other:Case)
            WHERE other.case_id <> $cid
            RETURN DISTINCT e.key AS key, labels(e) AS labels, properties(e) AS props,
                   other.case_id AS other_case_id
            """,
            cid=str(case_id),
        ).data()

    active_pairs: set[tuple[uuid.UUID, uuid.UUID, str, str]] = set()
    created = 0

    for r in rows:
        key = str(r.get("key") or "")
        labels = list(r.get("labels") or [])
        etype = labels[0] if labels else "Entity"
        if not key or etype in _IGNORED_TYPES or key.startswith("U:") or key in ignore_keys:
            continue

        try:
            other_cid = uuid.UUID(str(r["other_case_id"]))
        except ValueError:
            continue
        other_case = db.get(Case, other_cid)
        if other_case is None or other_case.is_deleted:
            continue

        k_hash = _key_hash(key)
        masked = _display_value(dict(r.get("props") or {}), key, should_mask)

        # Upsert in both directions (spec §11.8)
        for c_a, c_b in [(source_case, other_case), (other_case, source_case)]:
            active_pairs.add((c_a.id, c_b.id, etype, k_hash))
            existing = (
                db.query(CrossAlert)
                .filter(
                    CrossAlert.case_id == c_a.id,
                    CrossAlert.matched_case_id == c_b.id,
                    CrossAlert.entity_type == etype,
                    CrossAlert.entity_key_hash == k_hash,
                )
                .first()
            )
            if existing is None:
                alert = CrossAlert(
                    case_id=c_a.id,
                    matched_case_id=c_b.id,
                    matched_branch_id=c_b.branch_id,
                    entity_type=etype,
                    entity_key_hash=k_hash,
                    masked_value=masked,
                    state="open",
                )
                db.add(alert)
                db.flush()
                created += 1
                _notify_case_members(db, case=c_a, other_case=c_b, alert=alert)
                write_change_event(
                    db,
                    kind="alert.created",
                    case_id=c_a.id,
                    entity_ref=str(alert.id),
                    payload={"alert_id": str(alert.id), "case_id": str(c_a.id)},
                )
            else:
                existing.masked_value = masked

    # Remove rows for source_case whose shared entity no longer exists
    removed = 0
    existing_for_source = db.query(CrossAlert).filter(CrossAlert.case_id == source_case.id).all()
    for row in existing_for_source:
        sig = (row.case_id, row.matched_case_id, row.entity_type, row.entity_key_hash)
        if sig not in active_pairs:
            db.delete(row)
            removed += 1

    db.flush()
    return {"alerts_created": created, "alerts_removed": removed}
