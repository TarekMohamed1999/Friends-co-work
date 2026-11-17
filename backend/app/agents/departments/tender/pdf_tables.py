"""A client BOQ in a PDF with a text layer -> `Sheet` rows, by code (no model), so the spreadsheet parser's line rules apply unchanged.

pdfium gives every character a box (the "loose" box, which follows the font, so the letters of one line share a top and a bottom even when
some Arabic letters sit lower) and returns Arabic text already in reading order. We group characters into lines by their vertical position and
into cells by horizontal gaps, learn the columns from the header row (description, unit, quantity; item number and prices when present), and put
each cell in its column. A BOQ row is a block of description lines with its item number, unit and quantity written beside it (usually in the
middle of the block), so rows are built from the description blocks and the values are attached to the block they sit in.

Pages with almost no text are scans and are returned separately (`scan_pages`): they need the scan step.

Known limits: a row that is cut by a page break can lose its item number (the line is then numbered by row and says so); columns that are
hidden from the printout (a work-category column) are not in the PDF, so numbering that depends on them is inferred differently.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

from app.agents.departments.tender.boq_sheet import _header_columns, _section
from app.agents.departments.tender.sheets import Sheet, SheetError
from app.services.intake import SCAN_CHARS

LINE_TOLERANCE = 0.5       # of the font height: characters whose centres are closer than this share a line
CELL_GAP = 10.0            # points of empty space that start a new cell on a line
BLOCK_PITCH = 1.25         # of the line height: description lines further apart (centre to centre) than this start a new row
BORDER_MIN_WIDTH = 200.0   # points: a drawn horizontal line at least this long is a row border
ROLES = ("item_no", "description", "unit", "qty", "rate", "total", "category")  # category: the unlabelled text column beyond the totals


@dataclass
class Cell:
    text: str
    x0: float
    x1: float
    y0: float
    y1: float

    @property
    def xc(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def yc(self) -> float:
        return (self.y0 + self.y1) / 2


@dataclass
class PdfRows:
    sheet: Sheet
    header_row: int
    columns: dict[str, int]
    page_of_row: dict[int, int]            # row number -> page (1-based), for evidence
    scan_pages: list[int] = field(default_factory=list)  # pages with no usable text that nothing read (1-based)
    text_pages: int = 0
    row_meta: dict[int, dict] = field(default_factory=dict)  # row number -> {"quote", "flag"} for rows a model read from a scan


def _page_cells(page) -> list[Cell]:
    """Cells of one page: text and box."""
    tp = page.get_textpage()
    chars = []
    spaces: set[int] = set()  # a space has no box of its own: remember where they were so words stay apart
    for i in range(tp.count_chars()):
        ch = tp.get_text_range(i, 1)
        if not ch or ch in "\r\n\x00":
            continue
        if ch.isspace():
            spaces.add(i)
            continue
        left, bottom, right, top = tp.get_charbox(i, loose=True)
        if right - left <= 0 or top - bottom <= 0:
            continue
        chars.append((i, ch, left, bottom, right, top))
    chars.sort(key=lambda c: -(c[3] + c[5]) / 2)
    lines: list[dict] = []
    for c in chars:
        yc, h = (c[3] + c[5]) / 2, c[5] - c[3]
        if lines and abs(lines[-1]["y"] - yc) <= max(2.0, LINE_TOLERANCE * lines[-1]["h"]):
            lines[-1]["chars"].append(c)
        else:
            lines.append({"y": yc, "h": h, "chars": [c]})
    cells: list[Cell] = []
    for line in lines:
        by_x = sorted(line["chars"], key=lambda c: c[2])
        groups = [[by_x[0]]]
        for c in by_x[1:]:
            if c[2] - max(g[4] for g in groups[-1]) > CELL_GAP:
                groups.append([c])
            else:
                groups[-1].append(c)
        for g in groups:
            ordered = sorted(g, key=lambda c: c[0])  # pdfium's own order is the reading order
            text = "".join(c[1] + (" " if any(k in spaces for k in range(c[0] + 1, nxt[0])) else "")
                           for c, nxt in zip(ordered, ordered[1:] + [(ordered[-1][0] + 1,)])).strip()
            if text:
                cells.append(Cell(text, min(c[2] for c in g), max(c[4] for c in g), min(c[3] for c in g), max(c[5] for c in g)))
    return cells


def _borders(page) -> list[float]:
    """Vertical positions of the long horizontal lines drawn on the page (table row borders), top to bottom. Empty when the table has none."""
    import pypdfium2.raw as raw
    ys = []
    try:
        for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH]):
            left, bottom, right, top = obj.get_bounds()
            if top - bottom < 2 and right - left >= BORDER_MIN_WIDTH:
                ys.append((top + bottom) / 2)
    except Exception:  # noqa: BLE001 - borders only improve the row split; the text alone is enough
        return []
    merged: list[float] = []
    for y in sorted(ys, reverse=True):
        if not merged or merged[-1] - y > 2:
            merged.append(y)
    return merged


def _find_header(cells: list[Cell]) -> tuple[dict[str, float], dict[str, str], float] | None:
    """Column centres (x) and texts by role, and the header's y, from the first line whose cells name description, unit and quantity."""
    ys = sorted({round(c.yc) for c in cells}, reverse=True)
    for y in ys:
        row = sorted((c for c in cells if abs(c.yc - y) <= 4), key=lambda c: c.x0)
        names = _header_columns([c.text for c in row])
        if {"description", "unit", "qty"} <= set(names):
            return {role: row[i].xc for role, i in names.items()}, {role: row[i].text for role, i in names.items()}, y
    return None


def _column_of(cell: Cell, centres: dict[str, float]) -> str:
    """The column a cell belongs to: the nearest header centre; text starting "أعمال" beyond the last labelled column is the category column."""
    ordered = sorted(centres.values())
    gap = min((b - a for a, b in zip(ordered, ordered[1:])), default=0)
    if gap and cell.text.startswith("أعمال") and (cell.xc < ordered[0] - gap / 2 or cell.xc > ordered[-1] + gap / 2):
        return "category"
    return min(centres, key=lambda role: abs(centres[role] - cell.xc))


def find_scan_pages(path: Path, max_pages: int = 200) -> list[int]:
    """Pages (1-based) with almost no text: the scans a model must read."""
    import pypdfium2 as pdfium
    try:
        pdf = pdfium.PdfDocument(str(path))
    except Exception as e:  # noqa: BLE001
        raise SheetError("The PDF could not be read.") from e
    try:
        return [i + 1 for i in range(min(len(pdf), max_pages)) if sum(len(c.text) for c in _page_cells(pdf[i])) < SCAN_CHARS]
    finally:
        pdf.close()


def render_pages(path: Path, pages: list[int]) -> list[dict]:
    """The given pages (1-based) as images for a model: {"page", "b64", "mime"} (same size rules as the intake of any other file)."""
    import pypdfium2 as pdfium

    from app.services.intake import SCAN_DPI, _jpeg_b64
    pdf = pdfium.PdfDocument(str(path))
    try:
        return [{"page": n, "b64": _jpeg_b64(pdf[n - 1].render(scale=SCAN_DPI / 72).to_pil()), "mime": "image/jpeg"} for n in pages]
    finally:
        pdf.close()


def _scan_values(row: dict) -> list:
    """A row a model transcribed, as a sheet row: the quantity text is parsed later by the same code as a spreadsheet cell."""
    values: list = [None] * len(ROLES)
    values[ROLES.index("item_no")] = row.get("item_no") or None
    values[ROLES.index("description")] = _clean_description(row.get("description") or "")
    values[ROLES.index("unit")] = row.get("unit") or None
    if row.get("kind", "line") == "line":
        values[ROLES.index("qty")] = row.get("quantity_text") or None
    return values


def _add_scan_rows(rows: list, page_of_row: dict, row_meta: dict, number: int, page: int, scan_rows: list[dict]) -> int:
    for r in scan_rows:
        values = _scan_values(r)
        if not any(v is not None for v in values):
            continue
        number += 1
        rows.append((number, values))
        page_of_row[number] = page
        if r.get("kind", "line") == "line":
            row_meta[number] = {"quote": r.get("quote"), "flag": r.get("flag")}
    return number


def rows_from_scans(scan_rows: dict[int, list[dict]], pages_not_read: list[int]) -> PdfRows:
    """Rows from images only (a photo, a TIFF, or a PDF made only of scans): the same sheet shape, a synthetic header row first."""
    rows: list[tuple[int, list]] = [(1, ["item", "description", "unit", "qty", None, None, None])]
    page_of_row: dict[int, int] = {1: min(scan_rows, default=1)}
    meta: dict[int, dict] = {}
    number = 1
    for page in sorted(scan_rows):
        number = _add_scan_rows(rows, page_of_row, meta, number, page, scan_rows[page])
    return PdfRows(Sheet("scan", rows), 1, {role: i for i, role in enumerate(ROLES)}, page_of_row, pages_not_read, 0, meta)


def read_pdf_rows(path: Path, max_pages: int = 200, scan_rows: dict[int, list[dict]] | None = None) -> PdfRows:
    """Rows of a PDF. `scan_rows` are rows a model read from the scanned pages (page -> rows); they take their place in page order."""
    import pypdfium2 as pdfium
    try:
        pdf = pdfium.PdfDocument(str(path))
    except Exception as e:  # noqa: BLE001 - a damaged file is a plain message
        raise SheetError("The PDF could not be read.") from e
    rows: list[tuple[int, list]] = []
    page_of_row: dict[int, int] = {}
    scan_pages: list[int] = []
    centres: dict[str, float] | None = None
    header_text: dict[str, str] = {}
    columns = {role: i for i, role in enumerate(ROLES)}
    number = 0
    header_row = 0
    text_pages = 0
    row_meta: dict[int, dict] = {}
    scan_rows = scan_rows or {}
    try:
        for index in range(min(len(pdf), max_pages)):
            page = pdf[index]
            cells = _page_cells(page)
            if sum(len(c.text) for c in cells) < SCAN_CHARS:
                if index + 1 in scan_rows:
                    if not header_row:  # a scan before any text header: the model's rows carry their own meaning
                        number += 1
                        header_row = number
                        rows.append((number, ["item", "description", "unit", "qty", None, None, None]))
                        page_of_row[number] = index + 1
                    number = _add_scan_rows(rows, page_of_row, row_meta, number, index + 1, scan_rows[index + 1])
                else:
                    scan_pages.append(index + 1)
                continue
            text_pages += 1
            found = _find_header(cells)
            header_y = None
            if found:
                centres, header_text, header_y = found
            if centres is None:
                continue  # no header seen yet: nothing before the table is a BOQ line
            if header_y is not None and not header_row:
                number += 1
                header_row = number
                rows.append((number, [header_text.get(role) for role in ROLES]))
                page_of_row[number] = index + 1
            body = [c for c in cells if header_y is None or c.yc < header_y - 4]
            borders = [y for y in _borders(page) if header_y is None or y < header_y]
            for values in _page_rows(body, centres, borders):
                number += 1
                rows.append((number, values))
                page_of_row[number] = index + 1
    finally:
        pdf.close()
    if not text_pages and scan_pages and not scan_rows:
        raise SheetError("This PDF has no text layer (it is a scan) and no page of it could be read. Upload a clearer scan or the Excel file.")
    if not header_row:
        raise SheetError("No BOQ header (description, unit and quantity) was found in the PDF text.")
    return PdfRows(Sheet("pdf", rows), header_row, columns, page_of_row, scan_pages, text_pages, row_meta)


def _anchor_ys(side: list[Cell]) -> list[float]:
    """The vertical positions of the rows' values (item number, unit, quantity): cells within 4 points of each other are one row."""
    ys: list[float] = []
    for c in sorted(side, key=lambda c: -c.yc):
        if not ys or abs(ys[-1] - c.yc) > 4:
            ys.append(c.yc)
    return ys


def _split_by_anchors(lines: list[Cell], anchors: list[float]) -> list[list[Cell]]:
    """Contiguous groups of `lines` (top to bottom), one per anchor (top to bottom), minimising how far each group's middle is from its anchor."""
    anchors = sorted(anchors, reverse=True)
    k, n = len(anchors), len(lines)
    if n < k:  # fewer lines than rows: one line each as far as they go
        return [[c] for c in lines]
    ys = [c.yc for c in lines]

    def cost(i: int, a: int, b: int) -> float:  # lines a..b-1 as row i
        return abs(sum(ys[a:b]) / (b - a) - anchors[i])

    best: dict[tuple[int, int], tuple[float, list[int]]] = {(0, 0): (0.0, [])}
    for i in range(k):
        for end in range(i + 1, n - (k - 1 - i) + 1):
            options = [(best[(i, a)][0] + cost(i, a, end), best[(i, a)][1] + [a]) for a in range(i, end) if (i, a) in best]
            if options:
                best[(i + 1, end)] = min(options, key=lambda o: o[0])
    _total, starts = best[(k, n)]
    bounds = starts + [n]
    return [lines[bounds[i]:bounds[i + 1]] for i in range(k)]


def _clean_description(text: str) -> str | None:
    """pdfium puts the colon and slash of a right-to-left line at its start (": بالمتر المكعب ..."); drop them so a sub-item letter is found."""
    text = "".join(ch for ch in text if ch >= " ")  # stray control characters from the font's ligatures
    return text.lstrip(": /-)(+ ").strip() or None


def _fix_unit(text: str) -> str:
    """A unit like م3 (m cubed) comes out in screen order, 3م; put the digit last, as the spreadsheet writes it."""
    text = text.strip()
    match = re.fullmatch(r"(\d+)\s*([^\d\s]+)", text)
    if match:
        return f"{match.group(2)}{match.group(1)}"
    letters = [ch for ch in text if ch not in ". "]
    if "." in text and 1 < len(letters) <= 4:  # an abbreviation like م.ط (running metre): the dots wander in screen order
        return ".".join(letters)
    return text


def _page_rows(body: list[Cell], centres: dict[str, float], borders: list[float] | None = None) -> list[list]:
    """Rows of one page: description blocks, each with the values (item number, unit, quantity, prices) beside it."""
    borders = borders or []
    desc = sorted((c for c in body if _column_of(c, centres) == "description"), key=lambda c: -c.yc)
    side = [c for c in body if _column_of(c, centres) != "description"]
    blocks: list[list[Cell]] = []
    for c in desc:
        if blocks:
            prev = blocks[-1][-1]
            crossed = any(c.yc < y < prev.yc for y in borders)  # a drawn border between two lines always ends a row
            titled = _section(c.text)[0] is not None  # a section title ("ثانيا : ...") is its own row, never the tail of the row above
            if not crossed and not titled and prev.yc - c.yc <= BLOCK_PITCH * (c.y1 - c.y0):
                blocks[-1].append(c)
                continue
        blocks.append([c])
    out: list[dict] = []
    anchors = _anchor_ys(side)
    for b in blocks:
        inside = [y for y in anchors if b[-1].y0 - 2 <= y <= b[0].y1 + 2]
        if len(inside) < 2:
            out.append({"y0": b[-1].y0, "y1": b[0].y1, "desc": [c.text for c in b], "side": {}})
            continue
        # Several rows share one block of lines (a numbered item and its lettered sub-items): a row's values sit in the middle of its own lines,
        # so split the lines into one contiguous group per row so that each group's middle is nearest to its values
        for group in _split_by_anchors(b, inside):
            out.append({"y0": group[-1].y0, "y1": group[0].y1, "desc": [c.text for c in group], "side": {}})
    for c in sorted(side, key=lambda c: -c.yc):
        role = _column_of(c, centres)
        hit = next((r for r in out if r["y0"] - 2 <= c.yc <= r["y1"] + 2), None)
        if hit is None:  # a value with no description beside it (a total, a stray number): its own row
            hit = {"y0": c.y0, "y1": c.y1, "desc": [], "side": {}}
            out.append(hit)
        hit["side"][role] = (hit["side"].get(role, "") + " " + c.text).strip()
    out.sort(key=lambda r: -r["y1"])
    result = []
    for r in out:
        values: list = [None] * len(ROLES)
        values[ROLES.index("description")] = _clean_description(" ".join(r["desc"]))
        for role, text in r["side"].items():
            if role in ROLES:
                values[ROLES.index(role)] = _fix_unit(text) if role == "unit" else text
        if any(v is not None for v in values):
            result.append(values)
    return result
