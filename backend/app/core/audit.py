"""Audit writer with tamper-evident SHA-256 hash chain.

Every call to write_audit() must run inside an open DB transaction.
It acquires advisory lock 7001, reads the last row's hash, computes a
new hash, and inserts the row — all in a single atomic step.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session


def _canonical_json(data: dict[str, Any]) -> str:
    """Produce a stable JSON string (sorted keys, no whitespace)."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)


def write_audit(
    db: Session,
    *,
    action: str,
    outcome: str = "allowed",
    user_id: uuid.UUID | None = None,
    officer_id: str | None = None,
    role: str | None = None,
    branch_id: uuid.UUID | None = None,
    object_type: str | None = None,
    object_id: str | None = None,
    case_id: uuid.UUID | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> int:
    """Insert a tamper-evident audit log row.

    Returns the new row's id.
    Must be called inside an active transaction.
    """
    if details is None:
        details = {}

    # Advisory lock ensures serial hash-chain appends
    db.execute(text("SELECT pg_advisory_xact_lock(7001)"))

    # Read the previous row's hash
    prev_row = db.execute(
        text("SELECT row_hash FROM audit_log ORDER BY id DESC LIMIT 1")
    ).fetchone()
    prev_hash = prev_row[0] if prev_row else None

    # Build the row dict (without row_hash) for hashing
    row_data: dict[str, Any] = {
        "action": action,
        "outcome": outcome,
        "user_id": str(user_id) if user_id else None,
        "officer_id": officer_id,
        "role": role,
        "branch_id": str(branch_id) if branch_id else None,
        "object_type": object_type,
        "object_id": object_id,
        "case_id": str(case_id) if case_id else None,
        "ip": ip,
        "user_agent": user_agent,
        "request_id": request_id,
        "details": details,
        "prev_hash": prev_hash,
    }
    chain_input = (prev_hash or "") + _canonical_json(row_data)
    row_hash = hashlib.sha256(chain_input.encode()).hexdigest()

    result = db.execute(
        text("""
            INSERT INTO audit_log (
                action, outcome, user_id, officer_id, role, branch_id,
                object_type, object_id, case_id, ip, user_agent,
                request_id, details, prev_hash, row_hash
            ) VALUES (
                :action, :outcome, :user_id, :officer_id, :role, :branch_id,
                :object_type, :object_id, :case_id, :ip, :user_agent,
                :request_id, :details, :prev_hash, :row_hash
            ) RETURNING id
            """),
        {
            "action": action,
            "outcome": outcome,
            "user_id": str(user_id) if user_id else None,
            "officer_id": officer_id,
            "role": role,
            "branch_id": str(branch_id) if branch_id else None,
            "object_type": object_type,
            "object_id": str(object_id) if object_id else None,
            "case_id": str(case_id) if case_id else None,
            "ip": ip,
            "user_agent": user_agent,
            "request_id": request_id,
            "details": json.dumps(details, default=str),
            "prev_hash": prev_hash,
            "row_hash": row_hash,
        },
    )
    row_id: int = result.fetchone()[0]  # type: ignore[index]
    return row_id
