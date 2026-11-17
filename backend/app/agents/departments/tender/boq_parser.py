"""T1 BOQ parser (agent spec docs/agents/tender-boq-parser.md). Spreadsheets (XLSX, XLS, ODS, CSV) and PDFs with a text layer, all by code.

The numbers are read by the ported parser, never by a model. The agent asks the engineer only what code cannot decide: which sheet is the
BOQ when there are several, and what an ERP unit is for a BOQ unit with no match (one question per distinct unit, M-24). A PDF page with a
text layer is read by code (`pdf_tables`, same line rules, exact numbers); pages without text are listed as not read until the scan step exists."""

import asyncio

from pydantic import BaseModel

from app.agents.base import AgentDefinition, localized
from app.agents.context import AgentContext
from app.agents.departments.tender import scan_reader, uom
from app.agents.departments.tender.boq_sheet import BoqLine, BoqSheet, boq_sheet_names, parse_boq, parse_boq_pdf, parse_boq_scans
from app.agents.departments.tender.erp_reads import V1, is_session_error, read_templates
from app.agents.departments.tender.pdf_tables import find_scan_pages, render_pages
from app.agents.departments.tender.text import normalise_text
from app.agents.registry import register
from app.core import db as cwdb
from app.erp.errors import ErpError
from app.services import intake
from app.services import settings as settings_svc
from app.services.intake import IMAGE_KINDS, IntakeError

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
    type: str  # price_columns | no_quantity | duplicate | units_unverified | sheet | pages_not_read | scan_read | scan_check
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
                          quote=(line.quote or line.description)[:80]),
        qty_cell=line.qty_cell, problems=problems, page=line.page, needs_check=line.needs_check)


@register
class BoqParser(AgentDefinition):
    slug = "tender.boq_parser"
    department = "tender"
    code_driven = True
    names = {"en": "BOQ parser", "ar": "قارئ جدول الكميات"}
    descriptions = {"en": "Reads a client BOQ and lists every item with its section, unit and quantity, ready for template matching.",
                    "ar": "يقرأ جدول كميات العميل ويعرض كل بند مع قسمه ووحدته وكميته، تمهيدًا لمطابقة القوالب."}
    required_capabilities: list[str] = ["vision", "json_schema"]  # for scanned pages; spreadsheets and text PDFs never call the model
    uses_model = True
    prompt_version = "t1-3"
    input_fields = [
        {"key": "file", "type": "file", "required": True,
         "label_en": "Client BOQ (Excel, ODS, CSV, PDF or image)", "label_ar": "جدول كميات العميل (Excel أو ODS أو CSV أو PDF أو صورة)"},
        {"key": "tender", "type": "text", "required": False, "label_en": "Tender (optional)", "label_ar": "العطاء (اختياري)"},
        {"key": "note", "type": "text", "required": False, "label_en": "Note (optional)", "label_ar": "ملاحظة (اختياري)"},
    ]
    output_schema = BoqParseOutput
    erp_read_methods = {V1 + "list_work_item_templates"}

    async def read_document(self, ctx: AgentContext, path, kind: str, warnings: list[WarningOut]) -> BoqSheet:
        """A PDF or an image: text pages by code, scanned pages and images by the chosen scan reader (settings `scan.*`)."""
        async with cwdb.session_maker()() as db:
            cfg = {k: await settings_svc.get(db, k) for k in ("upload.max_pages", "scan.reader", "scan.ocr_url", "scan.ocr_model", "scan.min_confidence")}
        max_pages = int(cfg["upload.max_pages"])
        if kind in PDF_KINDS:
            wanted = await asyncio.to_thread(find_scan_pages, path, max_pages)
            images = await asyncio.to_thread(render_pages, path, wanted) if wanted else []
        else:
            images = (await asyncio.to_thread(intake.prepare, path, kind, max_pages)).images
        scan_rows: dict[int, list[dict]] = {}
        failed: list[int] = []
        if images:
            scan_rows, failed = await scan_reader.read_pages(ctx, images, cfg["scan.reader"], cfg["scan.ocr_url"], cfg["scan.ocr_model"],
                                                             float(cfg["scan.min_confidence"]))
            if scan_rows:
                how = "an OCR model and the agent's model" if cfg["scan.reader"] == "ocr_service" else "the agent's vision model"
                pages = ", ".join(str(n) for n in sorted(scan_rows))
                note = f"Page(s) {pages} were read from the image by {how}. Quantities that need checking are flagged."
                warnings.append(WarningOut(type="scan_read", message=note))
        if kind in PDF_KINDS:
            boq = await asyncio.to_thread(parse_boq_pdf, path, max_pages, scan_rows)
        else:
            if not scan_rows:
                raise IntakeError("UnreadableFile", "No BOQ rows could be read from the image. Upload a clearer image or the Excel file.")
            boq = parse_boq_scans(scan_rows, failed)
        if boq.pages_not_read:
            pages = ", ".join(str(n) for n in boq.pages_not_read)
            note = f"Page(s) {pages} could not be read (no text, and the scan reader found no BOQ rows). Upload a clearer page or the Excel file."
            warnings.append(WarningOut(type="pages_not_read", message=note))
        flagged = [line.boq_item_no for line in boq.lines if line.needs_check]
        if flagged:
            more = "..." if len(flagged) > 10 else ""
            note = f"{len(flagged)} quantity(ies) read from scans need checking: {', '.join(flagged[:10])}{more}."
            warnings.append(WarningOut(type="scan_check", message=note))
        return boq

    def plan_steps(self, ctx) -> list[str]:
        return localized(ctx, [("Open the file and find the BOQ rows", "فتح الملف وإيجاد صفوف جدول الكميات"), ("Match the units to ERP units", "مطابقة الوحدات مع وحدات النظام"),
                               ("Check quantities, price columns and duplicates", "فحص الكميات وأعمدة الأسعار والتكرار"), ("Prepare the result", "تجهيز النتيجة")])

    async def run_code(self, ctx: AgentContext) -> dict:
        if not ctx.files:
            raise IntakeError("MissingFile", "Upload the client BOQ file")
        path, kind, _filename = ctx.files[0]
        if kind not in SHEET_KINDS + PDF_KINDS and kind not in IMAGE_KINDS:
            raise IntakeError("UnsupportedFileType", "This file type is not supported. Use Excel, ODS, CSV, PDF or an image.")
        warnings: list[WarningOut] = []

        names = await asyncio.to_thread(boq_sheet_names, path, kind) if kind in SHEET_KINDS else []
        sheet = None
        if len(names) > 1:
            sheet = await ctx.ask_keyed("sheet", "This file has more than one sheet that looks like a BOQ. Which one should I read?",
                                        [{"label": n, "value": n} for n in names], allow_free_text=False)
            warnings.append(WarningOut(type="sheet", message=f"Read the sheet {sheet!r}; the file also has: {', '.join(n for n in names if n != sheet)}."))
        if kind in SHEET_KINDS:
            boq = await asyncio.to_thread(parse_boq, path, kind, sheet)
        else:
            boq = await self.read_document(ctx, path, kind, warnings)

        await ctx.plan_to(1)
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

        await ctx.plan_to(2)
        lines = [_line_out(line, resolved) for line in boq.lines]
        if boq.price_columns:
            cols = "; ".join(f'column {p.column} "{p.header}" ({p.cells_with_values} cells)' for p in boq.price_columns)
            warnings.append(WarningOut(type="price_columns", message=f"This file has price columns: {cols}. They were ignored; a client BOQ has no rates."))
        missing = [line.boq_item_no for line in boq.lines if line.qty is None]
        if missing:
            more = "..." if len(missing) > 10 else ""
            warnings.append(WarningOut(type="no_quantity", message=f"{len(missing)} line(s) have no quantity: {', '.join(missing[:10])}{more}."))
        warnings += [WarningOut(type="duplicate", message=c) for c in boq.checks]

        await ctx.plan_to(3)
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
