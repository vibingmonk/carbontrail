"""Turn uploaded files into located evidence chunks.

Every chunk gets a stable id (D<doc>-C<n>), a human-readable location the model
can cite, and a structured `ref` the UI uses to render the document preview and
highlight exactly where a value came from. Deterministic code, no AI: this is
what makes evidence checkable.
"""
from __future__ import annotations

import base64
import datetime as dt
from pathlib import Path

from .models import Chunk, ParsedDoc

SUPPORTED = {".xlsx", ".xlsm", ".xls", ".pptx", ".docx", ".pdf", ".txt", ".csv", ".md"}
MAX_IMAGE_PAGES = 10  # scanned/visual PDF pages sent to the model as images
MAX_SHEET_ROWS = 2000


class _Builder:
    def __init__(self, index: int, file: str, file_type: str):
        self.doc = ParsedDoc(index=index, file=file, file_type=file_type, chunks=[])

    def add(self, location: str, text: str, kind: str = "text", ref: dict | None = None) -> str | None:
        text = str(text).strip() if kind in ("table_row", "chart") else " ".join(str(text).split())
        if not text:
            return None
        cid = f"D{self.doc.index}-C{len(self.doc.chunks) + 1}"
        self.doc.chunks.append(
            Chunk(id=cid, doc_index=self.doc.index, file=self.doc.file,
                  location=location, text=text, kind=kind, ref=ref or {})
        )
        return cid


def _fmt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float):
        return f"{v:.6g}" if abs(v) < 1e15 else str(v)
    if isinstance(v, (dt.datetime, dt.date)):
        return v.date().isoformat() if isinstance(v, dt.datetime) else v.isoformat()
    return str(v).strip()


def _is_num(v: str) -> bool:
    try:
        float(v.replace(",", ""))
        return True
    except ValueError:
        return False


# ---------------------------------------------------------------- Excel
def _is_year(v: str) -> bool:
    try:
        f = float(v)
    except ValueError:
        return False
    return f.is_integer() and 1900 <= f <= 2100


def _excel_sheets(path: Path):
    """Yield (sheet title, rows of raw values) for .xlsx/.xlsm (openpyxl) and legacy .xls (xlrd)."""
    if path.suffix.lower() == ".xls":
        import xlrd

        book = xlrd.open_workbook(str(path))
        for sh in book.sheets():
            yield sh.name, (sh.row_values(r) for r in range(sh.nrows))
        return
    import openpyxl

    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    try:
        for ws in wb.worksheets:
            yield ws.title, ws.iter_rows(values_only=True)
    finally:
        wb.close()


def _parse_excel(path: Path, b: _Builder) -> None:
    from openpyxl.utils import get_column_letter

    for title, rows in _excel_sheets(path):
        header: str | None = None   # latest header row, e.g. "A=Indicator, B=2021, C=2020"
        section: str | None = None  # latest heading row, e.g. "GHG emissions (Kilotonnes of GHG)"
        for r_idx, row in enumerate(rows, start=1):
            if r_idx > MAX_SHEET_ROWS:
                b.doc.warnings.append(f"Sheet '{title}' truncated at {MAX_SHEET_ROWS} rows.")
                break
            cells = [(get_column_letter(c_idx), _fmt(v)) for c_idx, v in enumerate(row, start=1)]
            cells = [(col, v) for col, v in cells if v != ""]
            if not cells:
                continue
            text = " | ".join(f"{col}{r_idx}: {v}" for col, v in cells)
            values = [v for _, v in cells]
            # Header row: text label(s) plus text or year columns ("Indicator | 2021 | 2020 | 2019",
            # or a 2-cell "Scope 3 Emissions (t CO2e) | 2021"). Re-detected whenever a new one
            # appears, so each table on a sheet keeps its own columns and a stale unit never leaks on.
            all_text_or_year = all(not _is_num(v) or _is_year(v) for v in values)
            is_header = not _is_num(values[0]) and all_text_or_year and (
                len(cells) >= 3 or (len(cells) == 2 and _is_year(values[1])))
            # Heading row: one short text cell, often carrying the unit for the rows below.
            is_heading = len(cells) == 1 and not _is_num(values[0]) and len(values[0]) <= 100
            if is_header:
                header, section = ", ".join(f"{col}={v}" for col, v in cells), None
            elif is_heading:
                section = values[0]
            else:
                context = [f"section: {section}"] if section else []
                if header:
                    context.append(f"columns: {header}")
                if context:
                    text += f"    ({'; '.join(context)})"
            b.add(f"Sheet '{title}', row {r_idx}", text, kind="table_row",
                  ref={"sheet": title, "row": r_idx, "cells": dict(cells)})


# ---------------------------------------------------------------- PowerPoint
def _parse_pptx(path: Path, b: _Builder) -> None:
    from pptx import Presentation

    prs = Presentation(str(path))
    for s_idx, slide in enumerate(prs.slides, start=1):
        title_shape = slide.shapes.title
        title = title_shape.text_frame.text.strip() if title_shape is not None and title_shape.has_text_frame else ""
        loc = f"Slide {s_idx}" + (f" ('{title}')" if title else "")
        if title:
            b.add(loc, title, ref={"slide": s_idx, "role": "title"})
        table_no = [0]
        for shape in slide.shapes:
            if title_shape is not None and shape.shape_id == title_shape.shape_id:
                continue
            _pptx_shape(shape, loc, s_idx, b, table_no)
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            b.add(f"{loc}, speaker notes", slide.notes_slide.notes_text_frame.text,
                  ref={"slide": s_idx, "role": "notes"})
    b.doc.page_count = len(prs.slides)


def _pptx_shape(shape, loc: str, s_idx: int, b: _Builder, table_no: list[int]) -> None:
    if shape.shape_type == 6 and hasattr(shape, "shapes"):  # group
        for s in shape.shapes:
            _pptx_shape(s, loc, s_idx, b, table_no)
        return
    if getattr(shape, "has_table", False) and shape.has_table:
        table_no[0] += 1
        for r_idx, row in enumerate(shape.table.rows, start=1):
            cells = [c.text.strip() for c in row.cells]
            b.add(f"{loc}, table row {r_idx}", " | ".join(cells), kind="table_row",
                  ref={"slide": s_idx, "role": "table", "table": table_no[0], "row": r_idx, "cells": cells})
        return
    if getattr(shape, "has_chart", False) and shape.has_chart:
        chart = shape.chart
        ctitle = chart.chart_title.text_frame.text if chart.has_title and chart.chart_title.has_text_frame else ""
        lines = [f"Chart: {ctitle or 'untitled chart'}"]
        data: dict = {"title": ctitle, "categories": [], "series": []}
        try:
            data["categories"] = [str(c) for c in chart.plots[0].categories]
            for plot in chart.plots:
                for series in plot.series:
                    vals = [v for v in series.values]
                    data["series"].append({"name": series.name, "values": vals})
                    pairs = ", ".join(f"{c}={_fmt(v)}" for c, v in zip(data["categories"], vals))
                    lines.append(f"Series '{series.name}': {pairs}")
        except Exception:  # noqa: BLE001 - chart XML varies a lot
            lines.append("(chart data could not be read)")
        b.add(f"{loc}, chart", "\n".join(lines), kind="chart", ref={"slide": s_idx, "role": "chart", "chart": data})
        return
    if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
        for para in shape.text_frame.paragraphs:
            b.add(loc, "".join(r.text for r in para.runs),
                  ref={"slide": s_idx, "role": "body", "level": para.level})


# ---------------------------------------------------------------- Word
def _parse_docx(path: Path, b: _Builder) -> None:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    d = docx.Document(str(path))
    heading = ""
    p_idx = t_idx = 0
    for el in d.element.body.iterchildren():
        tag = el.tag.split("}")[-1]
        if tag == "p":
            p_idx += 1
            p = Paragraph(el, d)
            style = (p.style.name if p.style is not None else "").lower()
            role = "title" if style == "title" else "heading" if style.startswith("heading") else "body"
            if role != "body":
                heading = p.text.strip()
            loc = f"Paragraph {p_idx}" + (f" (section '{heading}')" if heading and role == "body" else "")
            b.add(loc, p.text, ref={"para": p_idx, "role": role})
        elif tag == "tbl":
            t_idx += 1
            t = Table(el, d)
            for r_idx, row in enumerate(t.rows, start=1):
                cells: list[str] = []
                for c in row.cells:
                    txt = c.text.strip()
                    if not cells or cells[-1] != txt:  # merged cells repeat
                        cells.append(txt)
                b.add(f"Table {t_idx}, row {r_idx}" + (f" (section '{heading}')" if heading else ""),
                      " | ".join(cells), kind="table_row", ref={"table": t_idx, "row": r_idx, "cells": cells})


# ---------------------------------------------------------------- PDF
def _parse_pdf(path: Path, b: _Builder) -> None:
    import pymupdf as fitz

    pdf = fitz.open(str(path))
    b.doc.page_count = len(pdf)
    for p_idx, page in enumerate(pdf, start=1):
        pw, ph = page.rect.width, page.rect.height
        base = {"page": p_idx, "pw": pw, "ph": ph}
        text_len = 0
        table_bboxes = []
        try:
            for t_i, tab in enumerate(page.find_tables().tables, start=1):
                table_bboxes.append(fitz.Rect(tab.bbox))
                for r_idx, (row, row_obj) in enumerate(zip(tab.extract(), tab.rows), start=1):
                    cells = [" ".join(str(c or "").split()) for c in row]
                    if any(cells):
                        b.add(f"Page {p_idx}, table {t_i} row {r_idx}", " | ".join(cells), kind="table_row",
                              ref={**base, "bbox": list(row_obj.bbox)})
                        text_len += sum(len(c) for c in cells)
        except Exception:  # noqa: BLE001
            pass
        for block in page.get_text("blocks"):
            x0, y0, x1, y1, txt = block[:5]
            if any(fitz.Rect(x0, y0, x1, y1).intersects(tb) for tb in table_bboxes):
                continue
            if b.add(f"Page {p_idx}", txt, ref={**base, "bbox": [x0, y0, x1, y1]}):
                text_len += len(txt)
        if text_len < 80 and len(b.doc.images) < MAX_IMAGE_PAGES:
            pix = page.get_pixmap(dpi=110)
            cid = b.add(f"Page {p_idx} (image)", f"[Image of page {p_idx}; read values directly from the image]",
                        kind="image", ref={**base, "bbox": [0, 0, pw, ph]})
            b.doc.images.append({"chunk_id": cid, "media_type": "image/png",
                                 "data": base64.standard_b64encode(pix.tobytes("png")).decode()})
            b.doc.warnings.append(f"Page {p_idx} has little text; sent as image (evidence cannot be auto-verified).")
    pdf.close()


def _parse_text(path: Path, b: _Builder) -> None:
    for i, line in enumerate(path.read_text(errors="replace").splitlines(), start=1):
        b.add(f"Line {i}", line, kind="table_row" if path.suffix == ".csv" else "text", ref={"line": i})


def parse_file(path: Path, index: int, display_name: str | None = None) -> ParsedDoc:
    ext = path.suffix.lower()
    b = _Builder(index, display_name or path.name, ext.lstrip("."))
    if ext not in SUPPORTED:
        b.doc.warnings.append(f"Unsupported file type {ext}; skipped.")
        return b.doc
    try:
        {".xlsx": _parse_excel, ".xlsm": _parse_excel, ".xls": _parse_excel, ".pptx": _parse_pptx, ".docx": _parse_docx,
         ".pdf": _parse_pdf}.get(ext, _parse_text)(path, b)
    except Exception as e:  # noqa: BLE001 - a broken file shouldn't kill the submission
        b.doc.warnings.append(f"Could not fully parse {b.doc.file}: {e}")
    if not b.doc.chunks:
        b.doc.warnings.append(f"No readable content found in {b.doc.file}.")
    return b.doc


def render_for_model(docs: list[ParsedDoc]) -> str:
    """Serialize all evidence chunks into the text block the model reads."""
    out = []
    for d in docs:
        out.append(f'<document index="{d.index}" file="{d.file}" type="{d.file_type}">')
        for c in d.chunks:
            text = c.text.replace("\n", " / ") if c.kind == "chart" else c.text
            out.append(f"[{c.id}] ({c.location}) {text}")
        out.append("</document>")
    return "\n".join(out)
