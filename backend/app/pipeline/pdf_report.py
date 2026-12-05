"""A4 ReportLab PDF generator for case reports (spec §12.3)."""

from __future__ import annotations

import base64
import io
import uuid
from datetime import UTC, datetime
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.pipeline.summary import SUMMARY_DISCLAIMER


def build_case_pdf_bytes(
    *,
    org_name: str,
    report_id: uuid.UUID,
    case_code: str,
    case_title: str,
    generated_by_name: str,
    generated_by_role: str,
    branch_name: str,
    summary_data: dict[str, Any],
    people_rows: list[list[str]],
    flag_rows: list[list[str]],
    evidence_rows: list[list[str]],
    include: list[str],
    graph_png_b64: str | None = None,
) -> bytes:
    """Render an A4 PDF case report with ReportLab and return the raw bytes."""
    buf = io.BytesIO()
    now_str = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    styles = getSampleStyleSheet()

    def _on_page(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.grey)
        canvas.drawString(18 * mm, 12 * mm, f"Report {report_id} | {SUMMARY_DISCLAIMER[:85]}")
        canvas.drawRightString(A4[0] - 18 * mm, 12 * mm, f"Page {doc.page}")
        canvas.drawString(18 * mm, A4[1] - 12 * mm, f"{org_name}  |  CONFIDENTIAL  |  {case_code}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
        title=f"Case Report {case_code}",
    )

    story: list[Any] = [
        Paragraph(f"<b>{org_name} — CONFIDENTIAL CASE REPORT</b>", styles["Title"]),
        Spacer(1, 4 * mm),
        Paragraph(f"<b>Case:</b> {case_code} — {case_title}", styles["Normal"]),
        Paragraph(
            f"<b>Prepared by:</b> {generated_by_name} ({generated_by_role}, {branch_name}) at {now_str}",
            styles["Normal"],
        ),
        Paragraph(f"<b>Report ID:</b> {report_id}", styles["Normal"]),
        Paragraph(
            f"<i>Prepared from data visible to {generated_by_name} at {now_str}.</i>",
            styles["Normal"],
        ),
        Spacer(1, 6 * mm),
    ]

    if "summary" in include:
        for sec in summary_data.get("sections", []):
            story.append(Paragraph(f"<b>{sec['title']}</b>", styles["Heading2"]))
            for item in sec.get("items", []):
                story.append(Paragraph(f"• {item['text']}", styles["Normal"]))
            story.append(Spacer(1, 3 * mm))

    if "people" in include and people_rows:
        story.append(Paragraph("<b>People & Entities for Review</b>", styles["Heading2"]))
        tbl = Table([["Name", "Type", "Attention", "Reasons"]] + people_rows, repeatRows=1)
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                ]
            )
        )
        story.extend([tbl, Spacer(1, 4 * mm)])

    if "flags" in include and flag_rows:
        story.append(Paragraph("<b>Flagged Patterns</b>", styles["Heading2"]))
        tbl = Table([["Kind", "Subject", "Score", "Reason"]] + flag_rows, repeatRows=1)
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#fef3c7")),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                ]
            )
        )
        story.extend([tbl, Spacer(1, 4 * mm)])

    if "graph_image" in include and graph_png_b64:
        try:
            raw_b64 = graph_png_b64.split(",", 1)[-1]
            img_bytes = base64.b64decode(raw_b64)
            img = Image(io.BytesIO(img_bytes), width=165 * mm, height=95 * mm)
            story.append(Paragraph("<b>Network Graph Snapshot</b>", styles["Heading2"]))
            story.append(img)
            story.append(
                Paragraph(
                    "<i>Legend: Nodes sized by attention score; solid edges verified, dashed edges predicted/unverified.</i>",
                    styles["Normal"],
                )
            )
            story.append(Spacer(1, 4 * mm))
        except Exception:
            pass

    if "evidence_list" in include and evidence_rows:
        story.append(Paragraph("<b>Evidence List</b>", styles["Heading2"]))
        tbl = Table([["File", "Type", "Uploaded", "SHA-256 (12)"]] + evidence_rows, repeatRows=1)
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                ]
            )
        )
        story.extend([tbl, Spacer(1, 4 * mm)])

    story.append(Spacer(1, 6 * mm))
    story.append(Paragraph(f"<i>{SUMMARY_DISCLAIMER}</i>", styles["Normal"]))

    doc.build(story, onFirstPage=_on_page, onLaterPages=_on_page)
    return buf.getvalue()
