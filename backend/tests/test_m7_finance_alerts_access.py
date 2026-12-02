"""M-7 tests: finance detectors (J5), cross-branch alerts, limited info, access grants, expiry & revoke (J6)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app.core.security import hash_password
from app.core.seed import seed_reference_config
from app.core.setup_state import get_setup_token, is_setup_done
from app.db.models.alerts import AccessRequest
from app.db.models.audit import AuditLog
from app.db.models.cases import Transaction
from app.db.models.org import OrgUnit
from app.db.models.user import User
from app.neo.client import get_neo4j_driver
from app.pipeline.analytics.finance import detect_finance_patterns_from_rows
from app.pipeline.tasks import run_analyse_case, run_expire_access_requests


def _login(client, officer_id: str, password: str) -> str:
    r = client.post("/api/auth/login", json={"officer_id": officer_id, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


class TestFinanceDetectors:
    def test_structuring_pass_through_fan_and_loop(self):
        base = datetime(2026, 11, 1, 10, 0, tzinfo=UTC)
        txns = [
            # Structuring: 4 transfers in [42500, 50000) within 72h
            {
                "id": "t1",
                "from_account": "ACC-S1",
                "to_account": "ACC-S2",
                "amount": 47000,
                "txn_time": base,
            },
            {
                "id": "t2",
                "from_account": "ACC-S1",
                "to_account": "ACC-S3",
                "amount": 48500,
                "txn_time": base + timedelta(hours=5),
            },
            {
                "id": "t3",
                "from_account": "ACC-S1",
                "to_account": "ACC-S4",
                "amount": 49000,
                "txn_time": base + timedelta(hours=12),
            },
            # Pass-through: ACC-PT receives 100,000 and sends 95,000 within 20 min
            {
                "id": "t4",
                "from_account": "ACC-SRC",
                "to_account": "ACC-PT",
                "amount": 100000,
                "txn_time": base + timedelta(days=2),
            },
            {
                "id": "t5",
                "from_account": "ACC-PT",
                "to_account": "ACC-DST",
                "amount": 95000,
                "txn_time": base + timedelta(days=2, minutes=20),
            },
            # Loop: L1 -> L2 -> L3 -> L1 within 2 days
            {
                "id": "l1",
                "from_account": "L1",
                "to_account": "L2",
                "amount": 20000,
                "txn_time": base + timedelta(days=4),
            },
            {
                "id": "l2",
                "from_account": "L2",
                "to_account": "L3",
                "amount": 20000,
                "txn_time": base + timedelta(days=4, hours=6),
            },
            {
                "id": "l3",
                "from_account": "L3",
                "to_account": "L1",
                "amount": 20000,
                "txn_time": base + timedelta(days=5),
            },
        ]
        # Fan-in: ACC-FAN receives from 5 distinct senders
        for i in range(5):
            txns.append(
                {
                    "id": f"fi-{i}",
                    "from_account": f"SENDER-{i}",
                    "to_account": "ACC-FAN",
                    "amount": 12000,
                    "txn_time": base + timedelta(days=6, hours=i),
                }
            )

        flags = detect_finance_patterns_from_rows(txns)
        kinds = {f["kind"] for f in flags}
        assert "structuring" in kinds
        assert "pass_through" in kinds
        assert "fan_in" in kinds
        assert "loop" in kinds
        for f in flags:
            assert f["reason"]
            assert f["data"]["txn_ids"]


@pytest.fixture()
def m7_actors(client, db_session) -> dict[str, Any]:
    seed_reference_config(db_session)
    if not is_setup_done(db_session):
        token = get_setup_token()
        client.post(
            "/api/setup/complete",
            json={
                "setup_token": token,
                "org_name": "M7 PD",
                "full_name": "M7 Admin",
                "officer_id": "m7admin",
                "email": "m7admin@test.com",
                "password": "AdminPass@2026!",
                "timezone": "Asia/Kolkata",
            },
        )
    st = db_session.query(OrgUnit).filter(OrgUnit.code == "M7ST").first()
    if not st:
        st = OrgUnit(level="state", name="M7 State", code="M7ST")
        db_session.add(st)
        db_session.flush()
    dt = db_session.query(OrgUnit).filter(OrgUnit.code == "M7DT").first()
    if not dt:
        dt = OrgUnit(
            level="district", name="M7 District", code="M7DT", parent_id=st.id, state_id=st.id
        )
        db_session.add(dt)
        db_session.flush()
    br1 = db_session.query(OrgUnit).filter(OrgUnit.code == "M7BR1").first()
    if not br1:
        br1 = OrgUnit(
            level="branch",
            name="M7 Branch One",
            code="M7BR1",
            parent_id=dt.id,
            state_id=st.id,
            district_id=dt.id,
        )
        db_session.add(br1)
    br2 = db_session.query(OrgUnit).filter(OrgUnit.code == "M7BR2").first()
    if not br2:
        br2 = OrgUnit(
            level="branch",
            name="M7 Branch Two",
            code="M7BR2",
            parent_id=dt.id,
            state_id=st.id,
            district_id=dt.id,
        )
        db_session.add(br2)
    db_session.flush()

    def _mk_user(oid: str, role: str, br: OrgUnit) -> User:
        u = db_session.query(User).filter(User.officer_id == oid).first()
        if not u:
            u = User(
                officer_id=oid,
                full_name=f"User {oid}",
                email=f"{oid}@test.com",
                password_hash=hash_password("Pass@2026!"),
                role=role,
                branch_id=br.id,
                is_active=True,
                must_change_password=False,
            )
            db_session.add(u)
            db_session.flush()
        return u

    io1 = _mk_user("m7io1", "investigating_officer", br1)
    io2 = _mk_user("m7io2", "investigating_officer", br2)
    _mk_user("m7app2", "crime_analyst", br2)
    db_session.commit()
    return {
        "br1": br1,
        "br2": br2,
        "io1_token": _login(client, "m7io1", "Pass@2026!"),
        "io2_token": _login(client, "m7io2", "Pass@2026!"),
        "app2_token": _login(client, "m7app2", "Pass@2026!"),
        "io1": io1,
        "io2": io2,
    }


class TestJ5AndJ6FinanceAlertsAccess:
    def test_j5_finance_and_j6_cross_branch_expiry_revoke(self, client, db_session, m7_actors):
        # Create Case 1 (Branch 1) and Case 2 (Branch 2, sharing_level='branch')
        r1 = client.post(
            "/api/cases",
            headers={"Authorization": f"Bearer {m7_actors['io1_token']}"},
            json={"title": "M7 Branch1 Case", "category": "fraud", "sharing_level": "branch"},
        )
        assert r1.status_code == 201
        c1_id = r1.json()["id"]

        r2 = client.post(
            "/api/cases",
            headers={"Authorization": f"Bearer {m7_actors['io2_token']}"},
            json={"title": "M7 Branch2 Secret", "category": "fraud", "sharing_level": "branch"},
        )
        assert r2.status_code == 201
        c2_id = r2.json()["id"]

        # J5: Add structuring transactions to Case 1
        base = datetime(2026, 11, 5, 12, 0, tzinfo=UTC)
        for idx, amt in enumerate([46000, 47500, 49000]):
            db_session.add(
                Transaction(
                    case_id=uuid.UUID(c1_id),
                    from_account="M7ACC001",
                    to_account=f"M7ACC00{idx + 2}",
                    amount=amt,
                    txn_time=base + timedelta(hours=idx * 4),
                    channel="NEFT",
                )
            )
        db_session.commit()

        # J6: Seed shared phone in Neo4j between Case 1 and Case 2
        with get_neo4j_driver().session() as session:
            session.run(
                """
                MERGE (c1:Case {case_id: $c1}) SET c1.branch_id = $b1, c1.sharing_level = 'branch'
                MERGE (c2:Case {case_id: $c2}) SET c2.branch_id = $b2, c2.sharing_level = 'branch'
                MERGE (p:Phone {key: 'T:+919000099999'}) SET p.value = '+919000099999'
                MERGE (c1)-[:INCLUDES {mentions: 1}]->(p)
                MERGE (c2)-[:INCLUDES {mentions: 1}]->(p)
                """,
                c1=c1_id,
                c2=c2_id,
                b1=str(m7_actors["br1"].id),
                b2=str(m7_actors["br2"].id),
            )

        res = run_analyse_case(db_session, c1_id, mode="full", trigger="manual")
        assert res["status"] == "done", res

        # J5 APIs
        fin_sum = client.get(
            f"/api/cases/{c1_id}/finance/summary",
            headers={"Authorization": f"Bearer {m7_actors['io1_token']}"},
        )
        assert fin_sum.status_code == 200
        assert fin_sum.json()["txn_count"] == 3
        assert fin_sum.json()["flagged_count"] == 3

        fin_txns = client.get(
            f"/api/cases/{c1_id}/finance/transactions?flagged=true",
            headers={"Authorization": f"Bearer {m7_actors['io1_token']}"},
        )
        assert fin_txns.status_code == 200
        assert fin_txns.json()["total"] == 3

        trail = client.get(
            f"/api/cases/{c1_id}/finance/trail",
            headers={"Authorization": f"Bearer {m7_actors['io1_token']}"},
        )
        assert trail.status_code == 200
        assert len(trail.json()["edges"]) == 3

        tl = client.get(
            f"/api/cases/{c1_id}/graph/timeline",
            headers={"Authorization": f"Bearer {m7_actors['io1_token']}"},
        )
        assert tl.status_code == 200
        assert tl.json()["min"] is not None

        flags_r = client.get(
            f"/api/cases/{c1_id}/flags",
            headers={"Authorization": f"Bearer {m7_actors['io1_token']}"},
        )
        assert flags_r.status_code == 200
        struct_flags = [f for f in flags_r.json() if f["kind"] == "structuring"]
        assert len(struct_flags) == 1
        assert struct_flags[0]["reasons"] and "threshold" in struct_flags[0]["reasons"][0].lower()

        # J6 Limited-info check on BOTH sides: io1 and io2 see alerts without matched_case or matched_case_id
        alerts_r = client.get(
            "/api/alerts",
            headers={"Authorization": f"Bearer {m7_actors['io1_token']}"},
        )
        assert alerts_r.status_code == 200
        items = alerts_r.json()["items"]
        assert len(items) >= 1
        al = items[0]
        assert al["can_open"] is False
        assert "matched_case" not in al
        assert "matched_case_id" not in al
        assert al["matched_branch"]["name"] == "M7 Branch Two"
        assert "+919000099999" not in al["masked_value"]

        alerts_r2 = client.get(
            "/api/alerts",
            headers={"Authorization": f"Bearer {m7_actors['io2_token']}"},
        )
        assert alerts_r2.status_code == 200
        items2 = alerts_r2.json()["items"]
        assert len(items2) >= 1
        al2 = items2[0]
        assert al2["can_open"] is False
        assert "matched_case" not in al2
        assert "matched_case_id" not in al2
        assert al2["matched_branch"]["name"] == "M7 Branch One"
        assert "+919000099999" not in al2["masked_value"]

        # io1 cannot open Case 2 yet
        assert client.get(
            f"/api/cases/{c2_id}",
            headers={"Authorization": f"Bearer {m7_actors['io1_token']}"},
        ).status_code in (403, 404)

        # io1 requests access -> approver2 approves for 1 day
        req_r = client.post(
            "/api/access-requests",
            headers={"Authorization": f"Bearer {m7_actors['io1_token']}"},
            json={
                "alert_id": al["id"],
                "reason": "Cross-branch phone overlap requires joint review.",
            },
        )
        assert req_r.status_code == 201
        req_id = req_r.json()["id"]

        # Exceeding security.access_grant_days is rejected
        too_long = client.post(
            f"/api/access-requests/{req_id}/approve",
            headers={"Authorization": f"Bearer {m7_actors['app2_token']}"},
            json={"days": 99, "note": "Too long"},
        )
        assert too_long.status_code == 400

        app_r = client.post(
            f"/api/access-requests/{req_id}/approve",
            headers={"Authorization": f"Bearer {m7_actors['app2_token']}"},
            json={"days": 1, "note": "Approved for 24h"},
        )
        assert app_r.status_code == 200
        assert app_r.json()["expires_at"] is not None

        # io1 can now open Case 2
        assert (
            client.get(
                f"/api/cases/{c2_id}",
                headers={"Authorization": f"Bearer {m7_actors['io1_token']}"},
            ).status_code
            == 200
        )

        # Boundary expiry check: just before expiry still valid; past expiry denied & marked expired
        ar_row = db_session.get(AccessRequest, uuid.UUID(req_id))
        assert ar_row is not None
        ar_row.expires_at = datetime.now(UTC) + timedelta(seconds=30)
        db_session.commit()
        assert (
            client.get(
                f"/api/cases/{c2_id}",
                headers={"Authorization": f"Bearer {m7_actors['io1_token']}"},
            ).status_code
            == 200
        )

        ar_row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        db_session.commit()

        assert client.get(
            f"/api/cases/{c2_id}",
            headers={"Authorization": f"Bearer {m7_actors['io1_token']}"},
        ).status_code in (403, 404)
        db_session.refresh(ar_row)
        assert ar_row.state == "expired"

        # Scheduled expiry task also marks expired grants cleanly
        ar_row.state = "approved"
        ar_row.expires_at = datetime.now(UTC) - timedelta(minutes=5)
        db_session.commit()
        assert run_expire_access_requests(db_session) >= 1

        # Revoke check
        ar_row.state = "approved"
        ar_row.expires_at = datetime.now(UTC) + timedelta(days=1)
        db_session.commit()
        rev_r = client.post(
            f"/api/access-requests/{req_id}/revoke",
            headers={"Authorization": f"Bearer {m7_actors['app2_token']}"},
            json={"note": "Review complete"},
        )
        assert rev_r.status_code == 200
        assert client.get(
            f"/api/cases/{c2_id}",
            headers={"Authorization": f"Bearer {m7_actors['io1_token']}"},
        ).status_code in (403, 404)

        # Audit check: request, approve, expire, revoke all recorded
        audit_actions = {
            row.action
            for row in db_session.query(AuditLog).filter(AuditLog.object_id == req_id).all()
        }
        assert {
            "access.request",
            "access.approve",
            "access.expire",
            "access.revoke",
        } <= audit_actions
