"""M-4 tests: parsers (PDF, scanned PDF OCR, DOCX, XLSX, CSV, image), failure isolation, scoping, and soft delete."""

from __future__ import annotations

import io
import uuid
from pathlib import Path
from typing import Any

import fitz
import pandas as pd
import pytest
from docx import Document
from PIL import Image
from sqlalchemy import text

from app.core.security import hash_password
from app.core.seed import seed_reference_config
from app.core.setup_state import get_setup_token, is_setup_done
from app.db.models.cases import CallRecord, Evidence
from app.db.models.org import OrgUnit
from app.db.models.user import User
from app.pipeline.cleaning import (
    digits,
    normalize_name,
    normalize_text,
    parse_amount,
    phone_e164,
    upi_vpa,
    vehicle_plate,
)
from app.pipeline.parsers import parse_evidence_file
from app.pipeline.tasks import run_ingest_evidence


def _login(client, officer_id: str, password: str) -> str:
    r = client.post("/api/auth/login", json={"officer_id": officer_id, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture()
def m4_actors(client, db_session) -> dict[str, Any]:
    seed_reference_config(db_session)
    if not is_setup_done(db_session):
        token = get_setup_token()
        client.post(
            "/api/setup/complete",
            json={
                "setup_token": token,
                "org_name": "M4 PD",
                "full_name": "M4 Admin",
                "officer_id": "m4admin",
                "email": "m4admin@test.com",
                "password": "AdminPass@2026!",
                "timezone": "Asia/Kolkata",
            },
        )

    state = db_session.query(OrgUnit).filter(OrgUnit.code == "M4ST").first()
    if not state:
        state = OrgUnit(level="state", name="M4 State", code="M4ST")
        db_session.add(state)
        db_session.flush()
        state.state_id = state.id

    dist = db_session.query(OrgUnit).filter(OrgUnit.code == "M4D1").first()
    if not dist:
        dist = OrgUnit(
            level="district",
            parent_id=state.id,
            name="M4 District",
            code="M4D1",
            state_id=state.id,
        )
        db_session.add(dist)
        db_session.flush()
        dist.district_id = dist.id

    br_a = db_session.query(OrgUnit).filter(OrgUnit.code == "M4BRA").first()
    if not br_a:
        br_a = OrgUnit(
            level="branch",
            parent_id=dist.id,
            name="Branch A",
            code="M4BRA",
            district_id=dist.id,
            state_id=state.id,
        )
        db_session.add(br_a)
        db_session.flush()

    br_b = db_session.query(OrgUnit).filter(OrgUnit.code == "M4BRB").first()
    if not br_b:
        br_b = OrgUnit(
            level="branch",
            parent_id=dist.id,
            name="Branch B",
            code="M4BRB",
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

    inv_a = _ensure_user("m4inva", "investigating_officer", br_a)
    op_a = _ensure_user("m4opa", "investigating_officer", br_a)
    op_b = _ensure_user("m4opb", "investigating_officer", br_b)
    db_session.commit()

    return {
        "br_a": br_a,
        "br_b": br_b,
        "inv_a": inv_a,
        "op_a": op_a,
        "op_b": op_b,
        "inv_a_token": _login(client, "m4inva", "Pass@2026!"),
        "op_a_token": _login(client, "m4opa", "Pass@2026!"),
        "op_b_token": _login(client, "m4opb", "Pass@2026!"),
    }


def _render_text_png_bytes(text_line: str) -> bytes:
    src = fitz.open()
    page = src.new_page(width=600, height=200)
    page.insert_text((40, 100), text_line, fontsize=24)
    pix = page.get_pixmap(dpi=200)
    png = pix.tobytes("png")
    src.close()
    return png


class TestCleaningAndParsers:
    def test_cleaning_helpers(self):
        assert normalize_text("inves-\ntigation\u00a0  unit") == "investigation unit"
        assert phone_e164("09876543210") == "+919876543210"
        assert phone_e164("98765-43210") == "+919876543210"
        assert phone_e164("123") is None
        assert vehicle_plate("ka-01 ab 1234") == "KA01AB1234"
        assert vehicle_plate("22BH1234AA") == "22BH1234AA"
        assert digits("Acct: 1234-5678-9012") == "123456789012"
        assert upi_vpa("Ramesh.Kumar@OKAXIS") == "ramesh.kumar@okaxis"
        assert parse_amount("Rs. 1,25,000.50") == parse_amount("125000.50")
        assert (
            normalize_name(
                "Shri Mohd. Ravi",
                honorifics={"shri"},
                name_variants={"mohd": "mohammed"},
            )
            == "mohammed ravi"
        )

    def test_parsers_pdf_text_and_scanned_ocr(self, tmp_path: Path):
        # 1) Native text PDF
        pdf_path = tmp_path / "native.pdf"
        doc = fitz.open()
        p = doc.new_page()
        p.insert_text(
            (50, 80),
            "First Information Report: Accused Vikram Patel met at MG Road.",
            fontsize=14,
        )
        doc.save(str(pdf_path))
        doc.close()

        res = parse_evidence_file(pdf_path, filename="native.pdf", doc_type="complaint")
        assert len(res["pages"]) == 1
        assert res["pages"][0]["ocr"] is False
        assert "Vikram Patel" in res["pages"][0]["text"]

        # 2) Scanned PDF (image-only page -> OCR fallback)
        png_bytes = _render_text_png_bytes("Suspect Arjun Rao called 9876543210")
        scan_path = tmp_path / "scanned.pdf"
        sdoc = fitz.open()
        sp = sdoc.new_page(width=600, height=200)
        sp.insert_image(sp.rect, stream=png_bytes)
        sdoc.save(str(scan_path))
        sdoc.close()

        sres = parse_evidence_file(
            scan_path, filename="scanned.pdf", doc_type="complaint", ocr_enabled=True
        )
        assert sres["pages"][0]["ocr"] is True
        assert "9876543210" in sres["pages"][0]["text"]

    def test_parsers_docx_xlsx_csv_and_image_exif(self, tmp_path: Path):
        # DOCX
        docx_path = tmp_path / "stmt.docx"
        d = Document()
        d.add_paragraph("Witness statement recorded at station.")
        tbl = d.add_table(rows=2, cols=2)
        tbl.cell(0, 0).text = "Name"
        tbl.cell(0, 1).text = "Phone"
        tbl.cell(1, 0).text = "Karan"
        tbl.cell(1, 1).text = "9811122233"
        d.save(str(docx_path))

        dres = parse_evidence_file(docx_path, filename="stmt.docx", doc_type="statement")
        assert "Witness statement" in dres["pages"][0]["text"]
        assert "Karan | 9811122233" in dres["pages"][0]["text"]
        assert len(dres["tables"]) == 1

        # XLSX call_records
        xlsx_path = tmp_path / "cdr.xlsx"
        df = pd.DataFrame(
            [
                {
                    "Caller": "9876543210",
                    "Receiver": "9876500001",
                    "CallTime": "01/05/2026 14:30:00",
                    "Duration": "45",
                }
            ]
        )
        df.to_excel(xlsx_path, index=False)
        xres = parse_evidence_file(xlsx_path, filename="cdr.xlsx", doc_type="call_records")
        assert len(xres["call_records"]) == 1
        assert xres["call_records"][0]["caller"] == "+919876543210"

        # CSV bank_statement (single-account with credit/debit)
        csv_path = tmp_path / "bank.csv"
        csv_path.write_text(
            "Statement for Account 123456789012\n"
            "Date,Counterparty,Debit,Credit,Reference\n"
            "02/05/2026,998877665544,5000.00,,UTR001\n",
            encoding="utf-8",
        )
        cres = parse_evidence_file(csv_path, filename="bank.csv", doc_type="bank_statement")
        assert len(cres["transactions"]) == 1
        assert cres["transactions"][0]["from_account"] == "123456789012"
        assert cres["transactions"][0]["to_account"] == "998877665544"

        # PNG image with EXIF GPS
        png_bytes = _render_text_png_bytes("Plate KA01AB1234")
        img = Image.open(io.BytesIO(png_bytes))
        exif = img.getexif()
        exif[0x8825] = {
            1: "N",
            2: (12.0, 58.0, 17.76),
            3: "E",
            4: (77.0, 35.0, 40.56),
        }
        img_path = tmp_path / "sighting.png"
        img.save(img_path, exif=exif)
        ires = parse_evidence_file(img_path, filename="sighting.png", doc_type="image")
        assert len(ires["location_events"]) == 1
        assert ires["location_events"][0]["kind"] == "sighting"
        assert abs(ires["location_events"][0]["lat"] - 12.9716) < 0.01

    def test_unrecognised_columns_falls_back_gracefully(self, tmp_path: Path):
        bad_csv = tmp_path / "unknown.csv"
        bad_csv.write_text("foo,bar,baz\n1,2,3\n", encoding="utf-8")
        res = parse_evidence_file(bad_csv, filename="unknown.csv", doc_type="other")
        assert isinstance(res, dict)
        assert res.get("target") == "generic_table"


class TestCaseScopingEvidenceAndIngest:
    def test_branch_scope_and_sharing(self, client, m4_actors):
        # Investigator in Branch A creates a branch-scoped case
        r = client.post(
            "/api/cases",
            headers={"Authorization": f"Bearer {m4_actors['inv_a_token']}"},
            json={"title": "Branch A Case", "sharing_level": "branch"},
        )
        assert r.status_code == 201, r.text
        case_data = r.json()
        cid = case_data["id"]

        # Operator in Branch A can see it
        ra = client.get(
            f"/api/cases/{cid}",
            headers={"Authorization": f"Bearer {m4_actors['op_a_token']}"},
        )
        assert ra.status_code == 200

        # Operator in Branch B CANNOT see it (403) and list excludes it
        rb = client.get(
            f"/api/cases/{cid}",
            headers={"Authorization": f"Bearer {m4_actors['op_b_token']}"},
        )
        assert rb.status_code == 403
        rlist = client.get(
            "/api/cases",
            headers={"Authorization": f"Bearer {m4_actors['op_b_token']}"},
        )
        assert all(c["id"] != cid for c in rlist.json()["items"])

        # Share at district level -> Operator in Branch B (same district) can now view read-only
        rshare = client.post(
            f"/api/cases/{cid}/sharing",
            headers={"Authorization": f"Bearer {m4_actors['inv_a_token']}"},
            json={"sharing_level": "district"},
        )
        assert rshare.status_code == 200
        rb2 = client.get(
            f"/api/cases/{cid}",
            headers={"Authorization": f"Bearer {m4_actors['op_b_token']}"},
        )
        assert rb2.status_code == 200
        assert rb2.json()["can_edit"] is False

    def test_evidence_upload_ingest_failure_isolation_and_soft_delete(
        self, client, db_session, m4_actors
    ):
        r = client.post(
            "/api/cases",
            headers={"Authorization": f"Bearer {m4_actors['inv_a_token']}"},
            json={"title": "Ingest Isolation Case"},
        )
        cid = r.json()["id"]

        # 1) Valid CSV call_records + corrupt PDF uploaded
        good_csv = b"caller,receiver,started_at\n9876543210,9876500001,2026-05-01T10:00:00Z\n"
        bad_pdf = b"%PDF-1.4\n%%corrupt-binary-garbage"

        up = client.post(
            f"/api/cases/{cid}/evidence",
            headers={"Authorization": f"Bearer {m4_actors['inv_a_token']}"},
            data={"doc_type": "call_records"},
            files=[("files", ("calls.csv", good_csv, "text/csv"))],
        )
        assert up.status_code == 202, up.text
        good_ev_id = up.json()["items"][0]["id"]

        up_bad = client.post(
            f"/api/cases/{cid}/evidence",
            headers={"Authorization": f"Bearer {m4_actors['inv_a_token']}"},
            data={"doc_type": "complaint"},
            files=[("files", ("broken.pdf", bad_pdf, "application/pdf"))],
        )
        assert up_bad.status_code == 202, up_bad.text
        bad_ev_id = up_bad.json()["items"][0]["id"]

        # Run ingestion synchronously for both
        res_good = run_ingest_evidence(db_session, good_ev_id)
        assert res_good["status"] == "done"
        assert (
            db_session.query(CallRecord)
            .filter(CallRecord.evidence_id == uuid.UUID(good_ev_id))
            .count()
            == 1
        )

        res_bad = run_ingest_evidence(db_session, bad_ev_id)
        assert res_bad["status"] == "failed"
        assert res_bad["retryable"] is False
        bad_ev = db_session.get(Evidence, uuid.UUID(bad_ev_id))
        assert bad_ev is not None and bad_ev.ingest_status == "failed" and bad_ev.ingest_error

        # 2) Duplicate SHA-256 in the same case is skipped
        up_dup = client.post(
            f"/api/cases/{cid}/evidence",
            headers={"Authorization": f"Bearer {m4_actors['inv_a_token']}"},
            data={"doc_type": "call_records"},
            files=[("files", ("calls_copy.csv", good_csv, "text/csv"))],
        )
        dup_ev_id = up_dup.json()["items"][0]["id"]
        res_dup = run_ingest_evidence(db_session, dup_ev_id)
        assert res_dup["status"] == "skipped"

        # 3) Download is audited & soft delete removes from listing and audits
        dl = client.get(
            f"/api/evidence/{good_ev_id}/download",
            headers={"Authorization": f"Bearer {m4_actors['inv_a_token']}"},
        )
        assert dl.status_code == 200

        dele = client.delete(
            f"/api/evidence/{good_ev_id}",
            headers={"Authorization": f"Bearer {m4_actors['inv_a_token']}"},
        )
        assert dele.status_code == 200

        lst = client.get(
            f"/api/cases/{cid}/evidence",
            headers={"Authorization": f"Bearer {m4_actors['inv_a_token']}"},
        )
        assert all(e["id"] != good_ev_id for e in lst.json()["items"])

        audit_actions = [
            row[0]
            for row in db_session.execute(
                text(
                    "SELECT action FROM audit_log WHERE object_type = 'evidence' AND object_id = :eid"
                ),
                {"eid": good_ev_id},
            ).fetchall()
        ]
        assert "evidence.upload" in audit_actions
        assert "evidence.download" in audit_actions
        assert "evidence.delete" in audit_actions
