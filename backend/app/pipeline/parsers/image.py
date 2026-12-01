"""Image evidence parser with Tesseract OCR and EXIF GPS extraction (spec §10.3)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytesseract
from PIL import ExifTags, Image


class ImageParseError(Exception):
    """Raised when an image file cannot be opened."""


def _dms_to_deg(dms: Any, ref: str) -> float | None:
    try:
        d = float(dms[0])
        m = float(dms[1])
        s = float(dms[2])
        deg = d + m / 60.0 + s / 3600.0
        if ref in ("S", "W"):
            deg = -deg
        return round(deg, 6)
    except Exception:
        return None


def _extract_exif_gps(img: Image.Image) -> tuple[float, float] | None:
    try:
        exif = img.getexif()
        if not exif:
            return None
        gps_ifd = exif.get_ifd(0x8825)
        if not gps_ifd:
            return None
        gps_tags = {ExifTags.GPSTAGS.get(k, k): v for k, v in gps_ifd.items()}
        lat = _dms_to_deg(gps_tags.get("GPSLatitude"), gps_tags.get("GPSLatitudeRef", "N"))
        lng = _dms_to_deg(gps_tags.get("GPSLongitude"), gps_tags.get("GPSLongitudeRef", "E"))
        if lat is not None and lng is not None:
            return lat, lng
    except Exception:
        return None
    return None


def ocr_pil_image(img: Image.Image, langs: str = "eng") -> tuple[str, float | None]:
    """Run Tesseract OCR on a PIL image and return (text, average_confidence)."""
    data = pytesseract.image_to_data(img, lang=langs, output_type=pytesseract.Output.DICT)
    words: list[str] = []
    confs: list[float] = []
    for txt, conf in zip(data.get("text", []), data.get("conf", []), strict=False):
        t = (txt or "").strip()
        if t:
            words.append(t)
        try:
            c = float(conf)
            if c >= 0:
                confs.append(c / 100.0)
        except (TypeError, ValueError):
            pass
    avg_conf = round(sum(confs) / len(confs), 3) if confs else None
    return " ".join(words), avg_conf


def parse_image_file(
    path: Path,
    *,
    ocr_enabled: bool = True,
    tesseract_langs: str = "eng",
) -> dict[str, Any]:
    """Run Tesseract OCR on image and extract EXIF GPS coordinates if present."""
    try:
        img = Image.open(path)
        img.load()
    except Exception as exc:
        raise ImageParseError(f"Could not open image: {exc}") from exc

    gps = _extract_exif_gps(img)
    text = ""
    ocr_conf: float | None = None
    warnings: list[str] = []

    if ocr_enabled:
        try:
            text, ocr_conf = ocr_pil_image(img, tesseract_langs)
            if ocr_conf is not None and ocr_conf < 0.6:
                warnings.append(f"Low OCR confidence ({ocr_conf:.2f})")
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"OCR failed: {exc}")

    location_events: list[dict[str, Any]] = []
    if gps is not None:
        location_events.append(
            {
                "kind": "sighting",
                "label": path.name,
                "lat": gps[0],
                "lng": gps[1],
            }
        )

    return {
        "pages": [{"page": 1, "text": text, "ocr": ocr_enabled, "ocr_confidence": ocr_conf}],
        "tables": [],
        "location_events": location_events,
        "warnings": warnings,
    }
