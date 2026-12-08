"""M-9 tests: security hardening, full API auth matrix, Docker secrets, and demo cleanup."""

from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.core.demo_cleanup import check_demo_data_present, cleanup_demo_data
from app.core.security import hash_password
from app.core.seed import seed_reference_config
from app.core.setup_state import get_setup_token, is_setup_done
from app.db.models.audit import AuditLog
from app.db.models.cases import Case
from app.db.models.org import OrgUnit
from app.db.models.user import User
from app.main import create_app


def _login(client, officer_id: str, password: str) -> str:
    r = client.post("/api/auth/login", json={"officer_id": officer_id, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture
def m9_actors(client, db_session):
    seed_reference_config(db_session)
    if not is_setup_done(db_session):
        r = client.post(
            "/api/setup/complete",
            json={
                "setup_token": get_setup_token(),
                "org_name": "M9 PD",
                "officer_id": "m9admin",
                "full_name": "M9 Admin",
                "email": "m9admin@test.com",
                "password": "AdminPass@2026!",
            },
        )
        assert r.status_code == 200, r.text

    br = db_session.query(OrgUnit).filter(OrgUnit.level == "branch").first()
    if not br:
        st = OrgUnit(level="state", name="M9 State", code="M9ST")
        db_session.add(st)
        db_session.flush()
        dt = OrgUnit(
            level="district", name="M9 District", code="M9DT", parent_id=st.id, state_id=st.id
        )
        db_session.add(dt)
        db_session.flush()
        br = OrgUnit(
            level="branch",
            name="M9 Branch",
            code="M9BR",
            parent_id=dt.id,
            state_id=st.id,
            district_id=dt.id,
        )
        db_session.add(br)
        db_session.commit()
        db_session.refresh(br)

    for oid, role in [("m9op", "station_operator"), ("m9io", "investigating_officer")]:
        if not db_session.query(User).filter(User.officer_id == oid).first():
            db_session.add(
                User(
                    officer_id=oid,
                    full_name=f"M9 {role}",
                    email=f"{oid}@test.com",
                    password_hash=hash_password("Pass@2026!"),
                    role=role,
                    branch_id=br.id,
                    is_active=True,
                    must_change_password=False,
                )
            )
    db_session.commit()

    return {
        "branch": br,
        "admin": _login(client, "m9admin", "AdminPass@2026!"),
        "op": _login(client, "m9op", "Pass@2026!"),
        "io": _login(client, "m9io", "Pass@2026!"),
    }


class TestM9SecurityHardening:
    def test_security_headers_and_conditional_hsts(self, client):
        r_http = client.get("/api/health")
        assert r_http.status_code == 200
        assert r_http.headers.get("X-Content-Type-Options") == "nosniff"
        assert r_http.headers.get("X-Frame-Options") == "DENY"
        assert "Strict-Transport-Security" not in r_http.headers
        assert "Content-Security-Policy" in r_http.headers

        r_https = client.get("/api/health", headers={"X-Forwarded-Proto": "https"})
        assert r_https.status_code == 200
        assert "Strict-Transport-Security" in r_https.headers

    def test_production_settings_reject_weak_secrets_and_wildcard_cors(self, tmp_path):
        with pytest.raises(ValidationError):
            Settings(
                APP_ENV="production",
                SECRET_KEY="too-short",
                NEO4J_PASSWORD="pw",
                MINIO_ACCESS_KEY="ak",
                MINIO_SECRET_KEY="sk",
            )

        with pytest.raises(ValidationError):
            Settings(
                APP_ENV="production",
                SECRET_KEY="x" * 64,
                CORS_ORIGINS="*",
                NEO4J_PASSWORD="pw",
                MINIO_ACCESS_KEY="ak",
                MINIO_SECRET_KEY="sk",
            )

        sec_file = tmp_path / "secret_key.txt"
        sec_file.write_text("y" * 64 + "\n", encoding="utf-8")
        s = Settings(
            APP_ENV="production",
            SECRET_KEY="",
            SECRET_KEY_FILE=str(sec_file),
            CORS_ORIGINS="https://netragraph.internal",
            NEO4J_PASSWORD="pw",
            MINIO_ACCESS_KEY="ak",
            MINIO_SECRET_KEY="sk",
        )
        assert s.SECRET_KEY == "y" * 64

    def test_docs_disabled_when_enable_docs_false(self, monkeypatch):
        from app.config import get_settings

        monkeypatch.setenv("ENABLE_DOCS", "false")
        get_settings.cache_clear()
        try:
            app_no_docs = create_app()
            paths = {r.path for r in app_no_docs.routes}
            assert "/api/docs" not in paths
            assert "/api/openapi.json" not in paths
        finally:
            monkeypatch.delenv("ENABLE_DOCS", raising=False)
            get_settings.cache_clear()

    def test_full_api_authorisation_matrix(self, client, m9_actors):
        # 1. Every protected route rejects unauthenticated requests with 401
        protected = [
            ("GET", "/api/auth/me"),
            ("GET", "/api/cases"),
            ("GET", "/api/persons"),
            ("GET", "/api/alerts"),
            ("GET", "/api/analytics/trends"),
            ("GET", "/api/analytics/hotspots"),
            ("GET", "/api/dashboard/layout"),
            ("GET", "/api/audit"),
            ("GET", "/api/users"),
            ("GET", "/api/config/settings"),
        ]
        for method, path in protected:
            r = client.request(method, path)
            assert r.status_code == 401, f"{method} {path} returned {r.status_code}"

        # 2. Administrator cannot read case content or run case summaries/finance
        adm = {"Authorization": f"Bearer {m9_actors['admin']}"}
        fake_cid = str(uuid.uuid4())
        for method, path in [
            ("GET", "/api/cases"),
            ("GET", f"/api/cases/{fake_cid}/graph"),
            ("GET", f"/api/cases/{fake_cid}/finance/summary"),
            ("POST", f"/api/cases/{fake_cid}/summary"),
        ]:
            r = client.request(method, path, headers=adm)
            assert r.status_code == 403, f"admin {method} {path} returned {r.status_code}"

        # 3. Station operator cannot access admin endpoints
        op = {"Authorization": f"Bearer {m9_actors['op']}"}
        for method, path in [
            ("GET", "/api/users"),
            ("GET", "/api/config/settings"),
            ("GET", "/api/config/permissions"),
            ("GET", "/api/audit"),
        ]:
            r = client.request(method, path, headers=op)
            assert r.status_code == 403, f"op {method} {path} returned {r.status_code}"


class TestM9DemoCleanup:
    def test_demo_cleanup_dry_run_and_execute_on_isolated_db(self, db_session, m9_actors):
        br = m9_actors["branch"]
        demo_io = User(
            officer_id="DEMO_IO",
            full_name="Demo Officer",
            email="demo_io@test.com",
            password_hash=hash_password("DemoPass@2026!"),
            role="investigating_officer",
            branch_id=br.id,
            is_active=True,
            must_change_password=False,
        )
        demo_an = User(
            officer_id="DEMO_ANALYST",
            full_name="Demo Analyst",
            email="demo_an@test.com",
            password_hash=hash_password("DemoPass@2026!"),
            role="crime_analyst",
            branch_id=br.id,
            is_active=True,
            must_change_password=False,
        )
        db_session.add_all([demo_io, demo_an])
        db_session.flush()

        demo_case = Case(
            case_code="NGPS/2026/0003",
            branch_id=br.id,
            title="Synthetic Demo Case",
            category="fraud",
            status="open",
            sharing_level="branch",
            created_by=demo_io.id,
        )
        db_session.add(demo_case)
        db_session.commit()

        pre = check_demo_data_present(db_session)
        assert pre["clean"] is False
        assert "NGPS/2026/0003" in pre["demo_cases"]
        assert set(pre["demo_users"]) >= {"DEMO_IO", "DEMO_ANALYST"}

        dry = cleanup_demo_data(db_session, dry_run=True)
        assert dry["dry_run"] is True
        assert "NGPS/2026/0003" in dry["cases"]
        assert check_demo_data_present(db_session)["clean"] is False

        done = cleanup_demo_data(db_session, dry_run=False, actor="cli")
        assert done["dry_run"] is False
        assert "NGPS/2026/0003" in done["cases"]
        assert check_demo_data_present(db_session)["clean"] is True

        audit = (
            db_session.query(AuditLog)
            .filter(AuditLog.action == "cli.cleanup_demo", AuditLog.officer_id == "cli")
            .first()
        )
        assert audit is not None


class TestM9PerformanceChecks:
    def test_trigram_indexes_and_search_latency(self, client, db_session, m9_actors):
        import time

        from sqlalchemy import text

        idx_rows = db_session.execute(
            text(
                "SELECT indexname FROM pg_indexes "
                "WHERE schemaname = 'public' AND indexdef ILIKE '%gin%'"
            )
        ).fetchall()
        assert len(idx_rows) >= 1

        op_hdrs = {"Authorization": f"Bearer {m9_actors['op']}"}
        t0 = time.perf_counter()
        res = client.get("/api/persons?q=Demo", headers=op_hdrs)
        elapsed_ms = (time.perf_counter() - t0) * 1000
        assert res.status_code == 200
        assert elapsed_ms < 500.0

    def test_accepted_prediction_restored_after_neo4j_wipe_and_rebuild(
        self, client, db_session, m9_actors
    ):
        from app.db.models.analysis import LinkPrediction
        from app.neo.client import ensure_constraints, get_neo4j_driver
        from app.pipeline.tasks import run_analyse_case

        io_hdrs = {"Authorization": f"Bearer {m9_actors['io']}"}
        cr = client.post(
            "/api/cases",
            headers=io_hdrs,
            json={"title": "Accepted Pred Rebuild Case", "category": "fraud"},
        )
        assert cr.status_code == 201
        cid = cr.json()["id"]

        ensure_constraints()
        drv = get_neo4j_driver()
        k1 = "phone:+919000077701"
        k2 = "phone:+919000077702"
        with drv.session() as ns:
            ns.run(
                """
                MERGE (c:Case {case_id: $cid})
                MERGE (a:Phone {key: $k1}) SET a.value = '+919000077701'
                MERGE (b:Phone {key: $k2}) SET b.value = '+919000077702'
                MERGE (c)-[:INCLUDES {case_id: $cid, mentions: 1}]->(a)
                MERGE (c)-[:INCLUDES {case_id: $cid, mentions: 1}]->(b)
                """,
                cid=cid,
                k1=k1,
                k2=k2,
            )

        lp = LinkPrediction(
            case_id=uuid.UUID(cid),
            src_key=k1,
            dst_key=k2,
            score=0.91,
            method="adamic_adar",
            state="accepted",
        )
        db_session.add(lp)
        db_session.commit()

        # Simulate Neo4j wipe of accepted links followed by rebuild
        with drv.session() as ns:
            ns.run("MATCH ()-[l:LINK {case_id: $cid}]->() DELETE l", cid=cid)

        run_analyse_case(db_session, cid, mode="full", trigger="cli")

        with drv.session() as ns:
            cnt = ns.run(
                """
                MATCH (a:Phone {key: $k1})-[l:LINK {
                    case_id: $cid,
                    verified: true,
                    origin: 'prediction_accepted'
                }]->(b:Phone {key: $k2})
                RETURN count(l) AS n
                """,
                cid=cid,
                k1=k1,
                k2=k2,
            ).single()["n"]
        assert int(cnt) == 1
