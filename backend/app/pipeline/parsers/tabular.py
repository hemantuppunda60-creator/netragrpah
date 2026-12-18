"""Tabular evidence parser (CSV, XLSX, JSON) with chunked streaming (spec §10.3)."""

from __future__ import annotations

import csv
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pandas as pd
from rapidfuzz import fuzz

from app.pipeline.cleaning import (
    digits,
    parse_amount,
    parse_datetime,
    phone_e164,
    upi_vpa,
)

UNRECOGNISED_MSG = "Columns not recognised. Use the import wizard to map columns for this case."

_SYNONYMS: dict[str, list[str]] = {
    "caller": ["caller", "fromnumber", "callingnumber", "anumber", "aparty", "source"],
    "receiver": ["receiver", "tonumber", "callednumber", "bnumber", "bparty", "destination"],
    "started_at": ["startedat", "calltime", "datetime", "timestamp", "date", "time", "calldate"],
    "duration_seconds": ["durationseconds", "duration", "dur", "seconds"],
    "call_type": ["calltype", "type", "service"],
    "tower_id": ["towerid", "cellid", "tower", "lac", "bts"],
    "imei": ["imei", "deviceid"],
    "lat": ["lat", "latitude"],
    "lng": ["lng", "lon", "longitude"],
    "from_account": ["fromaccount", "sender", "debitacct", "source", "fromacct", "payer"],
    "to_account": ["toaccount", "receiver", "beneficiary", "creditacct", "toacct", "payee"],
    "counterparty": ["counterparty", "party", "otherparty", "merchant", "beneficiary", "sender"],
    "account": ["account", "accountno", "acctno"],
    "txn_time": ["txntime", "transactiontime", "datetime", "timestamp", "date", "txndate"],
    "txn_ref": ["txnref", "utr", "reference", "refno", "txnid"],
    "from_name": ["fromname", "sendername", "remitter"],
    "to_name": ["toname", "beneficiaryname", "receivername"],
    "amount": ["amount", "amt", "value", "txnamount"],
    "debit": ["debit", "withdrawal", "dr"],
    "credit": ["credit", "deposit", "cr"],
    "channel": ["channel", "mode", "paymentmode"],
    "description": ["description", "narration", "remarks", "particulars"],
    "full_name": ["fullname", "name", "accusedname", "personname"],
    "occurred_at": ["occurredat", "datetime", "timestamp", "date"],
    "kind": ["kind", "eventtype", "type"],
    "label": ["label", "location", "place"],
}


class TabularParseError(Exception):
    """Raised when a tabular file cannot be parsed or columns are unrecognised."""


def _norm_header(h: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(h).lower())


def _is_text_cell(val: Any) -> bool:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return False
    s = str(val).strip()
    if not s:
        return False
    # At least 3 non-empty text cells: exclude pure numbers
    try:
        float(s.replace(",", ""))
        return False
    except ValueError:
        return True


def _detect_header_index(preview_rows: list[list[Any]]) -> int:
    for idx, row in enumerate(preview_rows[:15]):
        text_cells = sum(1 for cell in row if _is_text_cell(cell))
        if text_cells >= 3:
            return idx
    return 0


def _extract_statement_account(
    preamble_rows: list[list[Any]], file_label: str | None
) -> str | None:
    for row in preamble_rows:
        joined = " ".join(str(c) for c in row if c is not None)
        m = re.search(r"([a-z0-9.\-_]{2,}@[a-z]{2,})", joined, re.I)
        if m:
            return m.group(1).lower()
        m2 = re.search(r"\b(\d{9,18})\b", joined)
        if m2:
            return m2.group(1)
    if file_label:
        vpa = upi_vpa(file_label)
        if vpa:
            return vpa
        d = digits(file_label)
        if d:
            return d
    return None


def _match_columns(
    headers: list[str], candidate_fields: list[str]
) -> tuple[dict[str, str], dict[str, float]]:
    """Return ({target_field: source_header}, {target_field: score_0_to_1})."""
    mapping: dict[str, str] = {}
    scores: dict[str, float] = {}
    used_headers: set[str] = set()

    # Pass 1: exact synonym matches first so 'Debit'/'Credit' are never stolen by fuzzy 'debitacct'
    for field in candidate_fields:
        syns = set(_SYNONYMS.get(field, [_norm_header(field)])) | {_norm_header(field)}
        for hdr in headers:
            if hdr in used_headers:
                continue
            nh = _norm_header(hdr)
            if nh and nh in syns:
                mapping[field] = hdr
                scores[field] = 1.0
                used_headers.add(hdr)
                break

    # Pass 2: fuzzy matches for remaining fields
    for field in candidate_fields:
        if field in mapping:
            continue
        syns = _SYNONYMS.get(field, [_norm_header(field)])
        best_hdr: str | None = None
        best_score = 0.0
        for hdr in headers:
            if hdr in used_headers:
                continue
            nh = _norm_header(hdr)
            if not nh:
                continue
            for syn in syns:
                sc = float(fuzz.token_set_ratio(nh, syn))
                if sc > best_score:
                    best_score = sc
                    best_hdr = hdr
        if best_hdr is not None and best_score >= 75.0:
            mapping[field] = best_hdr
            scores[field] = round(best_score / 100.0, 3)
            used_headers.add(best_hdr)

    return mapping, scores


def _choose_target(
    headers: list[str], doc_type: str
) -> tuple[str, dict[str, str], dict[str, float]]:
    if doc_type == "call_records":
        fields = [
            "caller",
            "receiver",
            "started_at",
            "duration_seconds",
            "call_type",
            "tower_id",
            "imei",
            "lat",
            "lng",
        ]
        m, s = _match_columns(headers, fields)
        if all(k in m and s[k] >= 0.7 for k in ("caller", "receiver", "started_at")):
            return "call_records", m, s
        raise TabularParseError(UNRECOGNISED_MSG)

    if doc_type in ("bank_statement", "upi_statement"):
        fields = [
            "from_account",
            "to_account",
            "counterparty",
            "account",
            "txn_time",
            "amount",
            "debit",
            "credit",
            "txn_ref",
            "from_name",
            "to_name",
            "channel",
            "description",
        ]
        m, s = _match_columns(headers, fields)
        has_time = "txn_time" in m
        has_amt = "amount" in m or ("debit" in m or "credit" in m)
        has_two_accts = "from_account" in m and "to_account" in m
        has_single_acct = ("account" in m or "counterparty" in m) and (
            "debit" in m or "credit" in m
        )
        if has_time and has_amt and (has_two_accts or has_single_acct):
            return "transactions", m, s
        raise TabularParseError(UNRECOGNISED_MSG)

    if doc_type == "criminal_record_sheet":
        m, s = _match_columns(headers, ["full_name"])
        if "full_name" in m:
            return "criminal_record_sheet", m, s
        raise TabularParseError(UNRECOGNISED_MSG)

    # Auto-detect for 'other' or generic types
    for candidate in ("call_records", "bank_statement", "criminal_record_sheet"):
        try:
            return _choose_target(headers, candidate)
        except TabularParseError:
            continue

    loc_m, loc_s = _match_columns(headers, ["kind", "occurred_at", "label", "lat", "lng"])
    if "kind" in loc_m and "lat" in loc_m and "lng" in loc_m:
        return "location_events", loc_m, loc_s

    raise TabularParseError(UNRECOGNISED_MSG)


def _iter_chunks(
    path: Path, chunksize: int = 5000
) -> tuple[list[str], list[list[Any]], Iterator[pd.DataFrame]]:
    ext = path.suffix.lower()
    if ext == ".csv":
        try:
            with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
                reader_raw = csv.reader(fh)
                preview_rows = [row for _, row in zip(range(15), reader_raw, strict=False)]
        except Exception as exc:
            raise TabularParseError(f"Could not read CSV: {exc}") from exc
        if not preview_rows:
            raise TabularParseError("CSV file is empty.")
        hdr_idx = _detect_header_index(preview_rows)
        preamble = preview_rows[:hdr_idx]
        reader = pd.read_csv(
            path,
            header=hdr_idx,
            chunksize=chunksize,
            dtype=str,
            keep_default_na=False,
        )
        first_chunk = next(reader, None)
        if first_chunk is None:
            raise TabularParseError("CSV file is empty.")
        headers = [str(c).strip() for c in first_chunk.columns]

        def _gen() -> Iterator[pd.DataFrame]:
            yield first_chunk
            yield from reader

        return headers, preamble, _gen()

    if ext in (".xlsx", ".xls"):
        try:
            preview_df = pd.read_excel(path, header=None, nrows=15, dtype=str)
        except Exception as exc:
            raise TabularParseError(f"Could not read Excel file: {exc}") from exc
        preview_rows = preview_df.fillna("").values.tolist()
        hdr_idx = _detect_header_index(preview_rows)
        preamble = preview_rows[:hdr_idx]
        df = pd.read_excel(path, header=hdr_idx, dtype=str).fillna("")
        headers = [str(c).strip() for c in df.columns]

        def _gen_xlsx() -> Iterator[pd.DataFrame]:
            for start in range(0, len(df), chunksize):
                yield df.iloc[start : start + chunksize]

        return headers, preamble, _gen_xlsx()

    if ext == ".json":
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise TabularParseError(f"Could not read JSON file: {exc}") from exc
        if isinstance(raw, dict):
            raw = raw.get("rows") or raw.get("records") or raw.get("data") or [raw]
        if not isinstance(raw, list) or not raw:
            raise TabularParseError("JSON file contains no tabular records.")
        df = pd.DataFrame(raw).fillna("")
        headers = [str(c).strip() for c in df.columns]

        def _gen_json() -> Iterator[pd.DataFrame]:
            for start in range(0, len(df), chunksize):
                yield df.iloc[start : start + chunksize]

        return headers, [], _gen_json()

    raise TabularParseError(f"Unsupported tabular extension: {ext}")


def _norm_acct_or_vpa(val: str) -> str | None:
    s = (val or "").strip()
    if not s:
        return None
    vpa = upi_vpa(s)
    if vpa:
        return vpa
    d = digits(s)
    if d:
        return d
    return s.lower()


def parse_tabular_file(
    path: Path,
    *,
    doc_type: str,
    file_label: str | None = None,
    default_cc: str = "91",
    tz: str = "Asia/Kolkata",
) -> dict[str, Any]:
    """Stream tabular file in 5,000-row chunks and return Mongo preview + structured rows."""
    headers, preamble, chunk_iter = _iter_chunks(path, chunksize=5000)
    target, mapping, scores = _choose_target(headers, doc_type)
    own_account = _extract_statement_account(preamble, file_label)

    call_rows: list[dict[str, Any]] = []
    txn_rows: list[dict[str, Any]] = []
    loc_rows: list[dict[str, Any]] = []
    sample_rows: list[dict[str, Any]] = []
    total_rows = 0
    warnings: list[str] = []

    for chunk in chunk_iter:
        records = chunk.to_dict(orient="records")
        for row in records:
            total_rows += 1
            if len(sample_rows) < 20:
                sample_rows.append({str(k): str(v) for k, v in row.items()})

            if target == "call_records":
                caller = phone_e164(str(row.get(mapping["caller"], "")), default_cc)
                receiver = phone_e164(str(row.get(mapping["receiver"], "")), default_cc)
                started_at = parse_datetime(str(row.get(mapping["started_at"], "")), tz=tz)
                if not caller or not receiver or not started_at:
                    continue
                dur_raw = str(row.get(mapping.get("duration_seconds", ""), "")).strip()
                dur = int(float(dur_raw)) if dur_raw else None
                lat_raw = str(row.get(mapping.get("lat", ""), "")).strip()
                lng_raw = str(row.get(mapping.get("lng", ""), "")).strip()
                call_rows.append(
                    {
                        "caller": caller,
                        "receiver": receiver,
                        "started_at": started_at,
                        "duration_seconds": dur,
                        "call_type": str(row.get(mapping.get("call_type", ""), "")).strip() or None,
                        "tower_id": str(row.get(mapping.get("tower_id", ""), "")).strip() or None,
                        "imei": str(row.get(mapping.get("imei", ""), "")).strip() or None,
                        "lat": float(lat_raw) if lat_raw else None,
                        "lng": float(lng_raw) if lng_raw else None,
                    }
                )

            elif target == "transactions":
                txn_time = parse_datetime(str(row.get(mapping["txn_time"], "")), tz=tz)
                if not txn_time:
                    continue
                amt = None
                direction = None
                if "amount" in mapping:
                    amt = parse_amount(row.get(mapping["amount"], ""))
                else:
                    cr = (
                        parse_amount(row.get(mapping.get("credit", ""), ""))
                        if "credit" in mapping
                        else None
                    )
                    dr = (
                        parse_amount(row.get(mapping.get("debit", ""), ""))
                        if "debit" in mapping
                        else None
                    )
                    if cr and cr > 0:
                        amt = cr
                        direction = "credit"
                    elif dr and dr > 0:
                        amt = dr
                        direction = "debit"
                if amt is None or amt < 0:
                    continue

                if "from_account" in mapping and "to_account" in mapping:
                    from_acct = _norm_acct_or_vpa(str(row.get(mapping["from_account"], "")))
                    to_acct = _norm_acct_or_vpa(str(row.get(mapping["to_account"], "")))
                else:
                    cp_col = mapping.get("counterparty") or mapping.get("account") or ""
                    cp = _norm_acct_or_vpa(str(row.get(cp_col, ""))) or "unknown"
                    stmt_acct = own_account or "statement_account"
                    if direction == "credit":
                        from_acct, to_acct = cp, stmt_acct
                    else:
                        from_acct, to_acct = stmt_acct, cp

                if not from_acct or not to_acct:
                    continue
                txn_rows.append(
                    {
                        "txn_ref": str(row.get(mapping.get("txn_ref", ""), "")).strip() or None,
                        "txn_time": txn_time,
                        "from_account": from_acct,
                        "to_account": to_acct,
                        "from_name": str(row.get(mapping.get("from_name", ""), "")).strip() or None,
                        "to_name": str(row.get(mapping.get("to_name", ""), "")).strip() or None,
                        "amount": amt,
                        "channel": str(row.get(mapping.get("channel", ""), "")).strip() or None,
                        "description": str(row.get(mapping.get("description", ""), "")).strip()
                        or None,
                    }
                )

            elif target == "location_events":
                lat_raw = str(row.get(mapping.get("lat", ""), "")).strip()
                lng_raw = str(row.get(mapping.get("lng", ""), "")).strip()
                if not lat_raw or not lng_raw:
                    continue
                loc_rows.append(
                    {
                        "kind": str(row.get(mapping["kind"], "")).strip() or "other",
                        "occurred_at": parse_datetime(
                            str(row.get(mapping.get("occurred_at", ""), "")), tz=tz
                        ),
                        "label": str(row.get(mapping.get("label", ""), "")).strip() or None,
                        "lat": float(lat_raw),
                        "lng": float(lng_raw),
                    }
                )

    text_preview = "\n".join(" | ".join(r.values()) for r in sample_rows)
    return {
        "pages": [{"page": 1, "text": text_preview, "ocr": False, "ocr_confidence": None}],
        "tables": [
            {
                "sheet": target,
                "columns": headers,
                "row_count": total_rows,
                "sample_rows": sample_rows,
            }
        ],
        "target": target,
        "mapping": mapping,
        "mapping_scores": scores,
        "row_count": total_rows,
        "call_records": call_rows,
        "transactions": txn_rows,
        "location_events": loc_rows,
        "warnings": warnings,
    }
