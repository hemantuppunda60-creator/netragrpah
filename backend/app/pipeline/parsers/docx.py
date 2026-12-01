"""DOCX evidence parser (spec §10.3)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from docx import Document


class DocxParseError(Exception):
    """Raised when a DOCX file cannot be read."""


def parse_docx_file(path: Path) -> dict[str, Any]:
    """Extract paragraphs in order and tables as pipe-joined rows."""
    try:
        doc = Document(str(path))
    except Exception as exc:
        raise DocxParseError(f"Could not open DOCX: {exc}") from exc

    parts: list[str] = []
    for para in doc.paragraphs:
        t = para.text.strip()
        if t:
            parts.append(t)

    tables_out: list[dict[str, Any]] = []
    for t_idx, table in enumerate(doc.tables):
        rows_data: list[list[str]] = []
        for row in table.rows:
            cells = [c.text.strip().replace("\n", " ") for c in row.cells]
            rows_data.append(cells)
            parts.append(" | ".join(cells))
        if rows_data:
            columns = rows_data[0]
            data_rows = rows_data[1:]
            sample_rows = [
                {columns[i] if i < len(columns) else f"col_{i}": val for i, val in enumerate(r)}
                for r in data_rows[:20]
            ]
            tables_out.append(
                {
                    "sheet": f"table_{t_idx + 1}",
                    "columns": columns,
                    "row_count": len(data_rows),
                    "sample_rows": sample_rows,
                }
            )

    full_text = "\n".join(parts)
    return {
        "pages": [{"page": 1, "text": full_text, "ocr": False, "ocr_confidence": None}],
        "tables": tables_out,
        "warnings": [],
    }
