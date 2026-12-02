"""Prediction review and flag resolution endpoints (spec §9.8)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.audit import write_audit
from app.core.errors import AppError
from app.core.events import write_change_event
from app.core.permissions import FLAGS_REVIEW, PREDICTION_REVIEW
from app.core.scoping import can_view_case
from app.db.models.analysis import AnalysisFlag, LinkPrediction
from app.db.models.cases import Case
from app.deps import CurrentUser, DbDep, require_permission
from app.neo.client import get_neo4j_driver

router = APIRouter(tags=["analytics"])


class ReviewNoteIn(BaseModel):
    note: str | None = None


def _get_prediction_or_404(db: DbDep, pred_id: str, user: Any) -> tuple[LinkPrediction, Case]:
    pred = db.get(LinkPrediction, uuid.UUID(pred_id))
    if pred is None:
        raise AppError(404, "NOT_FOUND", "Prediction not found.")
    case = db.get(Case, pred.case_id)
    if case is None or case.is_deleted or not can_view_case(db, user, case):
        raise AppError(404, "NOT_FOUND", "Prediction not found.")
    return pred, case


def _get_flag_or_404(db: DbDep, flag_id: str, user: Any) -> tuple[AnalysisFlag, Case]:
    fl = db.get(AnalysisFlag, uuid.UUID(flag_id))
    if fl is None:
        raise AppError(404, "NOT_FOUND", "Flag not found.")
    case = db.get(Case, fl.case_id)
    if case is None or case.is_deleted or not can_view_case(db, user, case):
        raise AppError(404, "NOT_FOUND", "Flag not found.")
    return fl, case


@router.post(
    "/predictions/{prediction_id}/accept", dependencies=[require_permission(PREDICTION_REVIEW)]
)
def accept_prediction(
    prediction_id: str,
    body: ReviewNoteIn,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    pred, case = _get_prediction_or_404(db, prediction_id, current_user)
    pred.state = "accepted"
    pred.reviewed_by = current_user.id
    pred.reviewed_at = datetime.now(UTC)
    pred.review_note = body.note

    driver = get_neo4j_driver()
    with driver.session() as session:
        session.run(
            """
            MATCH (a {key: $src})-[p:PREDICTED {case_id: $cid}]->(b {key: $dst})
            DELETE p
            """,
            src=pred.src_key,
            dst=pred.dst_key,
            cid=str(case.id),
        )
        session.run(
            """
            MATCH (a {key: $src}), (b {key: $dst})
            MERGE (a)-[l:LINK {case_id: $cid, rel_type: 'associated_with', pair: $pair}]->(b)
              ON CREATE SET l.id = $lid, l.verified = true, l.origin = 'prediction_accepted', l.created_at = datetime()
            SET l.directed = false, l.weight = 1, l.confidence = $score
            """,
            src=pred.src_key,
            dst=pred.dst_key,
            cid=str(case.id),
            pair=f"{pred.src_key}->{pred.dst_key}",
            lid=str(uuid.uuid4()),
            score=float(pred.score),
        )

    write_audit(
        db,
        action="prediction.accept",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="link_prediction",
        object_id=str(pred.id),
        details={"case_id": str(case.id), "src": pred.src_key, "dst": pred.dst_key},
    )
    write_change_event(
        db,
        kind="prediction.reviewed",
        case_id=case.id,
        entity_ref=str(pred.id),
        payload={"case_id": str(case.id), "action": "accepted"},
    )
    db.commit()
    return {"id": str(pred.id), "state": "accepted"}


@router.post(
    "/predictions/{prediction_id}/reject", dependencies=[require_permission(PREDICTION_REVIEW)]
)
def reject_prediction(
    prediction_id: str,
    body: ReviewNoteIn,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    pred, case = _get_prediction_or_404(db, prediction_id, current_user)
    pred.state = "rejected"
    pred.reviewed_by = current_user.id
    pred.reviewed_at = datetime.now(UTC)
    pred.review_note = body.note

    with get_neo4j_driver().session() as session:
        session.run(
            """
            MATCH (a {key: $src})-[p:PREDICTED {case_id: $cid}]-(b {key: $dst})
            DELETE p
            """,
            src=pred.src_key,
            dst=pred.dst_key,
            cid=str(case.id),
        )

    write_audit(
        db,
        action="prediction.reject",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="link_prediction",
        object_id=str(pred.id),
        details={"case_id": str(case.id), "src": pred.src_key, "dst": pred.dst_key},
    )
    write_change_event(
        db,
        kind="prediction.reviewed",
        case_id=case.id,
        entity_ref=str(pred.id),
        payload={"case_id": str(case.id), "action": "rejected"},
    )
    db.commit()
    return {"id": str(pred.id), "state": "rejected"}


@router.post("/flags/{flag_id}/acknowledge", dependencies=[require_permission(FLAGS_REVIEW)])
def acknowledge_flag(
    flag_id: str,
    body: ReviewNoteIn,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    fl, case = _get_flag_or_404(db, flag_id, current_user)
    fl.state = "acknowledged"
    fl.resolved_by = current_user.id
    fl.resolved_at = datetime.now(UTC)
    fl.note = body.note
    write_audit(
        db,
        action="flag.acknowledge",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="analysis_flag",
        object_id=str(fl.id),
        details={"case_id": str(case.id)},
    )
    db.commit()
    return {"id": str(fl.id), "state": "acknowledged"}


@router.post("/flags/{flag_id}/dismiss", dependencies=[require_permission(FLAGS_REVIEW)])
def dismiss_flag(
    flag_id: str,
    body: ReviewNoteIn,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    fl, case = _get_flag_or_404(db, flag_id, current_user)
    fl.state = "dismissed"
    fl.resolved_by = current_user.id
    fl.resolved_at = datetime.now(UTC)
    fl.note = body.note
    write_audit(
        db,
        action="flag.dismiss",
        user_id=current_user.id,
        officer_id=current_user.officer_id,
        object_type="analysis_flag",
        object_id=str(fl.id),
        details={"case_id": str(case.id)},
    )
    db.commit()
    return {"id": str(fl.id), "state": "dismissed"}
