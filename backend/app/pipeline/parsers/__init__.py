"""Unified parser dispatch by file extension (spec §10.3)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.pipeline.parsers.docx import DocxParseError, parse_docx_file
from app.pipeline.parsers.image import ImageParseError, parse_image_file
from app.pipeline.parsers.pdf import PdfParseError, parse_pdf_file
from app.pipeline.parsers.tabular import TabularParseError, parse_tabular_file
from app.pipeline.parsers.text import parse_text_file


class ParseError(Exception):
    """Non-retryable parse failure for evidence ingestion."""


def parse_evidence_file(
    path: Path,
    *,
    filename: str,
    doc_type: str,
    file_label: str | None = None,
    ocr_enabled: bool = True,
    tesseract_langs: str = "eng",
    default_cc: str = "91",
    tz: str = "Asia/Kolkata",
) -> dict[str, Any]:
    """Dispatch to the appropriate parser based on file extension."""
    ext = Path(filename).suffix.lower()
    try:
        if ext == ".pdf":
            return parse_pdf_file(path, ocr_enabled=ocr_enabled, tesseract_langs=tesseract_langs)
        if ext == ".docx":
            return parse_docx_file(path)
        if ext == ".txt":
            return parse_text_file(path)
        if ext in (".jpg", ".jpeg", ".png"):
            return parse_image_file(path, ocr_enabled=ocr_enabled, tesseract_langs=tesseract_langs)
        if ext in (".mp4", ".mov", ".avi", ".mkv", ".webm"):
            size_bytes = path.stat().st_size if path.exists() else 0
            label_desc = file_label or doc_type or "cctv_footage"
            return {
                "pages": [
                    {
                        "page": 1,
                        "text": f"CCTV Video Evidence: {filename} ({label_desc}), size={size_bytes} bytes.",
                    }
                ],
                "row_count": 0,
                "tables": [],
            }
        if ext in (".csv", ".xlsx", ".xls", ".json"):
            return parse_tabular_file(
                path,
                doc_type=doc_type,
                file_label=file_label,
                default_cc=default_cc,
                tz=tz,
            )
    except (PdfParseError, DocxParseError, ImageParseError, TabularParseError) as exc:
        raise ParseError(str(exc)) from exc

    raise ParseError(f"Unsupported file type: {ext}")
