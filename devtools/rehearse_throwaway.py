"""Rehearse section 20 demo flow twice against a throwaway rehearsal database."""

from __future__ import annotations

import os
import sys

from fastapi.testclient import TestClient

from app.core.demo_cleanup import check_demo_data_present, cleanup_demo_data
from app.core.seed import seed_reference_config
from app.core.setup_state import get_setup_token
from app.db.session import SessionLocal
from app.main import create_app


def _rehearse_once(run_num: int) -> None:
    app = create_app()
    with SessionLocal() as db:
        seed_reference_config(db)
        pre = check_demo_data_present(db)
        assert pre["clean"], f"Run {run_num}: DB not clean before setup: {pre}"

    with TestClient(app) as client:
        r_setup = client.post(
            "/api/setup/complete",
            json={
                "setup_token": get_setup_token(),
                "org_name": f"Rehearsal PD {run_num}",
                "officer_id": f"reh_admin_{run_num}",
                "full_name": "Rehearsal Admin",
                "email": f"reh{run_num}@test.com",
                "password": "AdminPass@2026!",
            },
        )
        assert r_setup.status_code == 200, r_setup.text

        tok_admin = client.post(
            "/api/auth/login",
            json={"officer_id": f"reh_admin_{run_num}", "password": "AdminPass@2026!"},
        ).json()["access_token"]
        adm_h = {"Authorization": f"Bearer {tok_admin}"}

        # Org tree
        st = client.post(
            "/api/org-units",
            headers=adm_h,
            json={"name": "Rehearsal State", "code": f"RST{run_num}", "level": "state"},
        ).json()
        dt = client.post(
            "/api/org-units",
            headers=adm_h,
            json={
                "name": "Rehearsal Dist",
                "code": f"RDT{run_num}",
                "level": "district",
                "parent_id": st["id"],
            },
        ).json()
        br = client.post(
            "/api/org-units",
            headers=adm_h,
            json={
                "name": "Rehearsal Branch",
                "code": f"RBR{run_num}",
                "level": "branch",
                "parent_id": dt["id"],
            },
        ).json()

        # Create officer
        u_res = client.post(
            "/api/users",
            headers=adm_h,
            json={
                "officer_id": "DEMO_IO",
                "full_name": "Demo Officer",
                "email": f"demo_io_{run_num}@test.com",
                "role": "investigating_officer",
                "branch_id": br["id"],
            },
        )
        assert u_res.status_code == 201, u_res.text
        temp_pw = u_res.json()["temporary_password"]

        tok_io = client.post(
            "/api/auth/login",
            json={"officer_id": "DEMO_IO", "password": temp_pw},
        ).json()["access_token"]
        io_h = {"Authorization": f"Bearer {tok_io}"}

        # Registry + Case + Summary + PDF + Chat + Audit verify
        p = client.post(
            "/api/persons",
            headers=io_h,
            json={
                "full_name": "Rehearsal Person",
                "identifiers": [{"kind": "phone", "value": "9000088776"}],
            },
        )
        assert p.status_code == 201, p.text

        c = client.post(
            "/api/cases",
            headers=io_h,
            json={"title": "Rehearsal Case", "category": "fraud"},
        )
        assert c.status_code == 201, c.text
        cid = c.json()["id"]

        s = client.post(f"/api/cases/{cid}/summary", headers=io_h, json={"mode": "auto"})
        assert s.status_code == 200 and s.json()["generated_with"] == "template"

        rep = client.post(f"/api/cases/{cid}/reports", headers=io_h, json={"mode": "auto"})
        assert rep.status_code == 201
        dl = client.get(f"/api/reports/{rep.json()['id']}/download", headers=io_h)
        assert dl.status_code == 200 and dl.content.startswith(b"%PDF-")

        av = client.get("/api/audit/verify", headers=adm_h)
        assert av.status_code == 200 and av.json()["ok"] is True

    with SessionLocal() as db:
        cleanup_demo_data(db, dry_run=False, actor="cli")
        assert check_demo_data_present(db)["clean"] is True

    print(f"Rehearsal run {run_num} PASSED")


if __name__ == "__main__":
    db_url = os.environ.get("DATABASE_URL", "")
    if os.environ.get("REHEARSAL_MODE") != "1" and "rehearsal" not in db_url:
        print(
            "Refusing to run: set REHEARSAL_MODE=1 inside the throwaway netra_rehearsal stack.",
            file=sys.stderr,
        )
        sys.exit(1)
    run_num = int(os.environ.get("REHEARSAL_RUN", "1"))
    _rehearse_once(run_num)
