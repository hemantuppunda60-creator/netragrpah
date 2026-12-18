"""Tests for Case Task Assignment (permissions, scoping, status flow, admin stats, audit)."""

from __future__ import annotations

import uuid
from datetime import date, timedelta

from app.core.security import hash_password
from app.core.seed import seed_reference_config
from app.core.setup_state import get_setup_token, is_setup_done
from app.db.models.alerts import CrossAlert, Notification
from app.db.models.audit import AuditLog
from app.db.models.cases import Case
from app.db.models.org import OrgUnit
from app.db.models.user import User


def _login(client, officer_id: str, password: str) -> str:
    r = client.post("/api/auth/login", json={"officer_id": officer_id, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def _setup_users_and_case(client, db):
    if not is_setup_done(db):
        tok = get_setup_token()
        r = client.post(
            "/api/setup/complete",
            json={
                "setup_token": tok,
                "org_name": "Task Test Bureau",
                "officer_id": "ADMIN_TASK",
                "full_name": "Task Admin",
                "email": "admin_task@test.local",
                "password": "AdminPass@2026!",
            },
        )
        assert r.status_code == 200, r.text
        seed_reference_config(db)
        db.commit()

    def _get_or_create_branch(code: str, name: str) -> OrgUnit:
        existing = db.query(OrgUnit).filter(OrgUnit.code == code).first()
        if existing:
            return existing
        st = OrgUnit(name=f"State {code}", level="state", code=f"ST_{code}")
        db.add(st)
        db.flush()
        dist = OrgUnit(
            name=f"District {code}",
            level="district",
            code=f"DT_{code}",
            parent_id=st.id,
            state_id=st.id,
        )
        db.add(dist)
        db.flush()
        br = OrgUnit(
            name=name,
            level="branch",
            code=code,
            parent_id=dist.id,
            state_id=st.id,
            district_id=dist.id,
        )
        db.add(br)
        db.flush()
        return br

    br1 = _get_or_create_branch("TB-BR1", "Task Branch 1")
    br2 = _get_or_create_branch("TB-BR2", "Task Branch 2")

    def _get_or_create_user(oid: str, name: str, role: str, branch_id) -> User:
        u = db.query(User).filter(User.officer_id == oid).first()
        if u:
            return u
        u = User(
            officer_id=oid,
            full_name=name,
            role=role,
            branch_id=branch_id,
            password_hash=hash_password("TestPass@2026!"),
            is_active=True,
            must_change_password=False,
        )
        db.add(u)
        db.flush()
        return u

    adm = db.query(User).filter(User.role == "administrator").first()
    io = _get_or_create_user("IO_TASK1", "IO Task", "investigating_officer", br1.id)
    analyst_br1 = _get_or_create_user("AN_TASK1", "Analyst Br1", "crime_analyst", br1.id)
    analyst_br2 = _get_or_create_user("AN_TASK2", "Analyst Br2", "crime_analyst", br2.id)

    case = db.query(Case).filter(Case.case_code == "TB/2026/0001").first()
    if not case:
        case = Case(
            case_code="TB/2026/0001",
            title="Sensitive Branch 1 Investigation",
            category="fraud",
            branch_id=br1.id,
            sharing_level="branch",
            status="under_investigation",
            created_by=io.id,
        )
        db.add(case)
        db.flush()

    db.commit()
    return adm, io, analyst_br1, analyst_br2, case


def test_task_lifecycle_scoping_admin_and_audit(client, db_session):
    db = db_session
    adm, io, analyst_br1, analyst_br2, case = _setup_users_and_case(client, db)

    io_hdr = {"Authorization": f"Bearer {_login(client, io.officer_id, 'TestPass@2026!')}"}
    an1_hdr = {
        "Authorization": f"Bearer {_login(client, analyst_br1.officer_id, 'TestPass@2026!')}"
    }
    an2_hdr = {
        "Authorization": f"Bearer {_login(client, analyst_br2.officer_id, 'TestPass@2026!')}"
    }
    adm_hdr = {"Authorization": f"Bearer {_login(client, adm.officer_id, 'AdminPass@2026!')}"}

    # 1. Assignee without case access (different branch, no grant) must be refused
    r_denied = client.post(
        f"/api/cases/{case.id}/tasks",
        headers=io_hdr,
        json={
            "title": "Cross-branch task",
            "description": "Should be refused",
            "assigned_to": str(analyst_br2.id),
            "priority": "high",
        },
    )
    assert r_denied.status_code == 403, r_denied.text

    # Grant time-limited access to analyst_br2 via CrossAlert + access-request workflow
    case2 = Case(
        case_code="TB/2026/0002",
        title="Branch 2 Case",
        category="fraud",
        branch_id=analyst_br2.branch_id,
        sharing_level="branch",
        status="open",
        created_by=analyst_br2.id,
    )
    db.add(case2)
    db.flush()
    alert = CrossAlert(
        case_id=case2.id,
        matched_case_id=case.id,
        matched_branch_id=case.branch_id,
        entity_type="phone",
        entity_key_hash="abc123",
        masked_value="***101",
    )
    db.add(alert)
    db.commit()

    r_req = client.post(
        "/api/access-requests",
        headers=an2_hdr,
        json={"alert_id": str(alert.id), "reason": "Assist with CDR analysis"},
    )
    assert r_req.status_code == 201, r_req.text
    req_id = r_req.json()["id"]
    r_app = client.post(
        f"/api/access-requests/{req_id}/approve",
        headers=adm_hdr,
        json={"days": 1},
    )
    assert r_app.status_code == 200, r_app.text

    # 2. IO assigns "Check call records" to analyst_br1
    due_yesterday = (date.today() - timedelta(days=1)).isoformat()
    r_create = client.post(
        f"/api/cases/{case.id}/tasks",
        headers=io_hdr,
        json={
            "title": "Check call records",
            "description": "Review CDRs for +919000000101",
            "assigned_to": str(analyst_br1.id),
            "priority": "urgent",
            "due_date": due_yesterday,
        },
    )
    assert r_create.status_code == 201, r_create.text
    task = r_create.json()
    assert task["status"] == "To Do"
    assert task["is_overdue"] is True
    task_id = task["id"]

    # Notification created for analyst_br1
    notif = (
        db.query(Notification)
        .filter(Notification.user_id == analyst_br1.id, Notification.kind == "task_assigned")
        .first()
    )
    assert notif is not None
    assert "Check call records" in notif.title

    # 3. Status flow: To Do -> In Progress -> Testing (by assignee), Completed refused without task.approve
    r_my = client.get("/api/tasks/my", headers=an1_hdr)
    assert r_my.status_code == 200
    assert r_my.json()["overdue_count"] >= 1
    assert any(t["id"] == task_id for t in r_my.json()["items"])

    r_prog = client.patch(
        f"/api/cases/{case.id}/tasks/{task_id}",
        headers=an1_hdr,
        json={"status": "In Progress"},
    )
    assert r_prog.status_code == 200, r_prog.text
    assert r_prog.json()["status"] == "In Progress"

    # Analyst cannot jump directly or approve completion without task.approve
    r_self_approve = client.patch(
        f"/api/cases/{case.id}/tasks/{task_id}",
        headers=an1_hdr,
        json={"status": "Completed"},
    )
    assert r_self_approve.status_code in (400, 403)

    r_testing = client.patch(
        f"/api/cases/{case.id}/tasks/{task_id}",
        headers=an1_hdr,
        json={"status": "Testing"},
    )
    assert r_testing.status_code == 200, r_testing.text
    assert r_testing.json()["status"] == "Testing"

    # IO approves completion
    r_done = client.patch(
        f"/api/cases/{case.id}/tasks/{task_id}",
        headers=io_hdr,
        json={"status": "Completed"},
    )
    assert r_done.status_code == 200, r_done.text
    assert r_done.json()["status"] == "Completed"
    assert r_done.json()["approved_by"] == str(io.id)

    # 4. Administrator gets counts only with NO titles, descriptions, or case details
    r_adm_case = client.get(f"/api/cases/{case.id}/tasks", headers=adm_hdr)
    assert r_adm_case.status_code == 403
    r_adm_stats = client.get("/api/tasks/stats", headers=adm_hdr)
    assert r_adm_stats.status_code == 200, r_adm_stats.text
    stats_body = r_adm_stats.json()
    assert stats_body["counts"]["Completed"] >= 1
    assert "Check call records" not in str(stats_body)
    assert "Sensitive Branch 1" not in str(stats_body)

    r_adm_widget = client.get("/api/dashboard/widgets/task_status_counts", headers=adm_hdr)
    assert r_adm_widget.status_code == 200
    assert "Check call records" not in str(r_adm_widget.json())

    # 5. Audit entries recorded for create, assign, and status_change
    audits = (
        db.query(AuditLog)
        .filter(AuditLog.object_type == "case_task", AuditLog.object_id == str(uuid.UUID(task_id)))
        .all()
    )
    actions = {a.action for a in audits}
    assert {"task.create", "task.assign", "task.status_change"}.issubset(actions)

    # Assigned-with-grant user (analyst_br2) can now be assigned
    r_granted = client.post(
        f"/api/cases/{case.id}/tasks",
        headers=io_hdr,
        json={
            "title": "Cross-branch CDR check",
            "assigned_to": str(analyst_br2.id),
            "priority": "medium",
        },
    )
    assert r_granted.status_code == 201, r_granted.text
