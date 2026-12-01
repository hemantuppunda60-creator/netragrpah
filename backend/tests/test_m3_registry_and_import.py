"""M-3 tests: duplicate scoring, masking, status guard, merge, and 10k CSV import idempotency."""

from __future__ import annotations

import io
import uuid
from datetime import date
from typing import Any

import pytest
from sqlalchemy import text

from app.core.normalise import normalise_identifier
from app.core.security import hash_password
from app.core.seed import seed_reference_config
from app.core.setup_state import get_setup_token, is_setup_done
from app.db.models.org import OrgUnit
from app.db.models.user import User
from app.services.dedupe_service import dob_score, name_score, score_person_pair


def _login(client, officer_id: str, password: str) -> str:
    r = client.post("/api/auth/login", json={"officer_id": officer_id, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture()
def m3_actors(client, db_session) -> dict[str, Any]:
    seed_reference_config(db_session)
    if not is_setup_done(db_session):
        token = get_setup_token()
        client.post(
            "/api/setup/complete",
            json={
                "setup_token": token,
                "org_name": "M3 PD",
                "full_name": "M3 Admin",
                "officer_id": "m3admin",
                "email": "m3admin@test.com",
                "password": "AdminPass@2026!",
                "timezone": "Asia/Kolkata",
            },
        )

    # Create State -> Branch A & Branch B
    state = db_session.execute(text("SELECT id FROM org_units WHERE code = 'M3ST'")).fetchone()
    if state is None:
        st = OrgUnit(level="state", name="M3 State", code="M3ST")
        db_session.add(st)
        db_session.flush()
        ba = OrgUnit(level="branch", parent_id=st.id, state_id=st.id, name="Branch A", code="BRCHA")
        bb = OrgUnit(level="branch", parent_id=st.id, state_id=st.id, name="Branch B", code="BRCHB")
        db_session.add_all([ba, bb])
        db_session.flush()
        ba_id, bb_id = ba.id, bb.id
    else:
        ba_id = db_session.execute(
            text("SELECT id FROM org_units WHERE code = 'BRCHA'")
        ).scalar_one()
        bb_id = db_session.execute(
            text("SELECT id FROM org_units WHERE code = 'BRCHB'")
        ).scalar_one()

    def _ensure_user(oid: str, role: str, bid: uuid.UUID | None) -> dict[str, str]:
        row = db_session.execute(
            text("SELECT id FROM users WHERE officer_id = :oid"), {"oid": oid}
        ).fetchone()
        if row is None:
            u = User(
                officer_id=oid,
                full_name=oid,
                password_hash=hash_password("UserPass@2026!"),
                role=role,
                branch_id=bid,
                must_change_password=False,
            )
            db_session.add(u)
            db_session.commit()
        tok = _login(client, oid, "UserPass@2026!")
        return {"Authorization": f"Bearer {tok}"}

    return {
        "branch_a": ba_id,
        "branch_b": bb_id,
        "op_a": _ensure_user("m3op_a", "station_operator", ba_id),
        "io_a": _ensure_user("m3io_a", "investigating_officer", ba_id),
        "analyst": _ensure_user("m3analyst", "crime_analyst", None),
        "admin": _ensure_user("m3admin_u", "administrator", None),
    }


class TestDuplicateScoringUnit:
    def test_initials_and_shared_phone_score_high(self):
        assert name_score("Ramesh Kumar", "R Kumar") >= 0.80
        p1 = {
            "full_name": "Ramesh Kumar",
            "date_of_birth": date(1990, 5, 12),
            "norm_identifiers": [("phone", "+919876543210")],
        }
        p2 = {
            "full_name": "R Kumar",
            "date_of_birth": date(1990, 5, 12),
            "norm_identifiers": [("phone", "+919876543210")],
        }
        score, reasons = score_person_pair(p1, p2)
        assert score >= 0.75
        assert any(r["kind"] == "shared_phone" for r in reasons)

    def test_different_dob_penalises_score(self):
        assert dob_score(date(1980, 1, 1), date(1995, 6, 15)) == 0.0
        p1 = {
            "full_name": "Test Person 001",
            "date_of_birth": date(1980, 1, 1),
            "norm_identifiers": [("phone", "+919000000001")],
        }
        p2 = {
            "full_name": "Test Person 001",
            "date_of_birth": date(1995, 6, 15),
            "norm_identifiers": [("phone", "+919000000001")],
        }
        score, _ = score_person_pair(p1, p2)
        assert score < 0.75

    def test_single_component_returns_zero(self):
        p1 = {"full_name": "Test Person 002"}
        p2 = {"full_name": "Test Person 002"}
        score, reasons = score_person_pair(p1, p2)
        assert score == 0.0
        assert reasons == []


class TestRegistryMaskingStatusMerge:
    def test_create_search_by_phone_status_guard_and_masking(self, client, m3_actors):
        # Operator in Branch A creates person in Branch A
        res = client.post(
            "/api/persons",
            headers=m3_actors["op_a"],
            json={
                "full_name": "Test Person 100",
                "date_of_birth": "1988-03-15",
                "address_text": "12 MG Road",
                "identifiers": [{"kind": "phone", "value": "9000012345"}],
            },
        )
        assert res.status_code == 201, res.text
        p_code = res.json()["person_code"]

        # Search by phone finds owner
        sr = client.get("/api/persons?q=9000012345", headers=m3_actors["op_a"])
        assert sr.status_code == 200
        assert any(item["person_code"] == p_code for item in sr.json()["items"])

        # Status guard: station_operator gets 403; investigating_officer succeeds
        st_deny = client.post(
            f"/api/persons/{p_code}/status",
            headers=m3_actors["op_a"],
            json={"status": "suspect", "reason": "Named in complaint"},
        )
        assert st_deny.status_code == 403

        st_ok = client.post(
            f"/api/persons/{p_code}/status",
            headers=m3_actors["io_a"],
            json={"status": "suspect", "reason": "Named in FIR 2026/01"},
        )
        assert st_ok.status_code == 200
        assert st_ok.json()["status"] == "suspect"

        # Masking: create person in Branch B (using HQ analyst or IO with explicit branch_id)
        pb = client.post(
            "/api/persons",
            headers=m3_actors["io_a"],
            json={
                "full_name": "Test Person Branch B",
                "date_of_birth": "1992-07-20",
                "address_text": "Secret Address",
                "source_branch_id": str(m3_actors["branch_b"]),
                "identifiers": [{"kind": "phone", "value": "9000099999"}],
            },
        )
        assert pb.status_code == 201
        pb_code = pb.json()["person_code"]

        # Operator in Branch A views Branch B person -> masked!
        viewed = client.get(f"/api/persons/{pb_code}", headers=m3_actors["op_a"])
        assert viewed.status_code == 200
        vdata = viewed.json()
        assert vdata["masked"] is True
        assert vdata["date_of_birth"] == "1992"
        assert vdata["address_text"] is None
        assert vdata["identifiers"][0]["raw_value"].endswith("9999")
        assert vdata["identifiers"][0]["raw_value"].startswith("*")

    def test_duplicate_queue_and_merge_is_audited(self, client, db_session, m3_actors):
        # Create two near-duplicate people sharing a phone
        p1 = client.post(
            "/api/persons",
            headers=m3_actors["op_a"],
            json={
                "full_name": "Test Merge Alpha",
                "date_of_birth": "1985-01-10",
                "identifiers": [{"kind": "phone", "value": "9000077777"}],
            },
        )
        assert p1.status_code == 201

        # Second creation without confirm_not_duplicate returns 409 CONFLICT with matches
        p2_conflict = client.post(
            "/api/persons",
            headers=m3_actors["op_a"],
            json={
                "full_name": "Test Merge Alpha",
                "date_of_birth": "1985-01-10",
                "identifiers": [{"kind": "phone", "value": "9000077777"}],
            },
        )
        assert p2_conflict.status_code == 409
        assert len(p2_conflict.json()["error"]["details"]["matches"]) >= 1

        # Force create with confirm_not_duplicate=True -> queued in duplicate_candidates
        p2 = client.post(
            "/api/persons",
            headers=m3_actors["op_a"],
            json={
                "full_name": "Test Merge Alpha",
                "date_of_birth": "1985-01-10",
                "identifiers": [{"kind": "phone", "value": "9000077777"}],
                "confirm_not_duplicate": True,
            },
        )
        assert p2.status_code == 201

        dups = client.get("/api/duplicates?state=pending", headers=m3_actors["analyst"])
        assert dups.status_code == 200
        assert dups.json()["total"] >= 1
        dup_id = dups.json()["items"][0]["id"]
        keep_id = dups.json()["items"][0]["person_a"]["id"]

        merged = client.post(
            f"/api/duplicates/{dup_id}/merge",
            headers=m3_actors["analyst"],
            json={"keep_person_id": keep_id},
        )
        assert merged.status_code == 200

        # Audit row written
        audit_cnt = db_session.execute(
            text("SELECT COUNT(*) FROM audit_log WHERE action = 'person.merge'")
        ).scalar()
        assert audit_cnt >= 1


class TestImportIdempotency:
    def test_10k_csv_import_and_reupload_idempotent(self, client, db_session, m3_actors):
        # Generate 10,000-row CSV in memory
        buf = io.StringIO()
        buf.write("full_name,mobile,external_ref\n")
        for i in range(10_000):
            buf.write(f"Test Person {i:05d},+9190001{i:05d},EXT-{i:05d}\n")
        csv_bytes = buf.getvalue().encode("utf-8")

        up1 = client.post(
            "/api/imports",
            headers=m3_actors["op_a"],
            data={"record_type": "persons"},
            files={"file": ("test_10k.csv", csv_bytes, "text/csv")},
        )
        assert up1.status_code == 201, up1.text
        job1_id = up1.json()["id"]
        assert up1.json()["total_rows"] == 10_000
        # Synonym 'mobile' auto-mapped to 'phone'
        assert up1.json()["suggested_mapping"]["mobile"] == "phone"

        run1 = client.post(
            f"/api/imports/{job1_id}/run",
            headers=m3_actors["op_a"],
            json={"confirm": True},
        )
        assert run1.status_code == 202
        assert run1.json()["ok_rows"] == 10_000
        assert run1.json()["error_rows"] == 0

        # Re-upload the same CSV -> no duplicates created
        up2 = client.post(
            "/api/imports",
            headers=m3_actors["op_a"],
            data={"record_type": "persons"},
            files={"file": ("test_10k.csv", csv_bytes, "text/csv")},
        )
        assert up2.status_code == 201
        job2_id = up2.json()["id"]
        run2 = client.post(
            f"/api/imports/{job2_id}/run",
            headers=m3_actors["op_a"],
            json={"confirm": True},
        )
        assert run2.status_code == 202
        assert run2.json()["ok_rows"] == 10_000

        count_ext = db_session.execute(
            text("SELECT COUNT(*) FROM persons WHERE external_ref LIKE 'EXT-%' AND NOT is_deleted")
        ).scalar()
        assert count_ext == 10_000

        # Dashboard kpi_registry fills live
        kpi = client.get("/api/dashboard/widgets/kpi_registry", headers=m3_actors["op_a"])
        assert kpi.status_code == 200
        assert kpi.json()["state"] == "ok"
        assert kpi.json()["data"]["total"] >= 10_000

        # Normalise sanity check
        assert normalise_identifier("id_document", "AB123456") != "AB123456"
