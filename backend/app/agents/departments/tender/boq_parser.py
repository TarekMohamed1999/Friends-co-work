"""T1 BOQ parser (agent spec docs/agents/tender-boq-parser.md). Spreadsheets (XLSX, XLS, ODS, CSV) and PDFs with a text layer, all by code.

The numbers are read by the ported parser, never by a model. The agent asks the engineer only what code cannot decide: which sheet is the
BOQ when there are several, and what an ERP unit is for a BOQ unit with no match (one question per distinct unit, M-24). A PDF page with a
text layer is read by code (`pdf_tables`, same line rules, exact numbers); pages without text are listed as not read until the scan step exists."""

import asyncio

from pydantic import BaseModel

from app.agents.base import AgentDefinition
from app.agents.context import AgentContext
from app.agents.departments.tender import uom
from app.agents.departments.tender.boq_sheet import BoqLine, boq_sheet_names, parse_boq, parse_boq_pdf
from app.agents.departments.tender.erp_reads import V1, is_session_error, read_templates
from app.agents.departments.tender.text import normalise_text
from app.agents.registry import register
from app.core import db as cwdb
from app.erp.errors import ErpError
from app.services import settings as settings_svc
from app.services.intake import IntakeError

SHEET_KINDS = ("xlsx", "xls", "ods", "csv")
PDF_KINDS = ("pdf",)


class Evidence(BaseModel):
    source: str  # "sheet BOQ cell B17"
    cell: str
    quote: str


class LineOut(BaseModel):
    boq_item_no: str
    item_no: str
    section: str
    part: str
    description: str
    parent_text: str
    unit_text: str | None
    uom: str | None
    quantity: float | None
    kind: str = "line"
    evidence: Evidence
    qty_cell: str | None
    problems: list[str]
    page: int | None = None  # PDF: the page the line is on
    needs_check: bool = False  # a quantity read by a model that is not certain (scans): the engineer confirms it


class SectionOut(BaseModel):
    part: str
    title: str
    lines: int


class SkippedOut(BaseModel):
    row: int
    kind: str
    text: str


class UnitOut(BaseModel):
    text: str
    uom: str | None
    how: str  # "matched" | "asked" | "none"
    lines: int


class WarningOut(BaseModel):
    type: str  # price_columns | no_quantity | duplicate | units_unverified | sheet | pages_not_read
    message: str


class BoqParseOutput(BaseModel):
    answer: str
    sheet: str
    lines: list[LineOut]
    sections: list[SectionOut]
    skipped: list[SkippedOut]
    units: list[UnitOut]
    warnings: list[WarningOut]
    not_found: list[str] = []


async def known_uoms(erp, warnings: list[WarningOut]) -> list[str]:
    """The units the ERP's own templates use (the UOM list itself is not readable by Tender roles, S12)."""
    try:
        return sorted({r["uom"] for r in await read_templates(erp) if r.get("uom")})
    except ErpError as e:
        if is_session_error(e):
            raise
        warnings.append(WarningOut(type="units_unverified", message="The ERP's unit list could not be read, so units are not checked against it."))
        return []


def _line_out(line: BoqLine, uoms: dict[str, str | None]) -> LineOut:
    problems = list(line.problems)
    mapped = uoms.get(normalise_text(line.unit_text)) if line.unit_text else None
    if not line.unit_text:
        problems.append("No unit.")
    return LineOut(
        boq_item_no=line.boq_item_no, item_no=line.item_no, section=line.section, part=line.part, description=line.description,
        parent_text=line.parent_text, unit_text=line.unit_text, uom=mapped, quantity=line.qty,
        evidence=Evidence(source=(f"page {line.page}" if line.page else f"sheet {line.sheet} cell {line.desc_cell}"), cell=line.desc_cell,
                          quote=line.description[:80]),
        qty_cell=line.qty_cell, problems=problems, page=line.page)


@register
class BoqParser(AgentDefinition):
    slug = "tender.boq_parser"
    department = "tender"
    code_driven = True
    names = {"en": "BOQ parser", "ar": "قارئ جدول الكميات"}
    descriptions = {"en": "Reads a client BOQ and lists every item with its section, unit and quantity, ready for template matching.",
                    "ar": "يقرأ جدول كميات العميل ويعرض كل بند مع قسمه ووحدته وكميته، تمهيدًا لمطابقة القوالب."}
    required_capabilities: list[str] = []
    prompt_version = "t1-2"
    input_fields = [
        {"key": "file", "type": "file", "required": True,
         "label_en": "Client BOQ (Excel, ODS, CSV or PDF)", "label_ar": "جدول كميات العميل (Excel أو ODS أو CSV أو PDF)"},
        {"key": "tender", "type": "text", "required": False, "label_en": "Tender (optional)", "label_ar": "العطاء (اختياري)"},
        {"key": "note", "type": "text", "required": False, "label_en": "Note (optional)", "label_ar": "ملاحظة (اختياري)"},
    ]
    output_schema = BoqParseOutput
    erp_read_methods = {V1 + "list_work_item_templates"}

    async def run_code(self, ctx: AgentContext) -> dict:
        if not ctx.files:
            raise IntakeError("MissingFile", "Upload the client BOQ file")
        path, kind, _filename = ctx.files[0]
        if kind not in SHEET_KINDS + PDF_KINDS:
            raise IntakeError("UnsupportedFileType", "Reading scanned images is not available yet. Upload the Excel, ODS, CSV or PDF file")
        warnings: list[WarningOut] = []

        names = [] if kind in PDF_KINDS else await asyncio.to_thread(boq_sheet_names, path, kind)
        sheet = None
        if len(names) > 1:
            sheet = await ctx.ask_keyed("sheet", "This file has more than one sheet that looks like a BOQ. Which one should I read?",
                                        [{"label": n, "value": n} for n in names], allow_free_text=False)
            warnings.append(WarningOut(type="sheet", message=f"Read the sheet {sheet!r}; the file also has: {', '.join(n for n in names if n != sheet)}."))
        if kind in PDF_KINDS:
            async with cwdb.session_maker()() as db:
                max_pages = int(await settings_svc.get(db, "upload.max_pages"))
            boq = await asyncio.to_thread(parse_boq_pdf, path, max_pages)
            if boq.pages_not_read:
                pages = ", ".join(str(n) for n in boq.pages_not_read)
                note = f"Page(s) {pages} have no text (scans) and were not read. Upload the Excel file or a text PDF for those pages."
                warnings.append(WarningOut(type="pages_not_read", message=note))
        else:
            boq = await asyncio.to_thread(parse_boq, path, kind, sheet)

        known = await known_uoms(ctx.erp, warnings)
        counts: dict[str, int] = {}
        texts: dict[str, str] = {}
        for line in boq.lines:
            if line.unit_text:
                key = normalise_text(line.unit_text)
                counts[key] = counts.get(key, 0) + 1
                texts.setdefault(key, line.unit_text)
        resolved: dict[str, str | None] = {}
        units: list[UnitOut] = []
        for key, text in texts.items():
            found = uom.match_uom(text, known)
            how = "matched"
            if found is None:  # never a guess: one question per distinct unit, and the answer serves every line with it (M-24)
                n = counts[key]
                answer = await ctx.ask_keyed(f"unit:{key}", f'The BOQ uses the unit "{text}" in {n} line{"s" if n != 1 else ""}. Which ERP unit is it?',
                                             [{"label": u, "value": u} for u in uom.closest(text, known)], allow_free_text=True)
                found, how = (answer.strip() or None), "asked"
            resolved[key] = found
            units.append(UnitOut(text=text, uom=found, how=how if found else "none", lines=counts[key]))

        lines = [_line_out(line, resolved) for line in boq.lines]
        if boq.price_columns:
            cols = "; ".join(f'column {p.column} "{p.header}" ({p.cells_with_values} cells)' for p in boq.price_columns)
            warnings.append(WarningOut(type="price_columns", message=f"This file has price columns: {cols}. They were ignored; a client BOQ has no rates."))
        missing = [line.boq_item_no for line in boq.lines if line.qty is None]
        if missing:
            more = "..." if len(missing) > 10 else ""
            warnings.append(WarningOut(type="no_quantity", message=f"{len(missing)} line(s) have no quantity: {', '.join(missing[:10])}{more}."))
        warnings += [WarningOut(type="duplicate", message=c) for c in boq.checks]

        order: dict[tuple[str, str], int] = {}
        for line in boq.lines:
            order[(line.part, line.section)] = order.get((line.part, line.section), 0) + 1
        sections = [SectionOut(part=p, title=t, lines=n) for (p, t), n in order.items()]
        ar = ctx.language == "ar"
        where_ar, where_en = (("الملف", "the PDF") if kind in PDF_KINDS else (f"الورقة {boq.sheet}", f"the sheet {boq.sheet}"))
        answer = (f"قُرئ {len(lines)} بندًا في {len(sections)} قسمًا من {where_ar}." if ar
                  else f"Read {len(lines)} lines in {len(sections)} sections from {where_en}.")
        out = BoqParseOutput(answer=answer, sheet=boq.sheet, lines=lines, sections=sections, units=units, warnings=warnings,
                             skipped=[SkippedOut(row=s.row, kind=s.kind, text=s.text[:200]) for s in boq.skipped])
        return out.model_dump()
