"""M-2 tests: dynamic configuration, SSE filtering, permission change effect, audit verify."""

from __future__ import annotations

import pytest

from app.core.security import hash_password
from app.core.seed import seed_reference_config
from app.core.setup_state import get_setup_token, is_setup_done
from app.db.models.user import User
from app.routers.stream import can_receive_event
from app.workers.change_processor import process_batch


def _login(client, officer_id: str, password: str) -> str:
    r = client.post("/api/auth/login", json={"officer_id": officer_id, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture()
def admin_headers(client, db_session) -> dict[str, str]:
    seed_reference_config(db_session)
    if not is_setup_done(db_session):
        token = get_setup_token()
        r = client.post(
            "/api/setup/complete",
            json={
                "setup_token": token,
                "org_name": "Test HQ",
                "full_name": "Admin",
                "officer_id": "m2admin",
                "email": "m2admin@test.com",
                "password": "AdminPass@2026!",
                "timezone": "Asia/Kolkata",
            },
        )
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    # Ensure m2admin exists
    from sqlalchemy import text

    row = db_session.execute(text("SELECT id FROM users WHERE officer_id = 'm2admin'")).fetchone()
    if row is None:
        u = User(
            officer_id="m2admin",
            full_name="Admin",
            email="m2admin@test.com",
            password_hash=hash_password("AdminPass@2026!"),
            role="administrator",
            must_change_password=False,
        )
        db_session.add(u)
        db_session.commit()
    tok = _login(client, "m2admin", "AdminPass@2026!")
    return {"Authorization": f"Bearer {tok}"}


class TestDynamicConfig:
    def test_add_option_appears_in_public_config_and_outbox(
        self, client, db_session, admin_headers
    ):
        r = client.post(
            "/api/config/option-lists",
            headers=admin_headers,
            json={
                "list_key": "crime_category",
                "value": "drone_smuggling",
                "label": "Drone smuggling",
            },
        )
        assert r.status_code == 201, r.text

        pub = client.get("/api/config/public", headers=admin_headers)
        assert pub.status_code == 200
        cats = pub.json()["option_lists"]["crime_category"]
        assert any(
            c["value"] == "drone_smuggling" and c["label"] == "Drone smuggling" for c in cats
        )

        # Outbox processing
        processed = process_batch(db_session)
        assert processed >= 1

    def test_custom_field_appears_in_public_config(self, client, admin_headers):
        r = client.post(
            "/api/config/custom-fields",
            headers=admin_headers,
            json={
                "entity": "person",
                "key": "passport_country",
                "label": "Passport country",
                "field_type": "text",
                "is_required": False,
            },
        )
        assert r.status_code == 201, r.text

        pub = client.get("/api/config/public", headers=admin_headers)
        assert pub.status_code == 200
        fields = pub.json()["custom_fields"]["person"]
        assert any(f["key"] == "passport_country" for f in fields)

    def test_settings_validation_and_history(self, client, admin_headers):
        # Out-of-bounds rejected
        bad = client.put(
            "/api/config/settings",
            headers=admin_headers,
            json={"values": {"security.password_min_length": 2}},
        )
        assert bad.status_code == 422

        ok = client.put(
            "/api/config/settings",
            headers=admin_headers,
            json={"values": {"security.password_min_length": 14}},
        )
        assert ok.status_code == 200

        hist = client.get(
            "/api/config/settings/history?key=security.password_min_length",
            headers=admin_headers,
        )
        assert hist.status_code == 200
        assert hist.json()["total"] >= 1

    def test_permission_change_effect_without_restart(self, client, db_session, admin_headers):
        # Create an operator
        from sqlalchemy import text

        row = db_session.execute(text("SELECT id FROM users WHERE officer_id = 'm2op'")).fetchone()
        if row is None:
            op = User(
                officer_id="m2op",
                full_name="Operator",
                password_hash=hash_password("OpPass@2026!"),
                role="station_operator",
                must_change_password=False,
            )
            db_session.add(op)
            db_session.commit()
        op_tok = _login(client, "m2op", "OpPass@2026!")
        op_headers = {"Authorization": f"Bearer {op_tok}"}

        # Initially operator can get widget kpi_registry (requires registry.read)
        r1 = client.get("/api/dashboard/widgets/kpi_registry", headers=op_headers)
        assert r1.status_code == 200

        # Admin removes registry.read from station_operator
        mat_res = client.get("/api/config/permissions", headers=admin_headers)
        matrix = mat_res.json()["matrix"]
        matrix["station_operator"] = [p for p in matrix["station_operator"] if p != "registry.read"]

        # Cannot remove admin.permissions from administrator
        bad_matrix = dict(matrix)
        bad_matrix["administrator"] = [
            p for p in matrix["administrator"] if p != "admin.permissions"
        ]
        assert (
            client.put(
                "/api/config/permissions", headers=admin_headers, json={"matrix": bad_matrix}
            ).status_code
            == 422
        )

        # Save valid updated matrix
        upd = client.put("/api/config/permissions", headers=admin_headers, json={"matrix": matrix})
        assert upd.status_code == 200

        # Operator's next request is immediately 403 FORBIDDEN without restart
        r2 = client.get("/api/dashboard/widgets/kpi_registry", headers=op_headers)
        assert r2.status_code == 403

        # Restore registry.read so other tests aren't affected
        matrix["station_operator"].append("registry.read")
        client.put("/api/config/permissions", headers=admin_headers, json={"matrix": matrix})


class TestSSEAndAudit:
    def test_stream_ticket_and_scope_filtering(self, client, admin_headers):
        t = client.post("/api/stream/ticket", headers=admin_headers)
        assert t.status_code == 200
        assert "ticket" in t.json()

        # Role filtering
        admin_ev = {"event": "audit.created", "target_role": "administrator"}
        assert can_receive_event(admin_ev, user_id="u1", role="administrator") is True
        assert can_receive_event(admin_ev, user_id="u2", role="station_operator") is False

        # User filtering
        user_ev = {"event": "notification.created", "target_user_id": "u1"}
        assert can_receive_event(user_ev, user_id="u1", role="station_operator") is True
        assert can_receive_event(user_ev, user_id="u2", role="administrator") is False

        # Global config event
        cfg_ev = {"event": "config.changed", "data": {"scope": "options"}}
        assert can_receive_event(cfg_ev, user_id="u2", role="station_operator") is True

    def test_audit_verify_and_export(self, client, admin_headers):
        v = client.get("/api/audit/verify", headers=admin_headers)
        assert v.status_code == 200
        assert v.json()["ok"] is True

        exp = client.get("/api/audit/export", headers=admin_headers)
        assert exp.status_code == 200
        assert "text/csv" in exp.headers["content-type"]
