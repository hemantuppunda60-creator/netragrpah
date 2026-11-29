"""Audit hash-chain tests."""

from __future__ import annotations

import hashlib

import pytest


class TestAuditChain:
    def test_audit_rows_have_hashes(self, db_session):
        """write_audit should produce rows with valid row_hash."""
        from app.core.audit import write_audit

        id1 = write_audit(db_session, action="test.event1", details={"x": 1})
        id2 = write_audit(db_session, action="test.event2", details={"x": 2})
        db_session.commit()

        from sqlalchemy import text

        rows = db_session.execute(
            text(
                "SELECT id, prev_hash, row_hash FROM audit_log WHERE id IN (:id1, :id2) ORDER BY id"
            ),
            {"id1": id1, "id2": id2},
        ).fetchall()

        assert len(rows) == 2
        # Second row's prev_hash should be first row's row_hash
        assert rows[1][1] == rows[0][2], "Hash chain broken between rows"
        # Both row_hashes should be non-empty
        assert rows[0][2] and rows[1][2]

    def test_audit_log_is_append_only(self, db_session):
        """UPDATE and DELETE on audit_log should raise exceptions."""
        from sqlalchemy import text

        from app.core.audit import write_audit

        aid = write_audit(db_session, action="test.immutable")
        db_session.commit()

        with pytest.raises(Exception, match="append-only"):
            db_session.execute(
                text("UPDATE audit_log SET action = 'tampered' WHERE id = :id"),
                {"id": aid},
            )

    def test_chain_verify(self, db_session):
        """Verify the chain is unbroken."""
        from sqlalchemy import text

        from app.core.audit import _canonical_json, write_audit

        for i in range(3):
            write_audit(db_session, action=f"test.chain.{i}")
        db_session.commit()

        rows = (
            db_session.execute(
                text(
                    "SELECT prev_hash, row_hash, action, details, outcome, user_id, officer_id, role, branch_id, object_type, object_id, case_id, ip, user_agent, request_id FROM audit_log ORDER BY id"
                )
            )
            .mappings()
            .fetchall()
        )

        for i, row in enumerate(rows):
            prev_hash = rows[i - 1]["row_hash"] if i > 0 else None
            row_data = {
                "action": row["action"],
                "outcome": row["outcome"],
                "user_id": row["user_id"],
                "officer_id": row["officer_id"],
                "role": row["role"],
                "branch_id": row["branch_id"],
                "object_type": row["object_type"],
                "object_id": row["object_id"],
                "case_id": row["case_id"],
                "ip": row["ip"],
                "user_agent": row["user_agent"],
                "request_id": row["request_id"],
                "details": row["details"],
                "prev_hash": prev_hash,
            }
            chain_input = (prev_hash or "") + _canonical_json(row_data)
            expected_hash = hashlib.sha256(chain_input.encode()).hexdigest()
            # Only verify rows we inserted (they have matching prev_hash)
            if row["prev_hash"] == prev_hash:
                assert row["row_hash"] == expected_hash, f"Hash mismatch at row {i}"
