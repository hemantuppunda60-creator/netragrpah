"""M-5 tests: extraction (R1–R8), resolution rules, Neo4j loader idempotency, graph API & scoping."""

from __future__ import annotations

from typing import Any

import pytest

from app.core.normalise import next_person_code, normalise_identifier, normalise_name
from app.core.security import hash_password
from app.core.seed import seed_reference_config
from app.core.setup_state import get_setup_token, is_setup_done
from app.db.models.org import OrgUnit
from app.db.models.registry import Identifier, Person
from app.db.models.user import User
from app.neo.client import get_neo4j_driver
from app.pipeline.extract import extract_entities, extract_relations
from app.pipeline.resolve import resolve_entities
from app.pipeline.tasks import run_analyse_case, run_ingest_evidence


def _login(client, officer_id: str, password: str) -> str:
    r = client.post("/api/auth/login", json={"officer_id": officer_id, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture()
def m5_actors(client, db_session) -> dict[str, Any]:
    seed_reference_config(db_session)
    if not is_setup_done(db_session):
        token = get_setup_token()
        client.post(
            "/api/setup/complete",
            json={
                "setup_token": token,
                "org_name": "M5 PD",
                "full_name": "M5 Admin",
                "officer_id": "m5admin",
                "email": "m5admin@test.com",
                "password": "AdminPass@2026!",
                "timezone": "Asia/Kolkata",
            },
        )

    state = db_session.query(OrgUnit).filter(OrgUnit.code == "M5ST").first()
    if not state:
        state = OrgUnit(level="state", name="M5 State", code="M5ST")
        db_session.add(state)
        db_session.flush()
        state.state_id = state.id

    dist = db_session.query(OrgUnit).filter(OrgUnit.code == "M5D1").first()
    if not dist:
        dist = OrgUnit(
            level="district",
            parent_id=state.id,
            name="M5 District",
            code="M5D1",
            state_id=state.id,
        )
        db_session.add(dist)
        db_session.flush()
        dist.district_id = dist.id

    br_a = db_session.query(OrgUnit).filter(OrgUnit.code == "M5BRA").first()
    if not br_a:
        br_a = OrgUnit(
            level="branch",
            parent_id=dist.id,
            name="M5 Branch A",
            code="M5BRA",
            district_id=dist.id,
            state_id=state.id,
        )
        db_session.add(br_a)
        db_session.flush()

    br_b = db_session.query(OrgUnit).filter(OrgUnit.code == "M5BRB").first()
    if not br_b:
        br_b = OrgUnit(
            level="branch",
            parent_id=dist.id,
            name="M5 Branch B",
            code="M5BRB",
            district_id=dist.id,
            state_id=state.id,
        )
        db_session.add(br_b)
        db_session.flush()

    def _ensure_user(oid: str, role: str, branch: OrgUnit) -> User:
        u = db_session.query(User).filter(User.officer_id == oid).first()
        if not u:
            u = User(
                officer_id=oid,
                full_name=f"User {oid}",
                email=f"{oid}@test.com",
                password_hash=hash_password("Pass@2026!"),
                role=role,
                branch_id=branch.id,
                is_active=True,
                must_change_password=False,
            )
            db_session.add(u)
            db_session.flush()
        return u

    inv_a = _ensure_user("m5inva", "investigating_officer", br_a)
    inv_b = _ensure_user("m5invb", "investigating_officer", br_b)

    # Create a registry person with a known phone for resolution tests
    p = db_session.query(Person).filter(Person.normalized_name == "vikram patel").first()
    if not p:
        p = Person(
            person_code=next_person_code(db_session),
            full_name="Vikram Patel",
            normalized_name=normalise_name("Vikram Patel"),
            status="suspect",
            status_reason="Named in test fixture",
            source_branch_id=br_a.id,
            created_by=inv_a.id,
        )
        db_session.add(p)
        db_session.flush()
        db_session.add(
            Identifier(
                person_id=p.id,
                kind="phone",
                raw_value="+919876543210",
                normalized_value=normalise_identifier("phone", "9876543210"),
                source="registry",
                created_by=inv_a.id,
            )
        )

    # Create a second registry person WITHOUT matching identifier (name-only must stay unresolved)
    p2 = db_session.query(Person).filter(Person.normalized_name == "rohan mehta").first()
    if not p2:
        p2 = Person(
            person_code=next_person_code(db_session),
            full_name="Rohan Mehta",
            normalized_name=normalise_name("Rohan Mehta"),
            status="recorded",
            source_branch_id=br_a.id,
            created_by=inv_a.id,
        )
        db_session.add(p2)

    db_session.commit()
    return {
        "inv_a": inv_a,
        "inv_b": inv_b,
        "vikram": p,
        "rohan": p2,
        "inv_a_token": _login(client, "m5inva", "Pass@2026!"),
        "inv_b_token": _login(client, "m5invb", "Pass@2026!"),
    }


class TestExtractionAndResolution:
    def test_extraction_rules_r1_to_r6_and_resolution_rules(self, client, db_session, m5_actors):
        r = client.post(
            "/api/cases",
            headers={"Authorization": f"Bearer {m5_actors['inv_a_token']}"},
            json={"title": "M5 Extraction Case"},
        )
        assert r.status_code == 201
        cid = r.json()["id"]

        complaint_text = (
            "Accused Vikram Patel mobile 9876543210 called 9811122233. "
            "Suspect Rohan Mehta drove vehicle KA01AB1234 with brother Suresh Mehta. "
            "Suresh Mehta transferred Rs. 50000 to ramesh@okaxis."
        )
        pages = [{"page": 1, "text": complaint_text}]
        ents = extract_entities(
            db_session, case_id=db_session.get(Person, m5_actors["vikram"].id).id, pages=pages
        )
        # Re-run with actual case UUID
        import uuid

        case_uuid = uuid.UUID(cid)
        ents = extract_entities(db_session, case_id=case_uuid, pages=pages)
        rels = extract_relations(db_session, pages=pages, entities=ents)
        resolved_ents, reg_links = resolve_entities(
            db_session, case_id=case_uuid, entities=ents, relations=rels
        )
        db_session.commit()

        # Phone & Vehicle extracted
        types = {e["type"] for e in resolved_ents}
        assert "Phone" in types
        assert "Vehicle" in types
        assert "Person" in types

        # Vikram Patel matched by phone -> auto-linked to registry person_code
        vikram_ents = [
            e for e in resolved_ents if e["type"] == "Person" and "vikram" in e["normalized"]
        ]
        assert vikram_ents and vikram_ents[0]["resolution_status"] == "resolved"
        assert vikram_ents[0]["graph_key"] == m5_actors["vikram"].person_code

        # Rohan Mehta has NO shared identifier -> MUST NOT auto-link on name alone
        rohan_ents = [
            e for e in resolved_ents if e["type"] == "Person" and "rohan" in e["normalized"]
        ]
        assert rohan_ents and rohan_ents[0]["resolution_status"] == "unresolved"
        assert rohan_ents[0]["graph_key"].startswith(f"U:{cid}:")
        assert any(
            sg["person_code"] == m5_actors["rohan"].person_code
            for sg in rohan_ents[0]["suggestions"]
        )

        # Relations R1 (called), R3 (uses/owns), R4 (family) present
        predicates = {rl["predicate"] for rl in rels}
        assert "called" in predicates
        assert "uses" in predicates or "owns" in predicates
        assert "family" in predicates


class TestGraphLoaderAndEndpoints:
    def test_ingest_loads_neo4j_idempotently_and_resolve_rekeys(
        self, client, db_session, m5_actors
    ):
        r = client.post(
            "/api/cases",
            headers={"Authorization": f"Bearer {m5_actors['inv_a_token']}"},
            json={"title": "M5 Graph Case", "sharing_level": "branch"},
        )
        cid = r.json()["id"]

        txt = (
            b"Accused Vikram Patel mobile 9876543210 called 9811122233. "
            b"Suspect Rohan Mehta used vehicle KA01AB1234."
        )
        up = client.post(
            f"/api/cases/{cid}/evidence",
            headers={"Authorization": f"Bearer {m5_actors['inv_a_token']}"},
            data={"doc_type": "complaint"},
            files=[("files", ("complaint.txt", txt, "text/plain"))],
        )
        assert up.status_code == 202
        ev_id = up.json()["items"][0]["id"]

        res = run_ingest_evidence(db_session, ev_id)
        assert res["status"] == "done"

        # Run analysis skeleton
        ares = run_analyse_case(db_session, cid, mode="full", trigger="evidence")
        assert ares["status"] == "done"
        assert ares["graph_version"] >= 1

        # Re-run ingest on the same evidence -> Neo4j must remain idempotent (no duplicate edges)
        with get_neo4j_driver().session() as session:
            before_cnt = session.run(
                "MATCH ()-[l:LINK {case_id: $cid}]->() RETURN count(l) AS c", cid=cid
            ).single()["c"]

        # Reprocess endpoint resets to pending, then run_ingest_evidence
        client.post(
            f"/api/evidence/{ev_id}/reprocess",
            headers={"Authorization": f"Bearer {m5_actors['inv_a_token']}"},
        )
        run_ingest_evidence(db_session, ev_id)

        with get_neo4j_driver().session() as session:
            after_cnt = session.run(
                "MATCH ()-[l:LINK {case_id: $cid}]->() RETURN count(l) AS c", cid=cid
            ).single()["c"]
        assert after_cnt == before_cnt

        # Graph endpoint returns nodes & edges; Branch B gets 404
        g_ok = client.get(
            f"/api/cases/{cid}/graph",
            headers={"Authorization": f"Bearer {m5_actors['inv_a_token']}"},
        )
        assert g_ok.status_code == 200
        g_data = g_ok.json()
        assert len(g_data["nodes"]) >= 3
        assert len(g_data["edges"]) >= 1

        g_forb = client.get(
            f"/api/cases/{cid}/graph",
            headers={"Authorization": f"Bearer {m5_actors['inv_b_token']}"},
        )
        assert g_forb.status_code == 404

        # Dossier endpoint for Vikram's node
        dos = client.get(
            f"/api/cases/{cid}/graph/nodes/{m5_actors['vikram'].person_code}",
            headers={"Authorization": f"Bearer {m5_actors['inv_a_token']}"},
        )
        assert dos.status_code == 200
        assert dos.json()["person"]["person_code"] == m5_actors["vikram"].person_code

        # Extraction endpoint returns entities & relations
        ext = client.get(
            f"/api/evidence/{ev_id}/extraction",
            headers={"Authorization": f"Bearer {m5_actors['inv_a_token']}"},
        )
        assert ext.status_code == 200
        assert len(ext.json()["entities"]) >= 3

        # Unresolved people endpoint lists Rohan Mehta, then resolve re-keys graph
        unres = client.get(
            f"/api/cases/{cid}/people/unresolved",
            headers={"Authorization": f"Bearer {m5_actors['inv_a_token']}"},
        )
        assert unres.status_code == 200
        rohan_unres = [u for u in unres.json()["items"] if "rohan" in u["unresolved_key"]]
        assert rohan_unres

        r_res = client.post(
            f"/api/cases/{cid}/people/resolve",
            headers={"Authorization": f"Bearer {m5_actors['inv_a_token']}"},
            json={
                "unresolved_key": rohan_unres[0]["unresolved_key"],
                "action": "link",
                "person_id": str(m5_actors["rohan"].id),
                "role": "suspect",
            },
        )
        assert r_res.status_code == 200
        assert r_res.json()["person_code"] == m5_actors["rohan"].person_code

        # Graph now contains Rohan's registry person_code instead of U:...
        g_after = client.get(
            f"/api/cases/{cid}/graph",
            headers={"Authorization": f"Bearer {m5_actors['inv_a_token']}"},
        ).json()
        keys_after = {n["key"] for n in g_after["nodes"]}
        assert m5_actors["rohan"].person_code in keys_after
        assert rohan_unres[0]["unresolved_key"] not in keys_after
