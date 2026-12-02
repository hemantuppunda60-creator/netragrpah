"""M-6 tests: centrality, communities, stable IDs, attention ranking, link prediction, stale marking, and APIs."""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from app.core.security import hash_password
from app.core.seed import seed_reference_config
from app.core.setup_state import get_setup_token, is_setup_done
from app.db.models.cases import Case
from app.db.models.org import OrgUnit
from app.db.models.user import User
from app.neo.client import get_neo4j_driver
from app.pipeline.analytics.centrality import compute_centralities
from app.pipeline.analytics.communities import detect_communities
from app.pipeline.analytics.link_prediction import predict_links
from app.pipeline.analytics.ranking import compute_attention_ranking
from app.pipeline.analytics.subgraph import build_subgraph_from_data
from app.pipeline.tasks import run_analyse_case
from app.workers.change_processor import mark_cases_stale_for_settings
from tests.factories.graph_factories import make_bridge_two_communities, make_star_network


def _login(client, officer_id: str, password: str) -> str:
    r = client.post("/api/auth/login", json={"officer_id": officer_id, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture()
def m6_actor(client, db_session) -> dict[str, Any]:
    seed_reference_config(db_session)
    if not is_setup_done(db_session):
        token = get_setup_token()
        client.post(
            "/api/setup/complete",
            json={
                "setup_token": token,
                "org_name": "M6 PD",
                "full_name": "M6 Admin",
                "officer_id": "m6admin",
                "email": "m6admin@test.com",
                "password": "AdminPass@2026!",
                "timezone": "Asia/Kolkata",
            },
        )
    br = db_session.query(OrgUnit).filter(OrgUnit.level == "branch").first()
    if not br:
        st = OrgUnit(level="state", name="M6 State", code="M6ST")
        db_session.add(st)
        db_session.flush()
        dt = OrgUnit(
            level="district", name="M6 District", code="M6DT", parent_id=st.id, state_id=st.id
        )
        db_session.add(dt)
        db_session.flush()
        br = OrgUnit(
            level="branch",
            name="M6 Branch",
            code="M6BR",
            parent_id=dt.id,
            state_id=st.id,
            district_id=dt.id,
        )
        db_session.add(br)
        db_session.flush()

    u = db_session.query(User).filter(User.officer_id == "m6analyst").first()
    if not u:
        u = User(
            officer_id="m6analyst",
            full_name="M6 Analyst",
            email="m6analyst@test.com",
            password_hash=hash_password("Pass@2026!"),
            role="crime_analyst",
            branch_id=br.id,
            is_active=True,
            must_change_password=False,
        )
        db_session.add(u)
        db_session.flush()

    io = db_session.query(User).filter(User.officer_id == "m6io").first()
    if not io:
        io = User(
            officer_id="m6io",
            full_name="M6 IO",
            email="m6io@test.com",
            password_hash=hash_password("Pass@2026!"),
            role="investigating_officer",
            branch_id=br.id,
            is_active=True,
            must_change_password=False,
        )
        db_session.add(io)
    db_session.commit()
    return {
        "user": u,
        "branch": br,
        "token": _login(client, "m6analyst", "Pass@2026!"),
        "io_token": _login(client, "m6io", "Pass@2026!"),
    }


class TestAlgorithmFactories:
    def test_star_network_and_weight_change_ranking(self):
        nodes, edges, expected = make_star_network()
        sub = build_subgraph_from_data(nodes, edges)
        assert sub["enough_data"] is True
        cents = compute_centralities(sub["G"])
        comms = detect_communities(sub["G"], bt_n={k: v["bt_n"] for k, v in cents.items()})
        ranked = compute_attention_ranking(
            sub["G"],
            node_meta=sub["node_meta"],
            centralities=cents,
            communities=comms["communities"],
            other_case_counts={},
            open_flag_counts={},
        )
        assert ranked[0]["key"] == expected["top_attention"]
        assert all(len(r["reasons"]) >= 1 for r in ranked)

        # Changing weights changes attention score
        ranked_pr = compute_attention_ranking(
            sub["G"],
            node_meta=sub["node_meta"],
            centralities=cents,
            communities=comms["communities"],
            other_case_counts={"+919000000001": 5},
            open_flag_counts={},
            weights=(0.05, 0.05, 0.90, 0.0),
        )
        assert ranked_pr[0]["key"] == "+919000000001"

    def test_bridge_communities_stability_and_link_prediction(self):
        nodes, edges, expected = make_bridge_two_communities()
        sub = build_subgraph_from_data(nodes, edges)
        cents = compute_centralities(sub["G"])
        bt_n = {k: v["bt_n"] for k, v in cents.items()}
        assert bt_n[expected["bridge_key"]] >= 0.6

        c1 = detect_communities(sub["G"], bt_n=bt_n, has_prev_run=False)
        assert len(c1["groups"]) >= expected["min_communities"]
        assert any(
            f["kind"] == "bridge" and f["subject_key"] == expected["bridge_key"]
            for f in c1["flags"]
        )

        # Stability: swap community ids artificially in prev_communities -> reused via Jaccard >= 0.5
        remapped_prev = {k: (cid + 10 if cid >= 0 else -1) for k, cid in c1["communities"].items()}
        c2 = detect_communities(
            sub["G"], prev_communities=remapped_prev, bt_n=bt_n, has_prev_run=True
        )
        assert set(c2["communities"].values()) == set(remapped_prev.values())

        # Link prediction: P-A1 and P-B1 share only 1 neighbour (P-BRIDGE), whereas
        # adding a second common neighbour between P-A1 and P-B1 produces a prediction
        edges_pred = list(edges) + [
            {"source": "P-A2", "target": "P-B1", "rel_type": "called", "weight": 1}
        ]
        sub_p = build_subgraph_from_data(nodes, edges_pred)
        preds = predict_links(sub_p["G"], node_meta=sub_p["node_meta"], min_score=0.1, top_n=10)
        assert any({p["src_key"], p["dst_key"]} == {"P-A1", "P-B1"} for p in preds)


class TestM6IntegrationAndStale:
    def test_analysis_run_insights_predictions_and_stale_marking(
        self, client, db_session, m6_actor
    ):
        r = client.post(
            "/api/cases",
            headers={"Authorization": f"Bearer {m6_actor['io_token']}"},
            json={"title": "M6 Analysis Case", "category": "fraud", "mo_tags": ["phishing"]},
        )
        assert r.status_code == 201
        cid = r.json()["id"]

        # Seed a Neo4j subgraph for this case (two clusters + bridge + common neighbours for prediction)
        nodes, edges, _ = make_bridge_two_communities()
        edges = list(edges) + [
            {"source": "P-A2", "target": "P-B1", "rel_type": "called", "weight": 2}
        ]
        with get_neo4j_driver().session() as session:
            session.run(
                "MERGE (c:Case {case_id: $cid}) SET c.branch_id = $bid, c.sharing_level = 'branch', c.status = 'open', c.code = 'NGPS/2026/M6'",
                cid=cid,
                bid=str(m6_actor["branch"].id),
            )
            for n in nodes:
                lbl = n["type"]
                session.run(
                    f"MERGE (e:{lbl} {{key: $k}}) ON CREATE SET e.name = $name, e.created_at = datetime() "
                    "WITH e MATCH (c:Case {case_id: $cid}) "
                    "MERGE (c)-[i:INCLUDES]->(e) ON CREATE SET i.mentions = $m, i.evidence_ids = [], i.community = -1",
                    k=n["key"],
                    name=n["name"],
                    cid=cid,
                    m=n["mentions"],
                )
            for e in edges:
                session.run(
                    "MATCH (a {key: $s}), (b {key: $t}) "
                    "MERGE (a)-[l:LINK {case_id: $cid, rel_type: $rt, pair: $pair}]->(b) "
                    "ON CREATE SET l.id = $lid, l.verified = true, l.weight = $w",
                    s=e["source"],
                    t=e["target"],
                    cid=cid,
                    rt=e["rel_type"],
                    pair=f"{e['source']}->{e['target']}",
                    lid=str(uuid.uuid4()),
                    w=e["weight"],
                )

        ares = run_analyse_case(db_session, cid, mode="full", trigger="manual")
        assert ares["status"] == "done"

        # Communities, Attention, Predictions, Flags endpoints
        comms = client.get(
            f"/api/cases/{cid}/communities",
            headers={"Authorization": f"Bearer {m6_actor['token']}"},
        )
        assert comms.status_code == 200 and len(comms.json()) >= 2

        att = client.get(
            f"/api/cases/{cid}/attention",
            headers={"Authorization": f"Bearer {m6_actor['token']}"},
        )
        assert att.status_code == 200 and len(att.json()) >= 5
        assert all(item["reasons"] for item in att.json())

        preds = client.get(
            f"/api/cases/{cid}/predictions",
            headers={"Authorization": f"Bearer {m6_actor['token']}"},
        )
        assert preds.status_code == 200
        pred_items = preds.json()
        assert len(pred_items) >= 1
        assert all(p["label"] == "Predicted, unverified" for p in pred_items)

        # Graph with verified=all returns predicted edges with verified=False
        g_all = client.get(
            f"/api/cases/{cid}/graph?verified=all",
            headers={"Authorization": f"Bearer {m6_actor['token']}"},
        ).json()
        assert any(e["predicted"] is True and e["verified"] is False for e in g_all["edges"])

        # Reject a prediction and verify it stays excluded on rerun
        first_pred = pred_items[0]
        rej = client.post(
            f"/api/predictions/{first_pred['id']}/reject",
            headers={"Authorization": f"Bearer {m6_actor['token']}"},
            json={"note": "Not related"},
        )
        assert rej.status_code == 200 and rej.json()["state"] == "rejected"

        run_analyse_case(db_session, cid, mode="full", trigger="manual")
        preds_after = client.get(
            f"/api/cases/{cid}/predictions?state=pending",
            headers={"Authorization": f"Bearer {m6_actor['token']}"},
        ).json()
        assert all(
            {p["src"]["key"], p["dst"]["key"]}
            != {first_pred["src"]["key"], first_pred["dst"]["key"]}
            for p in preds_after
        )

        # Stale marking when ranking setting changes
        marked = mark_cases_stale_for_settings(
            db_session, ["ranking.weight_pagerank"], queue_runs=False
        )
        assert marked >= 1
        case_row = db_session.get(Case, uuid.UUID(cid))
        db_session.refresh(case_row)
        assert case_row.analysis_state == "stale"
