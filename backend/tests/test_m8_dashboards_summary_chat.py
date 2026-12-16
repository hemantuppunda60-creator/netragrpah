"""M-8 tests: dashboard widgets, trends/hotspots/forecast, summary validator, PDF, fake LLM, and chat (J7, J9)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app.core.safety import validate_summary_sections
from app.core.security import hash_password
from app.core.seed import seed_reference_config
from app.core.setup_state import get_setup_token, is_setup_done
from app.db.models.audit import AuditLog
from app.db.models.cases import Case
from app.db.models.config import SystemSetting
from app.db.models.org import OrgUnit
from app.db.models.user import User
from app.pipeline.llm import depseudonymise_text, pseudonymise_facts


def _login(client, officer_id: str, password: str) -> str:
    r = client.post("/api/auth/login", json={"officer_id": officer_id, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


class TestSummaryValidatorAndPseudonymisation:
    def test_validator_drops_unsupported_and_forbidden(self):
        fact_map = {
            "f1": {
                "id": "f1",
                "text": "Case NGPS/2026/0001 involves Demo Person 001 with 3 transfers.",
            }
        }
        ok, _ = validate_summary_sections(
            [
                {
                    "title": "Overview",
                    "items": [
                        {"text": "Case NGPS/2026/0001 shows 3 transfers.", "fact_ids": ["f1"]}
                    ],
                }
            ],
            fact_map,
        )
        assert ok is True

        ok_bad_word, err1 = validate_summary_sections(
            [
                {
                    "title": "Overview",
                    "items": [{"text": "Demo Person 001 is guilty.", "fact_ids": ["f1"]}],
                }
            ],
            fact_map,
        )
        assert ok_bad_word is False and "guilty" in (err1 or "").lower()

        ok_hallucinated, err2 = validate_summary_sections(
            [
                {
                    "title": "Overview",
                    "items": [
                        {"text": "Case NGPS/2026/0001 has 999 transfers.", "fact_ids": ["f1"]}
                    ],
                }
            ],
            fact_map,
        )
        assert ok_hallucinated is False and "999" in (err2 or "")

        ok_unknown_id, _ = validate_summary_sections(
            [{"title": "Overview", "items": [{"text": "Something.", "fact_ids": ["f99"]}]}],
            fact_map,
        )
        assert ok_unknown_id is False

    def test_pseudonymise_and_restore(self):
        facts = [
            {
                "id": "f1",
                "text": "Ramesh Kumar called +919000012345 from DEMOACC0001.",
                "notes": "secret",
            }
        ]
        masked, mapping = pseudonymise_facts(facts, person_names=["Ramesh Kumar"])
        assert "Ramesh Kumar" not in masked[0]["text"]
        assert "+919000012345" not in masked[0]["text"]
        assert "DEMOACC0001" not in masked[0]["text"]
        assert "notes" not in masked[0]
        restored = depseudonymise_text(masked[0]["text"], mapping)
        assert (
            "Ramesh Kumar" in restored and "+919000012345" in restored and "DEMOACC0001" in restored
        )


@pytest.fixture()
def m8_actor(client, db_session) -> dict[str, Any]:
    seed_reference_config(db_session)
    if not is_setup_done(db_session):
        token = get_setup_token()
        client.post(
            "/api/setup/complete",
            json={
                "setup_token": token,
                "org_name": "M8 PD",
                "full_name": "M8 Admin",
                "officer_id": "m8admin",
                "email": "m8admin@test.com",
                "password": "AdminPass@2026!",
                "timezone": "Asia/Kolkata",
            },
        )
    br = db_session.query(OrgUnit).filter(OrgUnit.level == "branch").first()
    if not br:
        st = OrgUnit(level="state", name="M8 State", code="M8ST")
        db_session.add(st)
        db_session.flush()
        dt = OrgUnit(
            level="district", name="M8 District", code="M8DT", parent_id=st.id, state_id=st.id
        )
        db_session.add(dt)
        db_session.flush()
        br = OrgUnit(
            level="branch",
            name="M8 Branch",
            code="M8BR",
            parent_id=dt.id,
            state_id=st.id,
            district_id=dt.id,
        )
        db_session.add(br)
        db_session.flush()
    u = db_session.query(User).filter(User.officer_id == "m8io").first()
    if not u:
        u = User(
            officer_id="m8io",
            full_name="M8 Officer",
            email="m8io@test.com",
            password_hash=hash_password("Pass@2026!"),
            role="investigating_officer",
            branch_id=br.id,
            is_active=True,
            must_change_password=False,
        )
        db_session.add(u)
        db_session.commit()
    return {"user": u, "branch": br, "token": _login(client, "m8io", "Pass@2026!")}


class TestM8DashboardsTrendsSummaryPdfAndChat:
    def test_widgets_trends_hotspots_summary_pdf_and_chat(
        self, client, db_session, m8_actor, monkeypatch
    ):
        hdrs = {"Authorization": f"Bearer {m8_actor['token']}"}
        # Seed 3 cases across 3 months with coordinates for trends, forecast, hotspots
        now = datetime.now(UTC)
        case_ids: list[str] = []
        for idx, days_ago in enumerate([75, 45, 5]):
            r = client.post(
                "/api/cases",
                headers=hdrs,
                json={
                    "title": f"M8 Trend Case {idx}",
                    "category": "fraud",
                    "occurred_at": (now - timedelta(days=days_ago)).isoformat(),
                    "lat": 19.076 + idx * 0.001,
                    "lng": 72.877 + idx * 0.001,
                    "location_text": "Demo Ward",
                },
            )
            assert r.status_code == 201
            case_ids.append(r.json()["id"])

        cid = case_ids[-1]

        # Dashboard widgets (J7 shapes)
        for wkey in [
            "kpi_cases",
            "my_cases",
            "recent_activity",
            "cases_by_status",
            "crimes_over_time",
        ]:
            wr = client.get(f"/api/dashboard/widgets/{wkey}", headers=hdrs)
            assert wr.status_code == 200
            assert "state" in wr.json() and "data" in wr.json()

        # Trends & forecast
        tr = client.get("/api/analytics/trends", headers=hdrs)
        assert tr.status_code == 200
        assert len(tr.json()["series"]) >= 3
        assert tr.json()["forecast"]["enough_history"] is True

        # Hotspots
        hs = client.get("/api/analytics/hotspots", headers=hdrs)
        assert hs.status_code == 200
        assert len(hs.json()["cells"]) >= 1

        # Summary & PDF with model OFF (default)
        sr = client.post(f"/api/cases/{cid}/summary", headers=hdrs, json={"mode": "auto"})
        assert sr.status_code == 200
        s_body = sr.json()
        assert s_body["generated_with"] == "template"
        assert len(s_body["sections"]) >= 1
        assert "not evidence" in s_body["disclaimer"].lower()

        rr = client.post(
            f"/api/cases/{cid}/reports",
            headers=hdrs,
            json={"include": ["summary", "people", "flags", "evidence_list"]},
        )
        assert rr.status_code == 201
        rep_id = rr.json()["id"]
        dl = client.get(f"/api/reports/{rep_id}/download", headers=hdrs)
        assert dl.status_code == 200
        assert dl.content.startswith(b"%PDF-")

        # Summary with fake local LLM endpoint (valid JSON -> llm, invalid JSON -> fallback to template)
        monkeypatch.setenv("LLM_BASE_URL", "http://localhost:11434/v1")
        from app.config import get_settings

        get_settings.cache_clear()
        s_row = db_session.get(SystemSetting, "llm.enabled")
        if s_row:
            s_row.value = True
            db_session.commit()
        from app.core.settings_store import evict_settings_cache

        evict_settings_cache()

        class _FakeResp:
            def __init__(self, content: str):
                self._c = content

            def raise_for_status(self) -> None:
                return None

            def json(self) -> dict[str, Any]:
                return {
                    "choices": [{"message": {"content": self._c}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 10},
                }

        class _FakeClientValid:
            def __init__(self, *a, **kw):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def post(self, *a, **kw):
                payload = json.dumps(
                    {
                        "sections": [
                            {
                                "title": "Case at a glance",
                                "items": [
                                    {"text": "Case recorded in Demo Ward.", "fact_ids": ["f1"]}
                                ],
                            }
                        ]
                    }
                )
                return _FakeResp(payload)

        # Actually cite exact case code from f1 so validator passes
        c_obj = db_session.get(Case, cid)
        assert c_obj is not None

        class _FakeClientExact(_FakeClientValid):
            def post(self, *a, **kw):
                payload = json.dumps(
                    {
                        "sections": [
                            {
                                "title": "Case at a glance",
                                "items": [
                                    {"text": f"Case {c_obj.case_code} is open.", "fact_ids": ["f1"]}
                                ],
                            }
                        ]
                    }
                )
                return _FakeResp(payload)

        monkeypatch.setattr("app.pipeline.llm.httpx.Client", _FakeClientExact)
        sr_llm = client.post(f"/api/cases/{cid}/summary", headers=hdrs, json={"mode": "auto"})
        assert sr_llm.status_code == 200
        assert sr_llm.json()["generated_with"] == "llm"

        rep_llm = client.post(f"/api/cases/{cid}/reports", headers=hdrs, json={"mode": "auto"})
        assert rep_llm.status_code == 201
        rep_id = rep_llm.json()["id"]
        reps_list = client.get(f"/api/cases/{cid}/reports", headers=hdrs)
        assert reps_list.status_code == 200
        rep_meta = next(r for r in reps_list.json()["items"] if r["id"] == rep_id)
        assert rep_meta["params"]["generated_with"] == "llm"
        dl_llm = client.get(f"/api/reports/{rep_id}/download", headers=hdrs)
        assert dl_llm.status_code == 200 and dl_llm.content.startswith(b"%PDF-")

        # Now make fake LLM return forbidden word -> validator rejects -> fallback to template
        class _FakeClientBad(_FakeClientValid):
            def post(self, *a, **kw):
                return _FakeResp(
                    json.dumps(
                        {
                            "sections": [
                                {
                                    "title": "Case at a glance",
                                    "items": [{"text": "Everyone is guilty.", "fact_ids": ["f1"]}],
                                }
                            ]
                        }
                    )
                )

        monkeypatch.setattr("app.pipeline.llm.httpx.Client", _FakeClientBad)
        sr_fb = client.post(f"/api/cases/{cid}/summary", headers=hdrs, json={"mode": "auto"})
        assert sr_fb.status_code == 200
        assert sr_fb.json()["generated_with"] == "template"

        # Restore llm.enabled = False
        if s_row:
            s_row.value = False
            db_session.commit()
        evict_settings_cache()
        get_settings.cache_clear()

        # Chat intents & policy denial (J9)
        sug = client.get("/api/chat/suggestions", headers=hdrs)
        assert sug.status_code == 200 and len(sug.json()["items"]) >= 1

        sess = client.post("/api/chat/sessions", headers=hdrs, json={"case_id": cid})
        assert sess.status_code == 201
        sid = sess.json()["id"]

        ok_msg = client.post(
            f"/api/chat/sessions/{sid}/messages",
            headers=hdrs,
            json={"content": "How many cases are open?"},
        )
        assert ok_msg.status_code == 200
        assert ok_msg.json()["intent"] == "count_records"

        denied_msg = client.post(
            f"/api/chat/sessions/{sid}/messages",
            headers=hdrs,
            json={"content": "Who is guilty in this case?"},
        )
        assert denied_msg.status_code == 200
        assert denied_msg.json()["intent"] == "denied"
        assert "cannot answer" in denied_msg.json()["content"].lower()

        denied_audit = (
            db_session.query(AuditLog)
            .filter(AuditLog.action == "chat.query", AuditLog.outcome == "denied")
            .first()
        )
        assert denied_audit is not None

        ood_msg = client.post(
            f"/api/chat/sessions/{sid}/messages",
            headers=hdrs,
            json={"content": "What is the weather in Tokyo tomorrow?"},
        )
        assert ood_msg.status_code == 200
        assert ood_msg.json()["intent"] == "help"

    def test_all_roles_dashboards_and_live_update(self, client, db_session, m8_actor):
        import uuid

        from app.core.events import LIVE_CHANNEL, _get_redis
        from app.db.models.audit import ChangeEvent
        from app.routers.stream import can_receive_event
        from app.workers.change_processor import dispatch_event

        br = m8_actor["branch"]
        for oid, role in [("m8op", "station_operator"), ("m8ca", "crime_analyst")]:
            if not db_session.query(User).filter(User.officer_id == oid).first():
                db_session.add(
                    User(
                        officer_id=oid,
                        full_name=f"M8 {role}",
                        email=f"{oid}@test.com",
                        password_hash=hash_password("Pass@2026!"),
                        role=role,
                        branch_id=br.id,
                        is_active=True,
                        must_change_password=False,
                    )
                )
        db_session.commit()

        op_tok = _login(client, "m8op", "Pass@2026!")
        ca_tok = _login(client, "m8ca", "Pass@2026!")
        admin_tok = _login(client, "m8admin", "AdminPass@2026!")
        io_tok = m8_actor["token"]

        # Load synthetic demo person & case so every role's dashboard has real non-empty data
        p_res = client.post(
            "/api/persons",
            headers={"Authorization": f"Bearer {op_tok}"},
            json={
                "full_name": "Demo Person M8",
                "date_of_birth": "1990-01-15",
                "address_text": "10 Demo Street",
                "identifiers": [{"kind": "phone", "value": "9000099881"}],
            },
        )
        assert p_res.status_code == 201, p_res.text

        c_seed = client.post(
            "/api/cases",
            headers={"Authorization": f"Bearer {io_tok}"},
            json={
                "title": "Demo M8 Dashboard Case",
                "category": "fraud",
                "occurred_at": datetime.now(UTC).isoformat(),
                "lat": 19.076,
                "lng": 72.877,
                "location_text": "Demo Ward",
            },
        )
        assert c_seed.status_code == 201, c_seed.text

        role_tokens = [
            ("administrator", admin_tok),
            ("investigating_officer", io_tok),
            ("station_operator", op_tok),
            ("crime_analyst", ca_tok),
        ]
        for role, tok in role_tokens:
            rh = {"Authorization": f"Bearer {tok}"}
            lay = client.get("/api/dashboard/layout", headers=rh)
            assert lay.status_code == 200, f"{role}: {lay.text}"
            widgets = lay.json()["widgets"]
            assert len(widgets) >= 1
            non_empty = False
            for w in widgets:
                wr = client.get(f"/api/dashboard/widgets/{w['key']}", headers=rh)
                assert wr.status_code == 200, f"{role}/{w['key']}: {wr.text}"
                body = wr.json()
                if (
                    body.get("state") == "ok"
                    and isinstance(body.get("data"), dict)
                    and any(bool(v) for v in body["data"].values())
                ):
                    non_empty = True
            assert non_empty, f"{role} had no widget with non-empty data"

        # Live dashboard update (J7): creating a case writes change_events outbox row
        # that dispatches a 'case.changed' SSE envelope deliverable to subscribed users
        io_hdrs = {"Authorization": f"Bearer {io_tok}"}
        ticket_res = client.post("/api/stream/ticket", headers=io_hdrs)
        assert ticket_res.status_code == 200 and "ticket" in ticket_res.json()

        pubsub = _get_redis().pubsub()
        pubsub.subscribe(LIVE_CHANNEL)
        pubsub.get_message(timeout=1.0)  # drain subscribe ack

        try:
            before = client.get("/api/dashboard/widgets/kpi_cases", headers=io_hdrs)
            assert before.status_code == 200
            total_before = before.json()["data"].get("total", 0)

            created = client.post(
                "/api/cases",
                headers=io_hdrs,
                json={"title": "M8 Live Update Case", "category": "theft"},
            )
            assert created.status_code == 201
            new_case_id = created.json()["id"]

            after = client.get("/api/dashboard/widgets/kpi_cases", headers=io_hdrs)
            assert after.status_code == 200
            assert after.json()["data"]["total"] == total_before + 1

            ev = (
                db_session.query(ChangeEvent)
                .filter(
                    ChangeEvent.kind == "case.updated",
                    ChangeEvent.case_id == uuid.UUID(new_case_id),
                )
                .order_by(ChangeEvent.id.desc())
                .first()
            )
            assert ev is not None

            dispatch_event(ev.kind, str(ev.case_id), ev.payload)

            msg = pubsub.get_message(ignore_subscribe_messages=True, timeout=2.0)
            assert msg is not None and msg.get("data")
            envelope = json.loads(msg["data"])
            assert envelope["event"] == "case.changed"
            assert envelope["case_id"] == new_case_id
            assert (
                can_receive_event(
                    envelope,
                    user_id=str(m8_actor["user"].id),
                    role="investigating_officer",
                )
                is True
            )
        finally:
            pubsub.unsubscribe(LIVE_CHANNEL)
            pubsub.close()

    def test_cases_by_status_admin_aggregate_vs_branch_officer_scope(
        self, client, db_session, m8_actor
    ):
        # Branch 1 officer creates 2 cases; Branch 2 officer creates 1 case
        st = db_session.query(OrgUnit).filter(OrgUnit.level == "state").first()
        dt = db_session.query(OrgUnit).filter(OrgUnit.level == "district").first()
        br2 = db_session.query(OrgUnit).filter(OrgUnit.code == "M8BR2").first()
        if not br2:
            br2 = OrgUnit(
                level="branch",
                name="M8 Branch 2",
                code="M8BR2",
                parent_id=dt.id,
                state_id=st.id,
                district_id=dt.id,
            )
            db_session.add(br2)
            db_session.flush()

        if not db_session.query(User).filter(User.officer_id == "m8io2").first():
            db_session.add(
                User(
                    officer_id="m8io2",
                    full_name="M8 Officer Two",
                    email="m8io2@test.com",
                    password_hash=hash_password("Pass@2026!"),
                    role="investigating_officer",
                    branch_id=br2.id,
                    is_active=True,
                    must_change_password=False,
                )
            )
        db_session.commit()

        io1_h = {"Authorization": f"Bearer {m8_actor['token']}"}
        io2_h = {"Authorization": f"Bearer {_login(client, 'm8io2', 'Pass@2026!')}"}
        adm_h = {"Authorization": f"Bearer {_login(client, 'm8admin', 'AdminPass@2026!')}"}

        for i in (1, 2):
            r = client.post(
                "/api/cases",
                headers=io1_h,
                json={"title": f"Secret Branch1 Case {i}", "category": "fraud"},
            )
            assert r.status_code == 201

        r2 = client.post(
            "/api/cases",
            headers=io2_h,
            json={"title": "Secret Branch2 Case", "category": "theft"},
        )
        assert r2.status_code == 201

        # Administrator sees org-wide counts (3 total), strictly key/label/count only
        adm_res = client.get("/api/dashboard/widgets/cases_by_status", headers=adm_h)
        assert adm_res.status_code == 200
        adm_body = adm_res.json()
        assert adm_body["state"] == "ok"
        items = adm_body["data"]["items"]
        assert sum(it["count"] for it in items) == 3
        for it in items:
            assert set(it.keys()) == {"key", "label", "count"}
        raw_text = json.dumps(adm_body)
        assert "Secret Branch" not in raw_text
        assert "NGPS/" not in raw_text

        # Officer in Branch 2 sees only their own branch's 1 case
        io2_res = client.get("/api/dashboard/widgets/cases_by_status", headers=io2_h)
        assert io2_res.status_code == 200
        io2_body = io2_res.json()
        assert io2_body["state"] == "ok"
        assert sum(it["count"] for it in io2_body["data"]["items"]) == 1
