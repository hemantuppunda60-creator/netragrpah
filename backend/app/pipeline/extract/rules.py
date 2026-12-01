"""Rule-based and dictionary entity extraction (spec §10.5 steps 1–2)."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from app.db.models.config import DictionaryTerm, ExtractionRule
from app.pipeline.cleaning import (
    digits,
    normalize_name,
    parse_amount,
    phone_e164,
    upi_vpa,
    vehicle_plate,
)


def apply_normaliser(normaliser: str, raw: str, default_cc: str = "91") -> str | None:
    """Apply the configured normaliser; return None if value is invalid per §10.4."""
    norm = (normaliser or "none").strip().lower()
    s = (raw or "").strip()
    if not s:
        return None
    if norm in ("phone", "phone_e164"):
        return phone_e164(s, default_cc)
    if norm in ("vehicle", "vehicle_plate"):
        return vehicle_plate(s)
    if norm in ("bank_account", "digits"):
        return digits(s)
    if norm in ("upi", "upi_vpa"):
        return upi_vpa(s)
    if norm == "email":
        val = s.lower()
        return val if "@" in val else None
    if norm == "amount":
        amt = parse_amount(s)
        return str(amt) if amt is not None else None
    if norm == "name":
        val = normalize_name(s)
        return val or None
    return s


def load_dictionary_set(db: Session, dictionary: str) -> set[str]:
    rows = db.query(DictionaryTerm.term).filter(DictionaryTerm.dictionary == dictionary).all()
    return {str(r[0]).strip().lower() for r in rows if r[0]}


def load_dictionary_map(db: Session, dictionary: str) -> dict[str, str]:
    rows = (
        db.query(DictionaryTerm.term, DictionaryTerm.canonical)
        .filter(DictionaryTerm.dictionary == dictionary)
        .all()
    )
    return {str(t).strip().lower(): str(c or t).strip().lower() for t, c in rows if t}


def extract_rule_entities(
    db: Session,
    pages: list[dict[str, Any]],
    *,
    default_cc: str = "91",
) -> list[dict[str, Any]]:
    """Run active regex extraction_rules across all pages (§10.5 step 1)."""
    rules = (
        db.query(ExtractionRule)
        .filter(ExtractionRule.is_active.is_(True), ExtractionRule.kind == "regex")
        .all()
    )
    out: list[dict[str, Any]] = []
    for r in rules:
        if not r.pattern:
            continue
        try:
            rx = re.compile(r.pattern)
        except re.error:
            continue
        conf = float(r.confidence)
        for p in pages:
            page_no = int(p["page"])
            text = p.get("text") or ""
            for m in rx.finditer(text):
                raw_val = m.group(0).strip()
                norm_val = apply_normaliser(r.normaliser, raw_val, default_cc)
                if norm_val is None:
                    continue
                out.append(
                    {
                        "type": r.entity_type,
                        "text": raw_val,
                        "normalized": norm_val,
                        "confidence": conf,
                        "source": "rule",
                        "rule": r.name,
                        "page": page_no,
                        "start": m.start(),
                        "end": m.end(),
                    }
                )
    return out


def extract_dictionary_entities(
    db: Session,
    pages: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Run active dictionary_terms alternations (locations, organisations, aliases) (§10.5 step 2)."""
    target_dicts = ("locations", "organisations", "aliases")
    terms = db.query(DictionaryTerm).filter(DictionaryTerm.dictionary.in_(target_dicts)).all()
    by_dict: dict[str, list[DictionaryTerm]] = {}
    for t in terms:
        if t.term.strip():
            by_dict.setdefault(t.dictionary, []).append(t)

    out: list[dict[str, Any]] = []
    for dict_name, items in by_dict.items():
        # Longest first so multi-word names match before substrings
        sorted_items = sorted(items, key=lambda x: len(x.term), reverse=True)
        lookup = {it.term.strip().lower(): it for it in sorted_items}
        alternation = "|".join(re.escape(it.term.strip()) for it in sorted_items)
        if not alternation:
            continue
        rx = re.compile(rf"\b(?:{alternation})\b", re.IGNORECASE)
        for p in pages:
            page_no = int(p["page"])
            text = p.get("text") or ""
            for m in rx.finditer(text):
                matched = m.group(0)
                term_row = lookup.get(matched.lower())
                if term_row is None:
                    continue
                out.append(
                    {
                        "type": term_row.entity_type,
                        "text": matched,
                        "normalized": (term_row.canonical or matched).strip().lower(),
                        "confidence": 0.85,
                        "source": "dictionary",
                        "rule": f"dict:{dict_name}",
                        "page": page_no,
                        "start": m.start(),
                        "end": m.end(),
                        "canonical_code": term_row.canonical if dict_name == "aliases" else None,
                    }
                )
    return out
