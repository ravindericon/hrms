"""Report registry. A new report = one function decorated with @report(...) returning a ReportResult;
exporters (JSON/Excel/PDF) are generic, so no new subsystem is needed (more report types will be requested)."""
import io
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Callable

from openpyxl import Workbook
from openpyxl.styles import Font
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


@dataclass
class ReportResult:
    columns: list[str]
    rows: list[list]
    summary: dict = field(default_factory=dict)


@dataclass
class ReportDef:
    key: str
    title: str
    description: str
    params: list[str]          # which of station_id, from, to, period are meaningful
    fn: Callable


REGISTRY: dict[str, ReportDef] = {}


def report(key: str, title: str, description: str, params: list[str]):
    def deco(fn):
        REGISTRY[key] = ReportDef(key, title, description, params, fn)
        return fn
    return deco


def _cell(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat(sep=" ", timespec="minutes") if isinstance(v, datetime) else v.isoformat()
    return "" if v is None else v


def to_json(defn: ReportDef, res: ReportResult) -> dict:
    return {"key": defn.key, "title": defn.title, "columns": res.columns, "rows": [[_cell(c) for c in r] for r in res.rows],
            "summary": res.summary}


def to_xlsx(defn: ReportDef, res: ReportResult) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = defn.key[:31]
    ws.append([defn.title])
    ws["A1"].font = Font(bold=True, size=14)
    for k, v in res.summary.items():
        ws.append([str(k), _cell(v)])
    ws.append([])
    ws.append(res.columns)
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    for r in res.rows:
        ws.append([_cell(c) for c in r])
    for i, col in enumerate(ws.columns, start=1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = min(40, max(12, *(len(str(c.value or "")) + 2 for c in col)))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_pdf(defn: ReportDef, res: ReportResult) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24)
    styles = getSampleStyleSheet()
    cell_style = styles["BodyText"]
    cell_style.fontSize = 7
    cell_style.leading = 8.5
    els = [Paragraph(defn.title, styles["Title"])]
    if res.summary:
        els.append(Paragraph(" | ".join(f"{k}: {_cell(v)}" for k, v in res.summary.items()), styles["Normal"]))
        els.append(Spacer(1, 8))
    if res.rows:
        data = [[Paragraph(f"<b>{c}</b>", cell_style) for c in res.columns]]
        data += [[Paragraph(str(_cell(c)).replace("&", "&amp;").replace("<", "&lt;"), cell_style) for c in r] for r in res.rows]
        t = Table(data, repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey), ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                               ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        els.append(t)
    else:
        els.append(Paragraph("No data for the selected filters.", styles["BodyText"]))
    doc.build(els)
    return buf.getvalue()


from app.reports import definitions  # noqa: E402,F401  (registers reports)
