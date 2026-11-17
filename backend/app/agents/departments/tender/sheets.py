"""Read any spreadsheet the Tender team sends into plain rows, so the BOQ parser does not care about the format.

A sheet is a list of rows; a row is (row number, values) with the row number as printed in the file (1-based), so every
line can cite its cell. XLSX, XLS, ODS and CSV are supported (xlsx and csv were the only ones in contracting-hub)."""

import csv
from dataclasses import dataclass
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from app.services.intake import IntakeError


class SheetError(IntakeError):
    """A spreadsheet that cannot be read or has no BOQ: a plain message for the user, like any file problem."""

    def __init__(self, message: str):
        super().__init__("UnreadableFile", message)


@dataclass
class Sheet:
    name: str
    rows: list[tuple[int, list]]


def column_letter(column: int) -> str:
    return get_column_letter(column + 1)


def cell_ref(row: int, column: int) -> str:
    """Zero-based column index and 1-based row to a cell reference, e.g. (17, 3) -> 'D17'."""
    return f"{get_column_letter(column + 1)}{row}"


def sheet_names(path: Path, kind: str) -> list[str]:
    if kind in ("xlsx", "xls", "ods"):
        return [s.name for s in read_sheets(path, kind, max_rows=1)]
    return ["csv"]


def read_sheets(path: Path, kind: str, sheet: str | None = None, max_rows: int | None = None) -> list[Sheet]:
    """All sheets (or just `sheet`), at most `max_rows` rows each. Formulas come back as their last saved value."""
    try:
        if kind == "xlsx":
            return _xlsx(path, sheet, max_rows)
        if kind == "xls":
            return _xls(path, sheet, max_rows)
        if kind == "ods":
            return _ods(path, sheet, max_rows)
        if kind == "csv":
            return _csv(path, max_rows)
    except SheetError:
        raise
    except Exception as e:  # noqa: BLE001 - a damaged file is a plain message, not a crash
        raise SheetError("The spreadsheet could not be read. Check that the file opens in Excel or LibreOffice.") from e
    raise SheetError(f"Spreadsheet type {kind!r} is not supported")


def _xlsx(path: Path, only: str | None, max_rows: int | None) -> list[Sheet]:
    book = load_workbook(path, data_only=True, read_only=True)
    out = []
    for ws in book.worksheets:
        if only and ws.title != only:
            continue
        rows = []
        for number, row in enumerate(ws.iter_rows(max_row=max_rows), start=1):  # read-only sheets yield empty rows too
            rows.append((number, [getattr(c, "value", None) for c in row]))
        out.append(Sheet(ws.title, rows))
    book.close()
    return out


def _xls(path: Path, only: str | None, max_rows: int | None) -> list[Sheet]:
    import xlrd
    book = xlrd.open_workbook(path)
    out = []
    for ws in book.sheets():
        if only and ws.name != only:
            continue
        n = ws.nrows if max_rows is None else min(ws.nrows, max_rows)
        out.append(Sheet(ws.name, [(i + 1, [None if v == "" else v for v in ws.row_values(i)]) for i in range(n)]))
    return out


def _csv(path: Path, max_rows: int | None) -> list[Sheet]:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp1256", "latin-1"):  # cp1256 is how older Arabic Excel saves CSV
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    rows = []
    for i, values in enumerate(csv.reader(text.splitlines())):
        if max_rows is not None and i >= max_rows:
            break
        rows.append((i + 1, [v if v != "" else None for v in values]))
    return [Sheet("csv", rows)]


def _ods(path: Path, only: str | None, max_rows: int | None) -> list[Sheet]:
    from odf import teletype
    from odf.opendocument import load
    from odf.table import Table, TableCell, TableRow
    doc = load(str(path))
    out = []
    for table in doc.spreadsheet.getElementsByType(Table):
        name = table.getAttribute("name")
        if only and name != only:
            continue
        rows: list[tuple[int, list]] = []
        number = 0
        for tr in table.getElementsByType(TableRow):
            repeat = int(tr.getAttribute("numberrowsrepeated") or 1)
            values: list = []
            for tc in tr.getElementsByType(TableCell):
                times = int(tc.getAttribute("numbercolumnsrepeated") or 1)
                kind = tc.getAttribute("valuetype")
                if kind in ("float", "percentage", "currency"):
                    v = float(tc.getAttribute("value"))
                elif kind == "string" or teletype.extractText(tc).strip():
                    v = teletype.extractText(tc).strip() or None
                else:
                    v = None
                values.extend([v] * min(times, 200))  # blank trailing columns are often repeated 16,000 times
            while values and values[-1] is None:
                values.pop()
            if not any(v is not None for v in values):
                number += repeat  # blank rows still take their row numbers, but are not kept (files end with a million of them)
                continue
            for _ in range(repeat):
                number += 1
                rows.append((number, list(values)))
            if max_rows is not None and number >= max_rows:
                break
        if max_rows is not None:
            rows = [r for r in rows if r[0] <= max_rows]
        out.append(Sheet(name, rows))
    return out
