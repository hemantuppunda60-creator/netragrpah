"""Integration tests proving administrator isolation (403 on case/evidence/graph/registry) and aggregate-only counts."""

from __future__ import annotations

from app.core.security import hash_password
from app.core.seed import seed_reference_config
from app.core.setup_state import get_setup_token, is_setup_done
from app.db.models.cases import Case, CaseTask
from app.db.models.org import OrgUnit
from app.db.models.user import User


def _login(client, officer_id: str, password: str) -> str:
    r = client.post("/api/auth/login", json={"officer_id": officer_id, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def test_admin_403_on_case_evidence_graph_registry_and_200_on_aggregate_counts(client, db_session):
    db = db_session
    if not is_setup_done(db):
        tok = get_setup_token()
        r = client.post(
            "/api/setup/complete",
            json={
                "setup_token": tok,
                "org_name": "Isolation Test Bureau",
                "officer_id": "ADMIN_ISO",
                "full_name": "Isolation Admin",
                "email": "admin_iso@test.local",
                "password": "AdminPass@2026!",
            },
        )
        assert r.status_code == 200, r.text
        seed_reference_config(db)
        db.commit()

    br = db.query(OrgUnit).filter(OrgUnit.code == "ISO-BR1").first()
    if not br:
        st = OrgUnit(name="Iso State", level="state", code="ST_ISO")
        db.add(st)
        db.flush()
        dt = OrgUnit(
            name="Iso Dist",
            level="district",
            code="DT_ISO",
            parent_id=st.id,
            state_id=st.id,
        )
        db.add(dt)
        db.flush()
        br = OrgUnit(
            name="Iso Branch",
            level="branch",
            code="ISO-BR1",
            parent_id=dt.id,
            state_id=st.id,
            district_id=dt.id,
        )
        db.add(br)
        db.flush()

    io = db.query(User).filter(User.officer_id == "IO_ISO").first()
    if not io:
        io = User(
            officer_id="IO_ISO",
            full_name="IO Iso",
            role="investigating_officer",
            branch_id=br.id,
            password_hash=hash_password("TestPass@2026!"),
            is_active=True,
            must_change_password=False,
        )
        db.add(io)
        db.flush()

    case = db.query(Case).filter(Case.case_code == "ISO/2026/0001").first()
    if not case:
        case = Case(
            case_code="ISO/2026/0001",
            title="Secret Case Title Never Exposed To Admin",
            description="Confidential FIR description",
            category="robbery",
            branch_id=br.id,
            sharing_level="branch",
            status="under_investigation",
            created_by=io.id,
        )
        db.add(case)
        db.flush()
        db.add(
            CaseTask(
                case_id=case.id,
                title="Secret Task Title",
                description="Secret task instructions",
                assigned_to=io.id,
                created_by=io.id,
                priority="high",
                status="In Progress",
            )
        )
    db.commit()

    adm = db.query(User).filter(User.role == "administrator").first()
    adm_hdr = {"Authorization": f"Bearer {_login(client, adm.officer_id, 'AdminPass@2026!')}"}

    # Administrator must get 403 on case detail, evidence, graph, and registry
    assert client.get(f"/api/cases/{case.id}", headers=adm_hdr).status_code == 403
    assert client.get(f"/api/cases/{case.id}/evidence", headers=adm_hdr).status_code == 403
    assert client.get(f"/api/cases/{case.id}/graph", headers=adm_hdr).status_code == 403
    assert client.get("/api/persons", headers=adm_hdr).status_code == 403

    # Administrator must still get 200 with aggregate counts only (no titles or descriptions)
    r_cases_status = client.get("/api/dashboard/widgets/cases_by_status", headers=adm_hdr)
    assert r_cases_status.status_code == 200, r_cases_status.text
    assert r_cases_status.json()["state"] == "ok"
    assert "Secret Case Title" not in str(r_cases_status.json())
    assert "Confidential FIR" not in str(r_cases_status.json())

    r_tasks_status = client.get("/api/dashboard/widgets/task_status_counts", headers=adm_hdr)
    assert r_tasks_status.status_code == 200, r_tasks_status.text
    assert r_tasks_status.json()["data"]["counts"]["In Progress"] >= 1
    assert "Secret Task Title" not in str(r_tasks_status.json())

    r_trends = client.get("/api/analytics/trends", headers=adm_hdr)
    assert r_trends.status_code == 200, r_trends.text
    assert len(r_trends.json()["by_status"]) >= 1
    assert "Secret Case Title" not in str(r_trends.json())
