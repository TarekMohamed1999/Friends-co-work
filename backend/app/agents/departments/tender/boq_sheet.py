"""Client BOQ spreadsheets -> BOQ lines, in code (no model). Ported from contracting-hub `intake/boq_excel.py` with the Sprint 2 decisions.

Quantities are copied exactly from cells. Handles what real client BOQs do: several sheets of which one is the BOQ; numbering that
restarts in every section (أولا ... عاشرا); sub-items lettered ب / ج / د under a numbered item; section titles written inside an item
row; notes; totals rows; and a second part (site works) with its own numbering.

Differences from the hub, by decision:
  * A client BOQ has no rates (M-22). Price columns, if the file has any, are **listed and ignored** (M-25): they are never read into a line.
  * A lettered sub-item is its **own line** and carries `parent_text`, the text of the numbered row above it, because the specification
    lives there (M-23). The parent row is also its own line. Sub-item quantities are not compared with the parent's.
  * Every line cites its cells (`desc_cell`, `qty_cell`) so the review screen can jump to the source.

Each line gets a section-path BOQ Item No. - section.item[.letter], with an "SW-" prefix for the site-works part - unique within the
Tender (user decision 2026-10-20).
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

from app.agents.departments.tender.sheets import Sheet, SheetError, cell_ref, column_letter, read_sheets
from app.agents.departments.tender.text import normalise_text, western_digits

ORDINALS = {
    "اولا": 1, "اوال": 1, "ثانيا": 2, "ثالثا": 3, "رابعا": 4, "خامسا": 5, "سادسا": 6, "سابعا": 7, "ثامنا": 8,
    "تاسعا": 9, "عاشرا": 10, "حادي عشر": 11, "الحادي عشر": 11, "ثاني عشر": 12, "الثاني عشر": 12,
    "ثالث عشر": 13, "الثالث عشر": 13, "رابع عشر": 14, "خامس عشر": 15,
}
# Sub-item letters, in order; "أ" is the numbered row itself.
SUB_LETTERS = "أبجدهوزحطيكلمنسعفصقرشت"
SITE_WORKS_MARKERS = ("تنسيق الموقع", "الموقع العام", "site works", "external works")
NOTE_MARKERS = ("ملحوظة", "ملاحظة", "ملحوظه", "ملاحظه", "القياس هندسي", "note")
TOTAL_MARKERS = ("الاجمالي", "الإجمالي", "اجمالي", "إجمالي", "الاجمالى", "اجمالى", "total")

HEADERS = {
    "item_no": ("م", "رقم البند", "البند", "مسلسل", "item", "no"),
    "description": ("بيان الاعمال", "البيان", "الوصف", "التوصيف", "بيان", "description"),
    "unit": ("الوحدة", "الوحده", "وحدة", "unit"),
    "qty": ("الكمية", "الكميه", "كمية", "qty", "quantity"),
    "rate": ("الفئة", "الفئه", "سعر الوحدة", "السعر", "rate", "unit price"),
    "total": ("الاجمالي", "الاجمالى", "االجمالى", "االجمالي", "الإجمالي", "اجمالي", "total", "amount"),
}
PRICE_ROLES = ("rate", "total")


@dataclass
class BoqLine:
    boq_item_no: str  # section path, e.g. "3.1.ب" / "SW-1.2"
    item_no: str  # as printed ("1", "ب")
    section: str  # section title as written
    part: str  # "main" | "site_works"
    description: str
    parent_text: str  # for a lettered sub-item: the numbered row above it, else ""
    unit_text: str | None
    qty: float | None
    row: int
    sheet: str
    desc_cell: str
    qty_cell: str | None
    problems: list[str] = field(default_factory=list)
    page: int | None = None  # PDF: the page the line is on
    quote: str | None = None  # a line a model read from a scan: the quantity as quoted from the page
    needs_check: bool = False  # a model-read quantity the engineer must confirm (low confidence, or not found in its quote)


@dataclass
class SkippedRow:
    row: int
    kind: str  # "section" | "note" | "total" | "part" | "title"
    text: str


@dataclass
class PriceColumn:
    role: str  # "rate" | "total"
    column: str  # "E"
    header: str
    cells_with_values: int


@dataclass
class BoqSheet:
    sheet: str
    header_row: int
    lines: list[BoqLine]
    skipped: list[SkippedRow]
    price_columns: list[PriceColumn]  # found and ignored (M-25)
    checks: list[str]
    pages_not_read: list[int] = field(default_factory=list)  # PDF scan pages (no text layer)


def _text(value) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)  # ODS and XLS store 1 as 1.0; the item number is "1"
    return "" if value is None else str(value).replace("\n", " ").strip()


def _number(value) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    # Western digits and thousands separators only: normalise_text turns a decimal point into a space, which would read 1.5 as 15
    text = western_digits(str(value)).replace("٫", ".").replace("٬", "").replace(" ", "").replace(",", "")
    try:
        return float(text)
    except ValueError:
        return None


def _header_columns(values: list) -> dict[str, int]:
    """Column per role from a header row; the first match wins."""
    columns: dict[str, int] = {}
    for index, cell in enumerate(values):
        text = normalise_text(_text(cell))
        if not text:
            continue
        for role, names in HEADERS.items():
            if role in columns:
                continue
            if any(text == normalise_text(n) or (len(n) > 3 and text.startswith(normalise_text(n))) for n in names):
                columns[role] = index
                break
    return columns


def find_boq_sheets(sheets: list[Sheet]) -> list[tuple[str, int, dict[str, int]]]:
    """(sheet, header row, columns) for every sheet that looks like a BOQ: a header row naming description, unit and quantity."""
    found = []
    for sheet in sheets:
        for number, values in sheet.rows[:40]:
            columns = _header_columns(values)
            if {"description", "unit", "qty"} <= set(columns):
                found.append((sheet.name, number, columns))
                break
    return found


def _section(text: str) -> tuple[int | None, str]:
    """Section number from an ordinal word anywhere at the start of the text ("ثالثا أعمال ...", ": تاسعا : ..."), and the text after it."""
    clean = normalise_text(text).lstrip(": ").strip()
    for word, number in sorted(ORDINALS.items(), key=lambda kv: -len(kv[0])):
        if clean.startswith(word):
            return number, text
        if re.match(r"^[\W\d]*" + re.escape(word) + r"\b", clean):
            return number, text
    return None, text


def _sub_letter(text: str) -> str | None:
    """A sub-item starts with a single Arabic letter: "ب لزوم ...", "ج - لزوم ..."."""
    match = re.match(r"^\s*([" + SUB_LETTERS + r"])\s*[-–:)/]?\s+\S", text)
    return match.group(1) if match else None


def _category_key(category: str | None) -> str:
    """'أعمال ترابية - م' (site-works variant) and 'أعمال ترابية' are one category."""
    return normalise_text((category or "").split(" - ")[0].split("-")[0])


def parse_boq_sheet(sheet: Sheet, header_row: int, columns: dict[str, int]) -> BoqSheet:
    description_col = columns["description"]
    category_col = None  # an unlabelled text column right of the totals (e.g. "أعمال ترابية"); only used to place restarted numbering
    lines: list[BoqLine] = []
    skipped: list[SkippedRow] = []
    part = "main"
    section_no, section_title = 0, ""
    last_item, last_item_text = "", ""
    category_sections: dict[str, int] = {}  # category -> first section it appeared in (main part)
    main_titles: dict[int, str] = {}  # section number -> its title in the main part

    # Price columns are found by their header and ignored (M-25). Count what they hold, so the warning is concrete.
    header_values = next((v for n, v in sheet.rows if n == header_row), [])
    price_columns = []
    for role in PRICE_ROLES:
        idx = columns.get(role)
        if idx is None:
            continue
        filled = sum(1 for n, v in sheet.rows if n > header_row and idx < len(v) and _number(v[idx]) is not None)
        if filled:
            price_columns.append(PriceColumn(role, column_letter(idx), _text(header_values[idx]) if idx < len(header_values) else "", filled))

    for number, cells in sheet.rows:
        if number <= header_row or not any(v not in (None, "") for v in cells):
            continue

        def get(role, cells=cells):
            return cells[columns[role]] if role in columns and columns[role] < len(cells) else None

        item_raw = _text(get("item_no"))
        description = _text(get("description"))
        qty, priced = _number(get("qty")), _number(get("rate")) is not None
        unit = _text(get("unit")) or None
        head = normalise_text(item_raw + " " + description)

        if category_col is None and "total" in columns:
            for index in range(columns["total"] + 1, len(cells)):
                if isinstance(cells[index], str) and cells[index].strip().startswith("أعمال"):
                    category_col = index
                    break
        category = _text(cells[category_col]) if category_col is not None and category_col < len(cells) else None

        if qty is None and not priced:
            if any(normalise_text(m) in head for m in TOTAL_MARKERS):
                skipped.append(SkippedRow(number, "total", (item_raw + " " + description).strip()))
                continue
            if any(m in head for m in map(normalise_text, SITE_WORKS_MARKERS)):
                section_number, _t = _section(description)
                if section_number is None:  # a part heading, not a section
                    part, section_no, section_title, last_item, last_item_text = "site_works", 0, "", "", ""
                    skipped.append(SkippedRow(number, "part", description))
                    continue
            section_number, _title = _section(description)
            if section_number is not None:
                section_no, section_title, last_item, last_item_text = section_number, description, "", ""
                skipped.append(SkippedRow(number, "section", description))
                continue
            if any(head.startswith(normalise_text(m)) for m in NOTE_MARKERS) or len(description) > 80:
                skipped.append(SkippedRow(number, "note", description[:200]))
                continue
            skipped.append(SkippedRow(number, "title", description[:200]))
            section_title = description
            continue

        # A line (it has a quantity, or a price but no quantity). A section title may be written at the start of it.
        embedded, _t = _section(description)
        if embedded is not None and embedded != section_no:
            section_no, section_title, last_item, last_item_text = embedded, description.split("بال", 1)[0].strip(" :"), "", ""
        inferred = False
        item_number = _number(item_raw) if item_raw else None
        restarted = last_item and _number(last_item) is not None and item_number is not None and item_number <= _number(last_item)
        untitled = not section_no and item_number is not None and category  # a part with no section titles
        if embedded is None and (restarted or untitled):
            # Numbering restarted with no section title (site-works parts do this): a new section. Its number comes from the category
            # column, via the sections the same category had earlier in the sheet. Sections only increase down a BOQ.
            known = category_sections.get(_category_key(category))
            section_no = known if known and known > section_no else section_no + 1
            section_title = main_titles.get(section_no) or category or ""
            last_item, last_item_text, inferred = "", "", True

        problems = []
        letter = None if item_raw else _sub_letter(description)
        parent_text = ""
        if item_raw and _number(item_raw) is not None:
            item = str(int(_number(item_raw)))
            last_item, last_item_text = item, description
            path_parts = [str(section_no or 0), item]
        elif letter and last_item:
            item = letter
            parent_text = last_item_text  # the specification lives in the numbered row above (M-23)
            path_parts = [str(section_no or 0), last_item, letter]
        elif item_raw:
            item = item_raw
            path_parts = [str(section_no or 0), item_raw]
        else:
            item = ""
            path_parts = [str(section_no or 0), last_item or "?", f"r{number}"]
            problems.append("No item number or sub-letter: numbered by row.")
        if not section_no:
            problems.append("No section title before this line: section 0.")
        if inferred:
            problems.append("Section inferred from the category: numbering restarted without a section title.")
        if qty is None:
            problems.append("No quantity.")
        if category and section_no and part == "main" and not inferred:
            category_sections.setdefault(_category_key(category), section_no)
        if part == "main" and section_no and section_title:
            main_titles.setdefault(section_no, section_title)
        boq_item_no = ("SW-" if part == "site_works" else "") + ".".join(path_parts)
        lines.append(BoqLine(boq_item_no, item, section_title, part, description, parent_text, unit, qty, number, sheet.name,
                             cell_ref(number, description_col), cell_ref(number, columns["qty"]) if qty is not None else None, problems))

    checks = []
    seen: dict[str, int] = {}
    for line in lines:
        if line.boq_item_no in seen:
            checks.append(f"BOQ Item No. {line.boq_item_no} appears twice (rows {seen[line.boq_item_no]} and {line.row}).")
        seen.setdefault(line.boq_item_no, line.row)
    return BoqSheet(sheet.name, header_row, lines, skipped, price_columns, checks)


def parse_boq(path: Path, kind: str, sheet_name: str | None = None) -> BoqSheet:
    """The BOQ sheet of a spreadsheet file. `sheet_name` picks one when the workbook has several that look like a BOQ."""
    head = read_sheets(path, kind, max_rows=40)
    candidates = find_boq_sheets(head)
    if not candidates:
        raise SheetError("No sheet with a BOQ header (description, unit and quantity) was found.")
    if sheet_name:
        matches = [c for c in candidates if c[0] == sheet_name]
        if not matches:
            raise SheetError(f"Sheet {sheet_name!r} has no BOQ header.")
        name, header_row, columns = matches[0]
    else:
        name, header_row, columns = candidates[0]
    full = read_sheets(path, kind, sheet=name)[0]
    return parse_boq_sheet(full, header_row, columns)


def boq_sheet_names(path: Path, kind: str) -> list[str]:
    """Names of the sheets that look like a BOQ, in file order (the agent asks which one when there is more than one)."""
    return [c[0] for c in find_boq_sheets(read_sheets(path, kind, max_rows=40))]


def _from_rows(pdf, label: str) -> BoqSheet:
    boq = parse_boq_sheet(pdf.sheet, pdf.header_row, pdf.columns)
    for line in boq.lines:
        line.page = pdf.page_of_row.get(line.row)
        line.sheet = label
        line.desc_cell = f"page {line.page}"
        line.qty_cell = f"page {line.page}" if line.qty is not None else None
        meta = pdf.row_meta.get(line.row)
        if meta:  # read by a model from a scan
            line.quote = meta.get("quote")
            if meta.get("flag") and line.qty is not None:
                line.needs_check = True
                line.problems.append(meta["flag"])
    boq.pages_not_read = pdf.scan_pages
    return boq


def parse_boq_pdf(path: Path, max_pages: int = 200, scan_rows: dict[int, list[dict]] | None = None) -> BoqSheet:
    """A PDF read by code from its text layer (`pdf_tables`: its pages become sheet rows and the same line rules apply). `scan_rows` are the
    rows a model read from its scanned pages; pages with neither are listed in `pages_not_read`."""
    from app.agents.departments.tender.pdf_tables import read_pdf_rows
    return _from_rows(read_pdf_rows(path, max_pages, scan_rows), "PDF")


def parse_boq_scans(scan_rows: dict[int, list[dict]], pages_not_read: list[int]) -> BoqSheet:
    """Images only (photos, TIFF, scanned pages): the rows a model read, through the same line rules."""
    from app.agents.departments.tender.pdf_tables import rows_from_scans
    return _from_rows(rows_from_scans(scan_rows, pages_not_read), "scan")
