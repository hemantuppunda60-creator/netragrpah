"""Seed fake records + 1 evidence file inside netra_rehearsal and print store counts."""

from __future__ import annotations

import os
import sys
import time

from fastapi.testclient import TestClient

from app.config import get_settings
from app.core.seed import seed_reference_config
from app.core.setup_state import get_setup_token, is_setup_done
from app.db.models.audit import AuditLog
from app.db.models.cases import Case, Evidence
from app.db.models.registry import Person
from app.db.mongo import get_mongo_db
from app.db.session import SessionLocal
from app.main import create_app
from app.neo.client import get_neo4j_driver
from app.storage.minio_client import get_minio_client


def print_counts(label: str) -> dict[str, int]:
    with SessionLocal() as db:
        pg_counts = {
            "cases": db.query(Case).count(),
            "persons": db.query(Person).count(),
            "evidence": db.query(Evidence).count(),
            "audit_log": db.query(AuditLog).count(),
        }
    mdb = get_mongo_db()
    mongo_docs = sum(mdb[c].count_documents({}) for c in mdb.list_collection_names())

    settings = get_settings()
    mc = get_minio_client()
    minio_files = 0
    for b in (
        settings.MINIO_BUCKET_EVIDENCE,
        settings.MINIO_BUCKET_REPORTS,
        settings.MINIO_BUCKET_IMPORTS,
    ):
        resp = mc.list_objects_v2(Bucket=b)
        minio_files += len(resp.get("Contents", []))

    drv = get_neo4j_driver()
    with drv.session() as ns:
        neo4j_nodes = int(ns.run("MATCH (n) RETURN count(n) AS n").single()["n"])
        neo4j_accepted_links = int(
            ns.run(
                "MATCH ()-[l:LINK {verified: true, origin: 'prediction_accepted'}]->() "
                "RETURN count(l) AS n"
            ).single()["n"]
        )

    out = {
        "pg_cases": pg_counts["cases"],
        "pg_persons": pg_counts["persons"],
        "pg_evidence": pg_counts["evidence"],
        "pg_audit_log": pg_counts["audit_log"],
        "mongo_docs": mongo_docs,
        "minio_files": minio_files,
        "neo4j_nodes": neo4j_nodes,
        "neo4j_accepted_links": neo4j_accepted_links,
    }
    print(f"[{label}] {out}")
    return out


def main() -> None:
    if os.environ.get("REHEARSAL_MODE") != "1":
        print("Refusing: set REHEARSAL_MODE=1 inside netra_rehearsal.", file=sys.stderr)
        sys.exit(1)

    if len(sys.argv) > 1 and sys.argv[1] == "counts":
        print_counts(sys.argv[2] if len(sys.argv) > 2 else "COUNTS")
        return

    app = create_app()
    with SessionLocal() as db:
        seed_reference_config(db)
        done = is_setup_done(db)

    with TestClient(app) as client:
        if not done:
            r = client.post(
                "/api/setup/complete",
                json={
                    "setup_token": get_setup_token(),
                    "org_name": "Rehearsal Backup PD",
                    "officer_id": "bk_admin",
                    "full_name": "Backup Admin",
                    "email": "bkadmin@test.com",
                    "password": "AdminPass@2026!",
                },
            )
            assert r.status_code == 200, r.text

        tok_adm = client.post(
            "/api/auth/login",
            json={"officer_id": "bk_admin", "password": "AdminPass@2026!"},
        ).json()["access_token"]
        adm_h = {"Authorization": f"Bearer {tok_adm}"}

        st = client.post(
            "/api/org-units",
            headers=adm_h,
            json={"name": "Bk State", "code": "BKST", "level": "state"},
        ).json()
        dt = client.post(
            "/api/org-units",
            headers=adm_h,
            json={"name": "Bk Dist", "code": "BKDT", "level": "district", "parent_id": st["id"]},
        ).json()
        br = client.post(
            "/api/org-units",
            headers=adm_h,
            json={"name": "Bk Branch", "code": "BKBR", "level": "branch", "parent_id": dt["id"]},
        ).json()

        u_res = client.post(
            "/api/users",
            headers=adm_h,
            json={
                "officer_id": "bk_io",
                "full_name": "Backup Officer",
                "email": "bkio@test.com",
                "role": "investigating_officer",
                "branch_id": br["id"],
            },
        )
        assert u_res.status_code == 201, u_res.text
        tok_io = client.post(
            "/api/auth/login",
            json={"officer_id": "bk_io", "password": u_res.json()["temporary_password"]},
        ).json()["access_token"]
        io_h = {"Authorization": f"Bearer {tok_io}"}

        for idx in (1, 2):
            pr = client.post(
                "/api/persons",
                headers=io_h,
                json={
                    "full_name": f"Backup Person {idx}",
                    "identifiers": [{"kind": "phone", "value": f"900005550{idx}"}],
                },
            )
            assert pr.status_code == 201, pr.text

        cr = client.post(
            "/api/cases",
            headers=io_h,
            json={"title": "Backup Verification Case", "category": "fraud"},
        )
        assert cr.status_code == 201, cr.text
        cid = cr.json()["id"]

        csv_bytes = (
            b"caller,receiver,started_at,duration_seconds\n"
            b"+919000055501,+919000055502,2026-11-01T10:00:00Z,120\n"
            b"+919000055502,+919000055503,2026-11-01T10:15:00Z,45\n"
        )
        ev = client.post(
            f"/api/cases/{cid}/evidence",
            headers=io_h,
            files={"files": ("fake_cdr.csv", csv_bytes, "text/csv")},
            data={"kind": "cdr", "description": "Synthetic rehearsal CDR"},
        )
        assert ev.status_code in (201, 202), ev.text

        # Wait up to 30s for worker + change_processor to ingest & analyse
        for _ in range(30):
            c_get = client.get(f"/api/cases/{cid}", headers=io_h).json()
            if c_get.get("analysis_state") == "done":
                break
            time.sleep(1.0)

        # Create a pending prediction and accept it via API so Neo4j has a verified accepted link
        import uuid
        from app.db.models.analysis import LinkPrediction

        with SessionLocal() as db:
            lp = LinkPrediction(
                case_id=uuid.UUID(cid),
                src_key="+919000055501",
                dst_key="+919000055503",
                score=0.88,
                method="adamic_adar",
                state="pending",
            )
            db.add(lp)
            db.commit()
            lp_id = str(lp.id)

        ca_res = client.post(
            "/api/users",
            headers=adm_h,
            json={
                "officer_id": "bk_ca",
                "full_name": "Backup Analyst",
                "email": "bkca@test.com",
                "role": "crime_analyst",
                "branch_id": br["id"],
            },
        )
        assert ca_res.status_code == 201, ca_res.text
        tok_ca = client.post(
            "/api/auth/login",
            json={"officer_id": "bk_ca", "password": ca_res.json()["temporary_password"]},
        ).json()["access_token"]
        ca_h = {"Authorization": f"Bearer {tok_ca}"}

        acc = client.post(
            f"/api/predictions/{lp_id}/accept",
            headers=ca_h,
            json={"reason": "Verified during rehearsal"},
        )
        assert acc.status_code == 200, acc.text

    print_counts("BEFORE_BACKUP")


if __name__ == "__main__":
    main()
