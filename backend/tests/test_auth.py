"""M-1 auth tests: lockout, token rotation, TOTP, setup."""

from __future__ import annotations

import pytest


class TestSetup:
    def test_setup_status_needs_setup(self, client):
        r = client.get("/api/setup/status")
        assert r.status_code == 200
        assert r.json()["needs_setup"] is True

    def test_setup_complete_bad_token(self, client):
        r = client.post(
            "/api/setup/complete",
            json={
                "setup_token": "wrong-token",
                "org_name": "Test PD",
                "full_name": "Admin User",
                "officer_id": "admin001",
                "email": "admin@test.com",
                "password": "StrongPass123!",
                "timezone": "Asia/Kolkata",
            },
        )
        assert r.status_code == 401
        assert r.json()["error"]["code"] == "AUTH_INVALID_CREDENTIALS"

    def test_setup_complete_success(self, client, db_session):
        from app.core.setup_state import get_setup_token

        token = get_setup_token()

        r = client.post(
            "/api/setup/complete",
            json={
                "setup_token": token,
                "org_name": "NetraGraph PD",
                "full_name": "Super Admin",
                "officer_id": "sadmin001",
                "email": "sadmin@test.com",
                "password": "SuperSecure@2026!",
                "timezone": "Asia/Kolkata",
            },
        )
        assert r.status_code == 200, r.text
        data = r.json()
        assert "access_token" in data
        assert data["user"]["role"] == "administrator"


class TestLogin:
    @pytest.fixture(autouse=True)
    def _setup_admin(self, client, db_session):
        """Create the first admin so setup is done."""
        from app.core.setup_state import get_setup_token, is_setup_done

        if not is_setup_done(db_session):
            token = get_setup_token()
            client.post(
                "/api/setup/complete",
                json={
                    "setup_token": token,
                    "org_name": "Test PD",
                    "full_name": "Admin",
                    "officer_id": "testadmin",
                    "email": "admin@testpd.com",
                    "password": "TestPass@2026!",
                    "timezone": "Asia/Kolkata",
                },
            )
        db_session.commit()

    def test_login_success(self, client):
        r = client.post(
            "/api/auth/login",
            json={"officer_id": "testadmin", "password": "TestPass@2026!"},
        )
        assert r.status_code == 200
        data = r.json()
        assert "access_token" in data
        assert data["user"]["officer_id"] == "testadmin"

    def test_login_wrong_password(self, client):
        r = client.post(
            "/api/auth/login",
            json={"officer_id": "testadmin", "password": "WrongPassword!"},
        )
        assert r.status_code == 401
        assert r.json()["error"]["code"] == "AUTH_INVALID_CREDENTIALS"

    def test_login_nonexistent_user(self, client):
        r = client.post(
            "/api/auth/login",
            json={"officer_id": "nobody", "password": "Whatever!"},
        )
        assert r.status_code == 401

    def test_lockout_after_5_failures(self, client, db_session):
        """After 5 wrong passwords the account must be locked."""
        # First create a fresh lockable user
        from app.core.security import hash_password
        from app.db.models.user import User

        u = User(
            officer_id="locktest",
            full_name="Lock Test",
            password_hash=hash_password("CorrectPass@2026!"),
            role="station_operator",
            must_change_password=False,
        )
        db_session.add(u)
        db_session.commit()

        for _ in range(5):
            r = client.post(
                "/api/auth/login",
                json={"officer_id": "locktest", "password": "wrong"},
            )
            assert r.status_code == 401

        # 6th attempt should be locked
        r = client.post(
            "/api/auth/login",
            json={"officer_id": "locktest", "password": "CorrectPass@2026!"},
        )
        assert r.status_code == 423
        assert r.json()["error"]["code"] == "AUTH_LOCKED"


class TestTokenRotation:
    @pytest.fixture()
    def auth_tokens(self, client, db_session):
        from app.core.setup_state import get_setup_token, is_setup_done

        if not is_setup_done(db_session):
            token = get_setup_token()
            client.post(
                "/api/setup/complete",
                json={
                    "setup_token": token,
                    "org_name": "Test PD",
                    "full_name": "Admin",
                    "officer_id": "rotateadmin",
                    "email": "ra@testpd.com",
                    "password": "RotatePass@2026!",
                    "timezone": "Asia/Kolkata",
                },
            )
            db_session.commit()

        r = client.post(
            "/api/auth/login",
            json={"officer_id": "rotateadmin", "password": "RotatePass@2026!"},
        )
        assert r.status_code == 200
        return r.json()

    def test_refresh_issues_new_token(self, client, auth_tokens):
        old_token = auth_tokens["access_token"]
        # The refresh cookie was set by the login response
        r = client.post("/api/auth/refresh")
        assert r.status_code == 200
        new_token = r.json()["access_token"]
        assert new_token != old_token

    def test_logout_revokes_session(self, client, auth_tokens):
        access_token = auth_tokens["access_token"]
        r = client.post(
            "/api/auth/logout",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        assert r.status_code == 204

        # Refresh should fail now
        r2 = client.post("/api/auth/refresh")
        assert r2.status_code == 401
