"""Generate a minimal synthetic complaint PDF with named fictional entities (spec §15)."""

from __future__ import annotations

import argparse
from pathlib import Path


def _escape_pdf_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_minimal_pdf(lines: list[str]) -> bytes:
    stream_lines = ["BT", "/F1 11 Tf", "50 760 Td", "15 TL"]
    for idx, line in enumerate(lines):
        escaped = _escape_pdf_text(line)
        if idx == 0:
            stream_lines.append(f"({escaped}) Tj")
        else:
            stream_lines.append(f"T* ({escaped}) Tj")
    stream_lines.append("ET")
    stream_data = "\n".join(stream_lines).encode("latin-1")

    objects: list[bytes] = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n"
        ),
        (
            f"4 0 obj\n<< /Length {len(stream_data)} >>\nstream\n".encode("ascii")
            + stream_data
            + b"\nendstream\nendobj\n"
        ),
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]

    header = b"%PDF-1.4\n"
    offsets: list[int] = []
    body = bytearray()
    cursor = len(header)
    for obj in objects:
        offsets.append(cursor)
        body.extend(obj)
        cursor += len(obj)

    xref_offset = cursor
    xref = [f"xref\n0 {len(objects) + 1}\n", "0000000000 65535 f \n"]
    for off in offsets:
        xref.append(f"{off:010d} 00000 n \n")
    trailer = (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n"
    )
    return header + bytes(body) + "".join(xref).encode("ascii") + trailer.encode("ascii")


def generate_complaint_pdf(out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "SYNTHETIC DEMO COMPLAINT REPORT (FICTIONAL DATA ONLY)",
        "Case Reference: DEMO-CASE-001",
        "",
        "Complainant Demo Person 012 (+919000000012, account DEMOACC0012) reported",
        "suspicious transfers involving Demo Person 001 (+919000000001, account DEMOACC0001,",
        "vehicle MH00TEST0001) and Demo Person 002 (+919000000002, vehicle MH00TEST0002).",
        "",
        "Further review links Demo Person 011 (+919000000011, account DEMOACC0011,",
        "vehicle MH00TEST0011) as the intermediary contacting Demo Person 006",
        "(+919000000006, account DEMOACC0006) and Demo Person 007 (+919000000007).",
        "",
        "All names, phone numbers, accounts, and vehicle numbers above are fictional.",
    ]
    out_path.write_bytes(_build_minimal_pdf(lines))
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic complaint PDF.")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("devtools/fixtures/generated/complaint.pdf"),
    )
    args = parser.parse_args()
    path = generate_complaint_pdf(args.out)
    print(f"Generated synthetic complaint PDF -> {path}")


if __name__ == "__main__":
    main()
