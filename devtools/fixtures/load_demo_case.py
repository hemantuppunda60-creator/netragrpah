"""Generate synthetic demo fixtures, load into a demo case via API, and run analysis.

DEVELOPMENT ONLY (spec §15.5): refuses to run unless APP_ENV=development.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from gen_cdr import generate_cdr_csv
from gen_complaint_pdf import generate_complaint_pdf
from gen_persons_csv import generate_persons_csv
from gen_transactions import generate_transactions_csv


def _http_json(
    url: str,
    *,
    method: str = "GET",
    token: str | None = None,
    body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    headers: dict[str, str] = {}
    data: bytes | None = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} {url} -> {exc.code}: {detail}") from exc


def _http_multipart(
    url: str,
    *,
    token: str,
    fields: dict[str, str],
    file_field: str,
    filename: str,
    file_bytes: bytes,
    content_type: str,
) -> dict[str, Any]:
    boundary = "----NetraGraphDemoBoundary7MA4YWxkTrZu0gW"
    parts: list[bytes] = []
    for k, v in fields.items():
        parts.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{k}"\r\n\r\n'
                f"{v}\r\n"
            ).encode("utf-8")
        )
    parts.append(
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode("utf-8")
        + file_bytes
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    payload = b"".join(parts)

    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"POST {url} -> {exc.code}: {detail}") from exc


def _ensure_demo_org_and_users(repo_root: Path) -> None:
    """Create Demo State/District/Branch and DEMO_IO / DEMO_ANALYST if absent."""
    py_script = """
from app.db.session import SessionLocal
from app.db.models.org import OrgUnit
from app.db.models.user import User
from app.core.security import hash_password

db = SessionLocal()
try:
    st = db.query(OrgUnit).filter(OrgUnit.code == "DEMO-ST").first()
    if not st:
        st = OrgUnit(level="state", name="Demo State", code="DEMO-ST")
        db.add(st)
        db.flush()
    dt = db.query(OrgUnit).filter(OrgUnit.code == "DEMO-DT").first()
    if not dt:
        dt = OrgUnit(level="district", name="Demo District", code="DEMO-DT", parent_id=st.id, state_id=st.id)
        db.add(dt)
        db.flush()
    br = db.query(OrgUnit).filter(OrgUnit.code == "DEMO-BR").first()
    if not br:
        br = OrgUnit(level="branch", name="Demo Branch", code="DEMO-BR", parent_id=dt.id, state_id=st.id, district_id=dt.id)
        db.add(br)
        db.flush()

    for oid, fname, email, role in [
        ("DEMO_OP", "Demo Station Operator", "demo_op@example.invalid", "station_operator"),
        ("DEMO_IO", "Demo Investigating Officer", "demo_io@example.invalid", "investigating_officer"),
        ("DEMO_ANALYST", "Demo Crime Analyst", "demo_analyst@example.invalid", "crime_analyst"),
    ]:
        u = db.query(User).filter(User.officer_id == oid).first()
        if not u:
            u = User(
                officer_id=oid,
                full_name=fname,
                email=email,
                password_hash=hash_password("DemoPass@2026!"),
                role=role,
                branch_id=br.id,
                is_active=True,
                must_change_password=False,
            )
            db.add(u)
    db.commit()
finally:
    db.close()
"""
    subprocess.run(
        ["docker", "compose", "exec", "-T", "backend", "python", "-c", py_script],
        cwd=str(repo_root),
        check=True,
    )


def main() -> None:
    if os.environ.get("APP_ENV", "development") != "development":
        print("Refusing to run demo loader outside APP_ENV=development.", file=sys.stderr)
        sys.exit(1)

    repo_root = Path(__file__).resolve().parents[2]
    gen_dir = repo_root / "devtools" / "fixtures" / "generated"
    base_url = os.environ.get("NETRAGRAPH_API_URL", "http://localhost:8080/api").rstrip("/")

    persons_csv = generate_persons_csv(gen_dir / "persons.csv", rows=12)
    cdr_csv = generate_cdr_csv(gen_dir / "cdr.csv")
    txns_csv = generate_transactions_csv(gen_dir / "transactions.csv")
    complaint_pdf = generate_complaint_pdf(gen_dir / "complaint.pdf")
    print(f"Generated 4 synthetic fixture files in {gen_dir}")

    _ensure_demo_org_and_users(repo_root)

    op_token = _http_json(
        f"{base_url}/auth/login",
        method="POST",
        body={"officer_id": "DEMO_OP", "password": "DemoPass@2026!"},
    )["access_token"]
    io_token = _http_json(
        f"{base_url}/auth/login",
        method="POST",
        body={"officer_id": "DEMO_IO", "password": "DemoPass@2026!"},
    )["access_token"]
    analyst_token = _http_json(
        f"{base_url}/auth/login",
        method="POST",
        body={"officer_id": "DEMO_ANALYST", "password": "DemoPass@2026!"},
    )["access_token"]

    # 1. Import synthetic persons into Registry via /api/imports
    imp = _http_multipart(
        f"{base_url}/imports",
        token=op_token,
        fields={"record_type": "persons"},
        file_field="file",
        filename="persons.csv",
        file_bytes=persons_csv.read_bytes(),
        content_type="text/csv",
    )
    job_id = imp["id"]
    _http_json(
        f"{base_url}/imports/{job_id}/mapping",
        method="PUT",
        token=op_token,
        body={"mapping": imp["suggested_mapping"], "options": {"date_format": "ISO"}},
    )
    run_res = _http_json(
        f"{base_url}/imports/{job_id}/run",
        method="POST",
        token=op_token,
        body={},
    )
    print(f"Imported synthetic persons: {run_res.get('status')} (created={run_res.get('created_count')}, updated={run_res.get('updated_count')})")

    # 2. Create demo case
    case = _http_json(
        f"{base_url}/cases",
        method="POST",
        token=io_token,
        body={
            "title": "Synthetic Demo Network Investigation",
            "category": "fraud",
            "priority": "high",
            "mo_tags": ["synthetic", "demo"],
            "summary": "Synthetic demo case generated from devtools/fixtures (fictional data only).",
        },
    )
    case_id = case["id"]
    case_code = case["case_code"]
    print(f"Created demo case: {case_code} (id={case_id})")

    # 3. Upload evidence files
    uploads = [
        ("complaint.pdf", complaint_pdf.read_bytes(), "application/pdf", "complaint", "Demo Complaint PDF"),
        ("cdr.csv", cdr_csv.read_bytes(), "text/csv", "cdr", "Demo Call Detail Records"),
        ("transactions.csv", txns_csv.read_bytes(), "text/csv", "bank_statement", "Demo Bank Transactions"),
    ]
    ev_ids: list[str] = []
    for fname, raw, ctype, doc_type, title in uploads:
        ev = _http_multipart(
            f"{base_url}/cases/{case_id}/evidence",
            token=io_token,
            fields={"doc_type": doc_type, "title": title},
            file_field="files",
            filename=fname,
            file_bytes=raw,
            content_type=ctype,
        )
        eid = ev["items"][0]["id"] if "items" in ev else ev["id"]
        ev_ids.append(eid)
        print(f"Uploaded {fname} -> evidence {eid}")

    # 4. Wait for evidence ingestion to finish
    deadline = time.time() + 120
    while time.time() < deadline:
        listing = _http_json(f"{base_url}/cases/{case_id}/evidence", token=io_token)
        statuses = {item["id"]: item["ingest_status"] for item in listing.get("items", [])}
        if ev_ids and all(statuses.get(eid) in ("done", "failed") for eid in ev_ids):
            print(f"Evidence ingestion statuses: {statuses}")
            break
        time.sleep(2)

    # 5. Trigger case analysis and wait for completion
    _http_json(f"{base_url}/cases/{case_id}/analysis/run", method="POST", token=analyst_token, body={})
    deadline = time.time() + 120
    st = {}
    while time.time() < deadline:
        st = _http_json(f"{base_url}/cases/{case_id}/analysis/status", token=analyst_token)
        if st.get("analysis_state") in ("idle", "done", "ready") and (st.get("graph_version") or 0) > 0:
            break
        time.sleep(2)

    attention = _http_json(f"{base_url}/cases/{case_id}/attention", token=analyst_token)
    communities = _http_json(f"{base_url}/cases/{case_id}/communities", token=analyst_token)
    predictions = _http_json(f"{base_url}/cases/{case_id}/predictions", token=analyst_token)
    att_count = len(attention) if isinstance(attention, list) else len(attention.get("items", []))
    com_count = len(communities) if isinstance(communities, list) else len(communities.get("items", []))
    pred_count = len(predictions) if isinstance(predictions, list) else len(predictions.get("items", []))
    print(f"CASE_CODE={case_code}")
    print(
        f"Analysis summary: state={st.get('analysis_state')}, graph_version={st.get('graph_version')}, "
        f"attention_items={att_count}, "
        f"communities={com_count}, "
        f"predictions={pred_count}"
    )


if __name__ == "__main__":
    main()
