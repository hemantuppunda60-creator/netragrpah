"""Cleaning and normalisation functions for ingestion (spec §10.4)."""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from dateutil import parser as dateutil_parser

_VEHICLE_STD_RE = re.compile(r"^[A-Z]{2}\d{1,2}[A-Z]{0,3}\d{4}$")
_VEHICLE_BH_RE = re.compile(r"^\d{2}BH\d{4}[A-Z]{1,2}$")
_UPI_RE = re.compile(r"^[a-z0-9.\-_]{2,}@[a-z]{2,}$")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def normalize_text(raw: str) -> str:
    """Unicode NFKC, replace NBSP, collapse spaces, preserve line breaks, fix hyphen splits."""
    if not raw:
        return ""
    s = unicodedata.normalize("NFKC", raw)
    s = s.replace("\u00a0", " ")
    s = _CONTROL_CHARS_RE.sub("", s)
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    # Fix hyphenated line-break splits like "inves-\ntigation" -> "investigation"
    s = re.sub(r"([A-Za-z])-\n([A-Za-z])", r"\1\2", s)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in s.split("\n")]
    return "\n".join(lines).strip()


def phone_e164(raw: str, default_cc: str = "91") -> str | None:
    """Normalise phone to E.164 or return None if invalid (spec §10.4)."""
    if not raw:
        return None
    cc = default_cc.lstrip("+")
    cleaned = re.sub(r"[\s\-\(\)]", "", raw.strip())
    if cleaned.startswith("+"):
        d = re.sub(r"\D", "", cleaned[1:])
        return f"+{d}" if 7 <= len(d) <= 15 else None
    d = re.sub(r"\D", "", cleaned)
    if len(d) == 12 and d.startswith(cc):
        return f"+{d}"
    if len(d) == 11 and d.startswith("0"):
        return f"+{cc}{d[1:]}"
    if len(d) == 10:
        return f"+{cc}{d}"
    return None


def vehicle_plate(raw: str) -> str | None:
    """Upper-case, strip non-alphanumerics, validate Indian standard or BH plate."""
    if not raw:
        return None
    cleaned = re.sub(r"[^A-Za-z0-9]", "", raw).upper()
    if _VEHICLE_STD_RE.match(cleaned) or _VEHICLE_BH_RE.match(cleaned):
        return cleaned
    return None


def digits(raw: str) -> str | None:
    """Keep digits only; account numbers must be 9-18 digits."""
    if not raw:
        return None
    d = re.sub(r"\D", "", raw)
    if 9 <= len(d) <= 18:
        return d
    return None


def upi_vpa(raw: str) -> str | None:
    """Lower-case and validate UPI VPA format."""
    if not raw:
        return None
    s = raw.strip().lower()
    return s if _UPI_RE.match(s) else None


def normalize_name(
    raw: str,
    *,
    honorifics: set[str] | None = None,
    name_variants: dict[str, str] | None = None,
) -> str:
    """NFKD, strip accents, lower-case, remove punctuation, drop honorifics, map variants."""
    if not raw:
        return ""
    nfkd = unicodedata.normalize("NFKD", raw)
    no_accents = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^\w\s]", " ", no_accents.lower())
    tokens = [t for t in cleaned.split() if t]
    hon = honorifics or set()
    variants = name_variants or {}
    out: list[str] = []
    for tok in tokens:
        if tok in hon:
            continue
        out.append(variants.get(tok, tok))
    return " ".join(out)


def parse_datetime(
    raw: str,
    *,
    dayfirst: bool = True,
    tz: str = "Asia/Kolkata",
) -> datetime | None:
    """Parse datetime string with configured timezone and return UTC datetime."""
    if not raw or not str(raw).strip():
        return None
    try:
        dt = dateutil_parser.parse(str(raw).strip(), dayfirst=dayfirst)
    except (ValueError, OverflowError, TypeError):
        return None
    if dt.tzinfo is None:
        try:
            dt = dt.replace(tzinfo=ZoneInfo(tz))
        except Exception:
            dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def parse_amount(raw: str | int | float | Decimal) -> Decimal | None:
    """Strip currency words/symbols and Indian/Western commas; return 2-place Decimal."""
    if raw is None:
        return None
    if isinstance(raw, Decimal):
        return raw.quantize(Decimal("0.01"))
    if isinstance(raw, (int, float)):
        return Decimal(str(raw)).quantize(Decimal("0.01"))
    s = str(raw).strip()
    if not s:
        return None
    s = re.sub(r"(?i)\b(?:rs\.|rs|inr|usd)", "", s)
    s = s.replace("₹", "").replace("$", "").replace(",", "").strip()
    try:
        return Decimal(s).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def mask_value(kind: str, value: str) -> str:
    """Mask sensitive value keeping only the last 4 characters visible."""
    s = (value or "").strip()
    if len(s) <= 4:
        return "****"
    return ("*" * max(4, len(s) - 4)) + s[-4:]
