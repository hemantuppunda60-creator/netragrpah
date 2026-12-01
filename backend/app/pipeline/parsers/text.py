"""Plain-text evidence parser (spec §10.3)."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def parse_text_file(path: Path) -> dict[str, Any]:
    """Decode a text file using UTF-8 with common fallbacks."""
    raw_bytes = path.read_bytes()
    text_val: str | None = None
    warnings: list[str] = []
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text_val = raw_bytes.decode(enc)
            if enc not in ("utf-8-sig", "utf-8"):
                warnings.append(f"Decoded using fallback encoding {enc}")
            break
        except UnicodeDecodeError:
            continue
    if text_val is None:
        text_val = raw_bytes.decode("utf-8", errors="replace")
        warnings.append("Decoded with replacement characters")

    return {
        "pages": [{"page": 1, "text": text_val, "ocr": False, "ocr_confidence": None}],
        "tables": [],
        "warnings": warnings,
    }
