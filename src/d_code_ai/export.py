"""Excel export of all saved reports: one row per match, with the listing links clickable."""

from __future__ import annotations

import io
import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from .config import settings

COLUMNS = ("Design_no", "Suspect_Name", "Image_URL", "Listing_Page", "Match %")
WIDTHS = (14, 48, 70, 70, 11)


def report_rows(reports_dir: Path | None = None) -> list[tuple[str, str, str, str, float | None]]:
    """(design no., suspect name, image URL, listing page, match %) for every match in every saved report,
    newest first."""
    root = reports_dir or settings.reports_dir
    rows = []
    for d in sorted((d for d in root.iterdir() if (d / "results.json").exists()), reverse=True) if root.exists() else []:
        try:  # utf-8-sig: also accepts a file re-saved by an editor that adds a byte-order mark
            results = json.loads((d / "results.json").read_text(encoding="utf-8-sig"))
        except ValueError:
            continue  # a damaged report must not break the whole export
        for r in results:
            s = r.get("suspect", {})
            rows.append((r.get("design_id", ""), s.get("title") or s.get("suspect_id", ""),
                         s.get("source_url", ""), s.get("page_url", ""), r.get("final_score")))
    return rows


def reports_workbook(reports_dir: Path | None = None) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Reports"
    ws.append(COLUMNS)
    head_fill = PatternFill("solid", fgColor="272E55")  # navy, like the app
    for cell, width in zip(ws[1], WIDTHS):
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = head_fill
        cell.alignment = Alignment(vertical="center")
        ws.column_dimensions[cell.column_letter].width = width
    link = Font(color="1F3FAE", underline="single")
    for row in report_rows(reports_dir):
        ws.append(row)
        for cell in ws[ws.max_row][2:4]:  # Image_URL, Listing_Page -> clickable
            if str(cell.value).startswith(("http://", "https://")):
                cell.hyperlink = cell.value
                cell.font = link
        match = ws[ws.max_row][4]  # a real number (sortable / filterable), shown as e.g. 97.1
        match.number_format = "0.0"
        match.alignment = Alignment(horizontal="right")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
