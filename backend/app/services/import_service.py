"""Import parsing, auto-mapping, validation, and streaming batch execution (spec §9.13–9.14 & §15.4)."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import uuid
from datetime import date, datetime
from typing import Any

from dateutil import parser as date_parser
from rapidfuzz import fuzz
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.events import publish_live, write_change_event
from app.core.normalise import next_person_code, normalise_identifier, normalise_name
from app.core.security import hash_password
from app.storage.minio_client import get_minio_client

RECORD_CATALOGUE: dict[str, dict[str, Any]] = {
    "persons": {
        "permission": "registry.import",
        "required": ["full_name"],
        "fields": [
            "full_name",
            "aliases",
            "gender",
            "date_of_birth",
            "approx_age",
            "address_text",
            "crime_categories",
            "status",
            "status_reason",
            "phone",
            "vehicle",
            "bank_account",
            "email",
            "source_branch_code",
            "external_ref",
            "notes",
        ],
    },
    "identifiers": {
        "permission": "registry.import",
        "required": ["kind", "value"],
        "fields": ["person_code", "external_ref", "kind", "value", "label"],
    },
    "person_relations": {
        "permission": "registry.import",
        "required": ["person_a", "person_b", "relation_type"],
        "fields": ["person_a", "person_b", "relation_type", "notes"],
    },
    "org_units": {
        "permission": "admin.import",
        "required": ["level", "name", "code"],
        "fields": ["level", "name", "code", "parent_code", "address", "lat", "lng"],
    },
    "users": {
        "permission": "admin.import",
        "required": ["officer_id", "full_name", "role"],
        "fields": [
            "officer_id",
            "full_name",
            "role",
            "branch_code",
            "email",
            "rank_title",
            "phone",
        ],
    },
    "call_records": {
        "permission": "evidence.upload",
        "required": ["caller", "receiver", "started_at"],
        "fields": [
            "case_code",
            "caller",
            "receiver",
            "started_at",
            "duration_seconds",
            "call_type",
            "tower_id",
            "imei",
            "lat",
            "lng",
        ],
    },
    "transactions": {
        "permission": "evidence.upload",
        "required": ["txn_time", "from_account", "to_account", "amount"],
        "fields": [
            "case_code",
            "txn_time",
            "from_account",
            "to_account",
            "amount",
            "txn_ref",
            "from_name",
            "to_name",
            "channel",
            "description",
        ],
    },
}

_SYNONYMS: dict[str, list[str]] = {
    "phone": ["mobile", "mobileno", "contact", "msisdn", "cell", "phoneno", "telephone"],
    "full_name": ["name", "accusedname", "personname", "fullname"],
    "date_of_birth": ["dob", "birthdate", "dateofbirth"],
    "external_ref": ["sourceref", "externalid", "refid", "id"],
    "address_text": ["address", "addr", "residence"],
    "crime_categories": ["crimecategory", "crimes", "categories"],
    "source_branch_code": ["branchcode", "stationcode", "branch"],
    "person_code": ["personid", "pcode"],
    "officer_id": ["officerid", "username", "serviceno"],
    "amount": ["amt", "value", "txnamount", "debit", "credit"],
    "started_at": ["calltime", "datetime", "timestamp"],
    "from_account": ["sender", "debitacct", "source"],
    "to_account": ["receiver", "beneficiary", "creditacct"],
    "case_code": ["caseno", "caseid", "firno"],
    "txn_time": ["txndate", "datetime", "timestamp"],
}


def _norm_header(h: str) -> str:
    return "".join(ch.lower() for ch in h if ch.isalnum())


def suggest_mapping(
    columns: list[str],
    record_type: str,
    custom_fields: list[str] = (),
) -> tuple[dict[str, str | None], dict[str, float]]:
    """Suggest column -> target field mappings using RapidFuzz token_set_ratio >= 85."""
    fields = list(RECORD_CATALOGUE[record_type]["fields"]) + [f"custom.{k}" for k in custom_fields]
    mapping: dict[str, str | None] = {}
    confidence: dict[str, float] = {}

    for col in columns:
        ncol = _norm_header(col)
        best_field: str | None = None
        best_score = 0.0

        for field in fields:
            candidates = [_norm_header(field)] + _SYNONYMS.get(field, [])
            for cand in candidates:
                score = fuzz.token_set_ratio(ncol, cand)
                if score > best_score:
                    best_score = score
                    best_field = field

        if best_score >= 85 and best_field:
            mapping[col] = best_field
            confidence[col] = round(best_score / 100.0, 2)
        else:
            mapping[col] = None
            confidence[col] = 0.0

    return mapping, confidence


def store_import_bytes(object_key: str, data: bytes) -> None:
    from app.config import get_settings

    settings = get_settings()
    try:
        client = get_minio_client()
        client.put_object(Bucket=settings.MINIO_BUCKET_IMPORTS, Key=object_key, Body=data)
    except Exception:
        local_path = os.path.join("/tmp/netragraph_imports", object_key)
        os.makedirs(os.path.dirname(local_path), exist_ok=True)
        with open(local_path, "wb") as f:
            f.write(data)


def load_import_bytes(object_key: str) -> bytes:
    from app.config import get_settings

    settings = get_settings()
    try:
        client = get_minio_client()
        resp = client.get_object(Bucket=settings.MINIO_BUCKET_IMPORTS, Key=object_key)
        return resp["Body"].read()
    except Exception:
        local_path = os.path.join("/tmp/netragraph_imports", object_key)
        with open(local_path, "rb") as f:
            return f.read()


def parse_tabular_file(
    data: bytes, filename: str, sheet: str | None = None
) -> tuple[list[str], list[dict[str, Any]]]:
    """Parse CSV, XLSX, or JSON into (columns, rows)."""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "csv"

    if ext == "json":
        raw = json.loads(data.decode("utf-8"))
        if not isinstance(raw, list):
            raise ValueError("JSON import must be an array of objects.")
        rows = [r if isinstance(r, dict) else {} for r in raw]
        cols = list(dict.fromkeys(k for r in rows[:20] for k in r))
        return cols, rows

    if ext == "xlsx":
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        ws = wb[sheet] if sheet and sheet in wb.sheetnames else wb.active
        it = ws.iter_rows(values_only=True)
        header = next(it, None)
        if not header:
            return [], []
        cols = [str(c).strip() if c is not None else f"col_{i}" for i, c in enumerate(header)]
        rows = []
        for row_vals in it:
            if all(v is None or str(v).strip() == "" for v in row_vals):
                continue
            rows.append(
                {cols[i]: (row_vals[i] if i < len(row_vals) else None) for i in range(len(cols))}
            )
        return cols, rows

    text_data = data.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text_data))
    cols = list(reader.fieldnames or [])
    rows = [dict(r) for r in reader]
    return cols, rows


def _parse_date_value(raw: Any) -> date | None:
    if raw is None or str(raw).strip() == "":
        return None
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    dt = date_parser.parse(str(raw).strip(), dayfirst=True)
    return dt.date()


def _split_multi(val: Any) -> list[str]:
    if val is None:
        return []
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x).strip()]
    s = str(val).strip()
    if not s:
        return []
    sep = ";" if ";" in s else ("|" if "|" in s else ",")
    return [p.strip() for p in s.split(sep) if p.strip()]


def _remap_row(raw: dict[str, Any], mapping: dict[str, str | None]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for src_col, target in mapping.items():
        if not target:
            continue
        val = raw.get(src_col)
        if isinstance(val, str):
            val = val.strip()
        if val == "":
            val = None
        out[target] = val
    return out


def validate_import_rows(
    record_type: str,
    raw_rows: list[dict[str, Any]],
    mapping: dict[str, str | None],
) -> tuple[int, int, list[dict[str, Any]], list[dict[str, Any]]]:
    """Validate mapped rows. Returns (ok_rows, error_rows, errors[:500], preview[:20])."""
    required = RECORD_CATALOGUE[record_type]["required"]
    errors: list[dict[str, Any]] = []
    preview: list[dict[str, Any]] = []
    ok = 0
    err_count = 0

    for idx, raw in enumerate(raw_rows, start=1):
        mapped = _remap_row(raw, mapping)
        row_errors: list[dict[str, Any]] = []
        for req in required:
            if not mapped.get(req):
                row_errors.append({"row": idx, "field": req, "message": f"'{req}' is required."})

        if record_type == "persons" and mapped.get("date_of_birth"):
            try:
                parsed = _parse_date_value(mapped["date_of_birth"])
                mapped["date_of_birth"] = parsed.isoformat() if parsed else None
            except Exception:
                row_errors.append(
                    {"row": idx, "field": "date_of_birth", "message": "Invalid date."}
                )

        if row_errors:
            err_count += 1
            if len(errors) < 500:
                errors.extend(row_errors[: 500 - len(errors)])
        else:
            ok += 1
            if len(preview) < 20:
                preview.append(mapped)

    return ok, err_count, errors, preview


def _natural_ref(record_type: str, mapped: dict[str, Any]) -> str:
    if mapped.get("external_ref"):
        return str(mapped["external_ref"]).strip()
    key_parts = [
        record_type,
        normalise_name(str(mapped.get("full_name") or "")),
        str(mapped.get("date_of_birth") or ""),
        str(mapped.get("phone") or ""),
    ]
    return "nat:" + hashlib.sha256("|".join(key_parts).encode()).hexdigest()[:24]


def execute_import_job(db: Session, job_id: uuid.UUID) -> dict[str, int]:
    """Run an import job in batches of 500 rows (idempotent)."""
    job = (
        db.execute(text("SELECT * FROM import_jobs WHERE id = :id"), {"id": str(job_id)})
        .mappings()
        .fetchone()
    )
    if job is None:
        return {"ok": 0, "error": 0}

    data = load_import_bytes(job["object_key"])
    _, raw_rows = parse_tabular_file(data, job["filename"])
    mapping: dict[str, str | None] = job["mapping"] or {}
    options: dict[str, Any] = job["options"] or {}
    record_type: str = job["record_type"]
    created_by = job["created_by"]

    db.execute(
        text("UPDATE import_jobs SET status = 'running', total_rows = :tot WHERE id = :id"),
        {"tot": len(raw_rows), "id": str(job_id)},
    )
    db.commit()

    branch_map = {
        r[0].upper(): r[1] for r in db.execute(text("SELECT code, id FROM org_units")).fetchall()
    }

    ok_rows = 0
    error_rows = 0
    errors: list[dict[str, Any]] = []
    affected_person_ids: list[str] = []
    affected_case_ids: set[str] = set()
    default_case_id = options.get("case_id")

    batch_size = 500
    for start in range(0, len(raw_rows), batch_size):
        st = db.execute(
            text("SELECT status FROM import_jobs WHERE id = :id"), {"id": str(job_id)}
        ).scalar()
        if st == "cancelled":
            break

        batch = raw_rows[start : start + batch_size]
        for offset_i, raw in enumerate(batch, start=start + 1):
            mapped = _remap_row(raw, mapping)
            try:
                if record_type == "persons":
                    pid = _import_person_row(db, mapped, branch_map, created_by)
                    if pid:
                        affected_person_ids.append(pid)
                elif record_type == "identifiers":
                    _import_identifier_row(db, mapped, created_by)
                elif record_type == "org_units":
                    _import_org_row(db, mapped, branch_map)
                elif record_type == "users":
                    _import_user_row(db, mapped, branch_map, created_by)
                elif record_type == "call_records":
                    cid = _import_call_record_row(db, mapped, default_case_id)
                    if cid:
                        affected_case_ids.add(cid)
                elif record_type == "transactions":
                    cid = _import_transaction_row(db, mapped, default_case_id)
                    if cid:
                        affected_case_ids.add(cid)
                ok_rows += 1
            except Exception as exc:  # noqa: BLE001
                error_rows += 1
                if len(errors) < 500:
                    errors.append({"row": offset_i, "field": "", "message": str(exc)})
                if options.get("abort_on_error"):
                    db.rollback()
                    db.execute(
                        text(
                            "UPDATE import_jobs SET status = 'failed', ok_rows = :ok, error_rows = :err, errors = :errs, finished_at = now() WHERE id = :id"
                        ),
                        {
                            "ok": ok_rows,
                            "err": error_rows,
                            "errs": json.dumps(errors),
                            "id": str(job_id),
                        },
                    )
                    db.commit()
                    return {"ok": ok_rows, "error": error_rows}

        db.commit()
        pct = int(((start + len(batch)) / max(1, len(raw_rows))) * 100)
        publish_live(
            "import.progress",
            {"job_id": str(job_id), "percent": pct, "ok_rows": ok_rows, "error_rows": error_rows},
        )

    db.execute(
        text("""
            UPDATE import_jobs
            SET status = CASE WHEN status = 'cancelled' THEN 'cancelled' ELSE 'done' END,
                ok_rows = :ok, error_rows = :err, errors = :errs, finished_at = now()
            WHERE id = :id
            """),
        {"ok": ok_rows, "err": error_rows, "errs": json.dumps(errors), "id": str(job_id)},
    )
    write_audit(
        db,
        action="import.finish",
        user_id=created_by,
        object_type="import_job",
        object_id=str(job_id),
        details={"record_type": record_type, "ok_rows": ok_rows, "error_rows": error_rows},
    )
    write_change_event(
        db,
        "import.finished",
        {
            "job_id": str(job_id),
            "record_type": record_type,
            "person_ids": affected_person_ids[:500],
            "case_ids": list(affected_case_ids)[:500],
        },
    )
    db.commit()
    publish_live(
        "import.done",
        {"job_id": str(job_id), "percent": 100, "ok_rows": ok_rows, "error_rows": error_rows},
    )
    return {"ok": ok_rows, "error": error_rows}


def _import_person_row(
    db: Session,
    mapped: dict[str, Any],
    branch_map: dict[str, uuid.UUID],
    created_by: uuid.UUID,
) -> str:
    full_name = mapped.get("full_name")
    if not full_name:
        raise ValueError("full_name is required")

    ext_ref = _natural_ref("persons", mapped)
    norm_name = normalise_name(str(full_name))
    dob = _parse_date_value(mapped.get("date_of_birth"))
    aliases = _split_multi(mapped.get("aliases"))
    crimes = _split_multi(mapped.get("crime_categories"))
    bcode = str(mapped.get("source_branch_code") or "").upper().strip()
    branch_id = branch_map.get(bcode)
    custom_attrs = {
        k[7:]: v for k, v in mapped.items() if k.startswith("custom.") and v is not None
    }

    existing_id = db.execute(
        text("SELECT id FROM persons WHERE external_ref = :ref AND NOT is_deleted"),
        {"ref": ext_ref},
    ).scalar()

    if existing_id:
        db.execute(
            text("""
                UPDATE persons
                SET full_name = :fn, normalized_name = :nn, aliases = :al,
                    gender = COALESCE(:gen, gender), date_of_birth = COALESCE(:dob, date_of_birth),
                    address_text = COALESCE(:addr, address_text), updated_at = now()
                WHERE id = :id
                """),
            {
                "id": str(existing_id),
                "fn": str(full_name),
                "nn": norm_name,
                "al": aliases,
                "gen": mapped.get("gender"),
                "dob": dob,
                "addr": mapped.get("address_text"),
            },
        )
        pid = existing_id
    else:
        pid = uuid.uuid4()
        pcode = next_person_code(db)
        db.execute(
            text("""
                INSERT INTO persons (
                    id, person_code, full_name, normalized_name, aliases, gender,
                    date_of_birth, approx_age, address_text, status, status_reason,
                    source_branch_id, external_ref, crime_categories, attributes, notes, created_by
                ) VALUES (
                    :id, :pcode, :fn, :nn, :al, :gen,
                    :dob, :age, :addr, 'recorded', NULL,
                    :bid, :ref, :crimes, :attrs, :notes, :cby
                )
                """),
            {
                "id": str(pid),
                "pcode": pcode,
                "fn": str(full_name),
                "nn": norm_name,
                "al": aliases,
                "gen": mapped.get("gender"),
                "dob": dob,
                "age": int(mapped["approx_age"]) if mapped.get("approx_age") else None,
                "addr": mapped.get("address_text"),
                "bid": str(branch_id) if branch_id else None,
                "ref": ext_ref,
                "crimes": crimes,
                "attrs": json.dumps(custom_attrs),
                "notes": mapped.get("notes"),
                "cby": str(created_by),
            },
        )

    for kind in ("phone", "vehicle", "bank_account", "email"):
        for raw_val in _split_multi(mapped.get(kind)):
            nval = normalise_identifier(kind, raw_val)
            db.execute(
                text("""
                    INSERT INTO identifiers (id, person_id, kind, raw_value, normalized_value, source, created_by)
                    VALUES (:id, :pid, :kind, :raw, :nv, 'import', :cby)
                    ON CONFLICT (person_id, kind, normalized_value) DO NOTHING
                    """),
                {
                    "id": str(uuid.uuid4()),
                    "pid": str(pid),
                    "kind": kind,
                    "raw": raw_val,
                    "nv": nval,
                    "cby": str(created_by),
                },
            )
    return str(pid)


def _import_identifier_row(db: Session, mapped: dict[str, Any], created_by: uuid.UUID) -> None:
    kind = mapped.get("kind")
    val = mapped.get("value")
    if not kind or not val:
        raise ValueError("kind and value are required")
    pid = None
    if mapped.get("person_code"):
        pid = db.execute(
            text("SELECT id FROM persons WHERE person_code = :pc AND NOT is_deleted"),
            {"pc": str(mapped["person_code"]).strip().upper()},
        ).scalar()
    elif mapped.get("external_ref"):
        pid = db.execute(
            text("SELECT id FROM persons WHERE external_ref = :er AND NOT is_deleted"),
            {"er": str(mapped["external_ref"]).strip()},
        ).scalar()
    if not pid:
        raise ValueError("Referenced person not found")
    nval = normalise_identifier(str(kind), str(val))
    db.execute(
        text("""
            INSERT INTO identifiers (id, person_id, kind, raw_value, normalized_value, label, source, created_by)
            VALUES (:id, :pid, :kind, :raw, :nv, :lbl, 'import', :cby)
            ON CONFLICT (person_id, kind, normalized_value) DO NOTHING
            """),
        {
            "id": str(uuid.uuid4()),
            "pid": str(pid),
            "kind": str(kind),
            "raw": str(val),
            "nv": nval,
            "lbl": mapped.get("label"),
            "cby": str(created_by),
        },
    )


def _import_org_row(db: Session, mapped: dict[str, Any], branch_map: dict[str, uuid.UUID]) -> None:
    code = str(mapped["code"]).strip().upper()
    level = str(mapped["level"]).strip().lower()
    name = str(mapped["name"]).strip()
    parent_code = str(mapped.get("parent_code") or "").strip().upper()
    parent_id = branch_map.get(parent_code) if parent_code else None
    oid = uuid.uuid4()
    db.execute(
        text("""
            INSERT INTO org_units (id, level, parent_id, name, code, address)
            VALUES (:id, CAST(:lvl AS org_level), :pid, :name, :code, :addr)
            ON CONFLICT (code) DO UPDATE SET name = EXCLUDED.name, address = EXCLUDED.address
            """),
        {
            "id": str(oid),
            "lvl": level,
            "pid": str(parent_id) if parent_id else None,
            "name": name,
            "code": code,
            "addr": mapped.get("address"),
        },
    )
    branch_map[code] = oid


def _import_user_row(
    db: Session,
    mapped: dict[str, Any],
    branch_map: dict[str, uuid.UUID],
    created_by: uuid.UUID,
) -> None:
    oid = str(mapped["officer_id"]).strip()
    fn = str(mapped["full_name"]).strip()
    role = str(mapped["role"]).strip()
    bcode = str(mapped.get("branch_code") or "").strip().upper()
    bid = branch_map.get(bcode)
    pw_hash = hash_password(str(uuid.uuid4()))
    db.execute(
        text("""
            INSERT INTO users (id, officer_id, full_name, email, rank_title, phone, password_hash, role, branch_id, created_by)
            VALUES (:id, :oid, :fn, :em, :rt, :ph, :pwh, CAST(:role AS role_code), :bid, :cby)
            ON CONFLICT (officer_id) DO NOTHING
            """),
        {
            "id": str(uuid.uuid4()),
            "oid": oid,
            "fn": fn,
            "em": mapped.get("email"),
            "rt": mapped.get("rank_title"),
            "ph": mapped.get("phone"),
            "pwh": pw_hash,
            "role": role,
            "bid": str(bid) if bid else None,
            "cby": str(created_by),
        },
    )


def _resolve_case_id_for_import(
    db: Session, mapped: dict[str, Any], default_case_id: str | None
) -> str:
    if default_case_id:
        return str(default_case_id)
    ccode = str(mapped.get("case_code") or "").strip()
    if not ccode:
        raise ValueError("case_code or case_id is required")
    cid = db.execute(
        text("SELECT id FROM cases WHERE case_code = :cc AND NOT is_deleted"),
        {"cc": ccode},
    ).scalar()
    if not cid:
        raise ValueError(f"Case {ccode} not found")
    return str(cid)


def _import_call_record_row(
    db: Session, mapped: dict[str, Any], default_case_id: str | None
) -> str:
    from app.pipeline.cleaning import parse_datetime, phone_e164

    cid = _resolve_case_id_for_import(db, mapped, default_case_id)
    caller = phone_e164(str(mapped.get("caller") or ""))
    receiver = phone_e164(str(mapped.get("receiver") or ""))
    started_at = parse_datetime(str(mapped.get("started_at") or ""))
    if not caller or not receiver or not started_at:
        raise ValueError("caller, receiver, and started_at are required and must be valid")
    exists = db.execute(
        text(
            "SELECT 1 FROM call_records WHERE case_id = :cid AND caller = :c "
            "AND receiver = :r AND started_at = :st LIMIT 1"
        ),
        {"cid": cid, "c": caller, "r": receiver, "st": started_at},
    ).first()
    if exists:
        return cid
    dur = mapped.get("duration_seconds")
    db.execute(
        text("""
            INSERT INTO call_records (id, case_id, caller, receiver, started_at, duration_seconds, call_type, tower_id, imei, lat, lng)
            VALUES (:id, :cid, :c, :r, :st, :dur, :ct, :tw, :im, :lat, :lng)
            """),
        {
            "id": str(uuid.uuid4()),
            "cid": cid,
            "c": caller,
            "r": receiver,
            "st": started_at,
            "dur": int(float(dur)) if dur else None,
            "ct": mapped.get("call_type"),
            "tw": mapped.get("tower_id"),
            "im": mapped.get("imei"),
            "lat": float(mapped["lat"]) if mapped.get("lat") else None,
            "lng": float(mapped["lng"]) if mapped.get("lng") else None,
        },
    )
    return cid


def _import_transaction_row(
    db: Session, mapped: dict[str, Any], default_case_id: str | None
) -> str:
    from app.pipeline.cleaning import digits, parse_amount, parse_datetime, upi_vpa

    cid = _resolve_case_id_for_import(db, mapped, default_case_id)
    txn_time = parse_datetime(str(mapped.get("txn_time") or ""))
    amount = parse_amount(mapped.get("amount"))
    fa_raw = str(mapped.get("from_account") or "").strip()
    ta_raw = str(mapped.get("to_account") or "").strip()
    from_acct = upi_vpa(fa_raw) or digits(fa_raw) or fa_raw.lower()
    to_acct = upi_vpa(ta_raw) or digits(ta_raw) or ta_raw.lower()
    if not txn_time or amount is None or amount < 0 or not from_acct or not to_acct:
        raise ValueError("txn_time, from_account, to_account, and non-negative amount are required")
    txn_ref = str(mapped.get("txn_ref") or "").strip() or None
    if txn_ref:
        exists = db.execute(
            text("SELECT 1 FROM transactions WHERE case_id = :cid AND txn_ref = :tr LIMIT 1"),
            {"cid": cid, "tr": txn_ref},
        ).first()
        if exists:
            return cid
    db.execute(
        text("""
            INSERT INTO transactions (id, case_id, txn_ref, txn_time, from_account, to_account, from_name, to_name, amount, channel, description)
            VALUES (:id, :cid, :tr, :tt, :fa, :ta, :fn, :tn, :amt, :ch, :desc)
            """),
        {
            "id": str(uuid.uuid4()),
            "cid": cid,
            "tr": txn_ref,
            "tt": txn_time,
            "fa": from_acct,
            "ta": to_acct,
            "fn": mapped.get("from_name"),
            "tn": mapped.get("to_name"),
            "amt": amount,
            "ch": mapped.get("channel"),
            "desc": mapped.get("description"),
        },
    )
    return cid
