"""Canonical text and identifier normalisation helpers (spec §6.1)."""

from __future__ import annotations

import hashlib
import re
import unicodedata

from sqlalchemy import text
from sqlalchemy.orm import Session


def normalise_name(value: str) -> str:
    """Lower-case, trim, strip accents, and collapse whitespace."""
    nfkd = unicodedata.normalize("NFKD", value.strip())
    stripped = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", stripped).strip().lower()


def normalise_phone(value: str, default_cc: str = "+91") -> str:
    """Normalise a phone number to canonical E.164 (e.g. +919876543210)."""
    cleaned = re.sub(r"[\s\-\(\)]", "", value.strip())
    if cleaned.startswith("00"):
        cleaned = "+" + cleaned[2:]
    if cleaned.startswith("+"):
        digits = re.sub(r"\D", "", cleaned[1:])
        return f"+{digits}"
    digits = re.sub(r"\D", "", cleaned)
    if len(digits) == 10:
        return f"{default_cc}{digits}"
    if len(digits) == 11 and digits.startswith("0"):
        return f"{default_cc}{digits[1:]}"
    if len(digits) == 12 and digits.startswith("91"):
        return f"+{digits}"
    return f"+{digits}" if digits else value.strip()


def normalise_vehicle(value: str) -> str:
    """Upper-case with no spaces or dashes (e.g. KA01AB1234)."""
    return re.sub(r"[\s\-]", "", value.strip()).upper()


def normalise_bank_account(value: str) -> str:
    """Digits only for account numbers; lower-case for UPI IDs."""
    s = value.strip()
    if "@" in s:
        return s.lower()
    digits = re.sub(r"\D", "", s)
    return digits if digits else s.lower()


def normalise_identifier(kind: str, raw_value: str) -> str:
    """Normalise an identifier according to its kind (spec §6.1 & §6.5)."""
    if kind == "phone":
        return normalise_phone(raw_value)
    if kind == "vehicle":
        return normalise_vehicle(raw_value)
    if kind == "bank_account":
        return normalise_bank_account(raw_value)
    if kind == "email":
        return raw_value.strip().lower()
    if kind == "id_document":
        # Never store the raw ID document number in normalized_value
        canonical = re.sub(r"[\s\-]", "", raw_value.strip()).upper()
        return hashlib.sha256(canonical.encode()).hexdigest()
    return raw_value.strip().lower()


def mask_value(raw_value: str) -> str:
    """Mask a sensitive identifier showing only the last 4 characters."""
    s = raw_value.strip()
    if len(s) <= 4:
        return "****"
    return ("*" * max(4, len(s) - 4)) + s[-4:]


def next_person_code(db: Session) -> str:
    """Atomically increment the 'person' counter and return P-0000001."""
    val = db.execute(text("""
            INSERT INTO counters (key, value) VALUES ('person', 1)
            ON CONFLICT (key) DO UPDATE SET value = counters.value + 1
            RETURNING value
            """)).scalar_one()
    return f"P-{int(val):07d}"
