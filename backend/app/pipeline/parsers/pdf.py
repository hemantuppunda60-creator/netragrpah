"""PDF evidence parser with PyMuPDF and Tesseract OCR fallback (spec §10.3)."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF
from PIL import Image

from app.pipeline.parsers.image import ocr_pil_image


class PdfParseError(Exception):
    """Raised when a PDF is corrupt or password-protected."""


def _ocr_pixmap(pix: fitz.Pixmap, langs: str) -> tuple[str, float | None]:
    img = Image.open(io.BytesIO(pix.tobytes("png")))
    return ocr_pil_image(img, langs)


def parse_pdf_file(
    path: Path,
    *,
    ocr_enabled: bool = True,
    tesseract_langs: str = "eng",
) -> dict[str, Any]:
    """Extract per-page text from PDF; fall back to 200-dpi OCR when < 30 chars."""
    try:
        doc = fitz.open(str(path))
    except Exception as exc:
        raise PdfParseError(f"Could not open PDF: {exc}") from exc

    if doc.needs_pass:
        doc.close()
        raise PdfParseError("Password-protected PDF cannot be parsed.")

    pages: list[dict[str, Any]] = []
    warnings: list[str] = []

    try:
        for idx in range(len(doc)):
            page = doc[idx]
            text = (page.get_text("text") or "").strip()
            used_ocr = False
            ocr_conf: float | None = None

            if len(text) < 30 and ocr_enabled:
                pix = page.get_pixmap(dpi=200)
                try:
                    ocr_text, ocr_conf = _ocr_pixmap(pix, tesseract_langs)
                    if ocr_text.strip():
                        text = ocr_text.strip()
                    used_ocr = True
                    if ocr_conf is not None and ocr_conf < 0.6:
                        warnings.append(f"Page {idx + 1}: low OCR confidence ({ocr_conf:.2f})")
                except Exception as exc:  # noqa: BLE001
                    warnings.append(f"Page {idx + 1}: OCR failed ({exc})")

            pages.append(
                {
                    "page": idx + 1,
                    "text": text,
                    "ocr": used_ocr,
                    "ocr_confidence": ocr_conf,
                }
            )
    finally:
        doc.close()

    return {"pages": pages, "tables": [], "warnings": warnings}
