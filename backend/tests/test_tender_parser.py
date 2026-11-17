"""The ported BOQ parser (Sprint 2, C26): synthetic workbooks shaped like real client BOQs, plus the real sample when it is available."""

import glob
from pathlib import Path

import pytest
from odf.opendocument import OpenDocumentSpreadsheet
from odf.table import Table, TableCell, TableRow
from odf.text import P
from openpyxl import Workbook

from app.agents.departments.tender import uom
from app.agents.departments.tender.boq_sheet import boq_sheet_names, parse_boq
from app.agents.departments.tender.sheets import SheetError, cell_ref, read_sheets

HEADER = ["م", "بيان الاعمال", "الوحدة", "الكمية"]  # a client BOQ: no rates (M-22)
PRICED_HEADER = ["م", "بيان الاعمال", "الوحدة", "الكمية", "الفئة", "الاجمالي", None]

ROWS = [
    [None, "أولا : أعمال ترابية", None, None],
    [1, "بالمتر المكعب : حفر للاساسات", "م3", 100],
    [2, "بالمتر المكعب : ردم", "م3", 50],
    [None, "ملحوظة: القياس هندسي", None, None],
    [None, "ثانيا : أعمال الخرسانات", None, None],
    [1, "بالمتر المكعب : خرسانة مسلحة للأساسات والاعمدة والحوائط مقاومة 300 كجم/سم2", "م3", 10],
    [None, "ب لزوم الاعمدة", "م3", 5],
    [None, "ج - لزوم الحوائط", "م3", 4],
    [None, "الاجمالي", None, None],
    [None, "أعمال تنسيق الموقع العام", None, None],
    [1, "حفر", "م3", 10],
    [None, "الاجمالي", None, None],
]


def xlsx(tmp_path, rows, header=HEADER, extra_sheet=True):
    book = Workbook()
    if extra_sheet:
        book.active.title = "Cover"
        book.active.append(["Project", "اللؤلؤة"])
        sheet = book.create_sheet("BOQ")
    else:
        sheet = book.active
    sheet.append(["مقايسة الأعمال"])
    sheet.append(header)
    for row in rows:
        sheet.append(row)
    path = tmp_path / "boq.xlsx"
    book.save(path)
    return path


def test_finds_the_boq_sheet_among_others(tmp_path):
    assert boq_sheet_names(xlsx(tmp_path, ROWS), "xlsx") == ["BOQ"]


def test_section_paths_sub_letters_and_site_works(tmp_path):
    sheet = parse_boq(xlsx(tmp_path, ROWS), "xlsx")
    assert [line.boq_item_no for line in sheet.lines] == ["1.1", "1.2", "2.1", "2.1.ب", "2.1.ج", "SW-0.1"]
    assert "No section title" in sheet.lines[-1].problems[0]  # a site-works part with no section titles and no category: section 0, said so
    assert sheet.checks == [] and sheet.price_columns == []


def test_a_sub_item_is_its_own_line_and_carries_the_parent_text(tmp_path):  # M-23
    lines = parse_boq(xlsx(tmp_path, ROWS), "xlsx").lines
    parent, b, c = lines[2], lines[3], lines[4]
    assert parent.parent_text == "" and parent.qty == 10 and "مقاومة 300" in parent.description  # the parent row is a line too
    assert (b.item_no, b.qty, b.unit_text) == ("ب", 5, "م3") and b.parent_text == parent.description
    assert c.parent_text == parent.description
    assert "مقاومة 300" not in b.description  # the specification is only in the parent
    assert lines[0].parent_text == lines[1].parent_text == ""


def test_notes_sections_and_totals_are_not_lines(tmp_path):
    sheet = parse_boq(xlsx(tmp_path, ROWS), "xlsx")
    assert {s.kind for s in sheet.skipped} == {"section", "note", "total", "part"}


def test_every_line_cites_its_cells(tmp_path):
    line = parse_boq(xlsx(tmp_path, ROWS), "xlsx").lines[0]
    assert (line.sheet, line.row, line.desc_cell, line.qty_cell) == ("BOQ", 4, "B4", "D4")  # title row 1, header row 2, section row 3


def test_a_priced_file_has_its_price_columns_listed_and_ignored(tmp_path):  # M-25
    rows = [[None, "أولا : أعمال ترابية", None, None, None, None, None],
            [1, "حفر", "م3", "١٠٠", 10, 1000, None], [2, "ردم", "م3", 50, 20, 1000, None], [None, "الاجمالي", None, None, None, 2000, None]]
    sheet = parse_boq(xlsx(tmp_path, rows, PRICED_HEADER, extra_sheet=False), "xlsx")
    assert [(p.role, p.column, p.cells_with_values) for p in sheet.price_columns] == [("rate", "E", 2), ("total", "F", 3)]
    assert [(line.qty, line.unit_text) for line in sheet.lines] == [(100.0, "م3"), (50.0, "م3")]  # Arabic digits read, prices nowhere
    assert not any(hasattr(line, name) for line in sheet.lines for name in ("rate", "total", "client_rate"))


def test_decimal_numbers_are_read_as_written():
    from app.agents.departments.tender.boq_sheet import _number, _text
    assert _number("1.5") == 1.5 and _number("١٫٥") == 1.5 and _number("1,250.5") == 1250.5 and _number("١٠٠") == 100.0
    assert _number("abc") is None and _number(True) is None and _number("") is None
    assert _text(1.0) == "1" and _text(2.5) == "2.5" and _text(None) == ""


def test_a_line_without_a_quantity_is_reported(tmp_path):
    rows = [[None, "أولا : أعمال ترابية", None, None, None, None, None], [1, "حفر", "م3", None, 10, 10, None]]
    line = parse_boq(xlsx(tmp_path, rows, PRICED_HEADER, extra_sheet=False), "xlsx").lines[0]
    assert line.qty is None and line.qty_cell is None and "No quantity." in line.problems


def test_restarted_numbering_without_a_section_title_is_a_new_section(tmp_path):
    rows = [[None, "أولا : أعمال", None, None], [1, "حفر", "م3", 1], [2, "ردم", "م3", 1], [1, "خرسانة", "م3", 1]]
    sheet = parse_boq(xlsx(tmp_path, rows, extra_sheet=False), "xlsx")
    assert [line.boq_item_no for line in sheet.lines] == ["1.1", "1.2", "2.1"]
    assert not sheet.checks


def test_no_boq_sheet_is_a_plain_error(tmp_path):
    book = Workbook()
    book.active.append(["a", "b"])
    path = tmp_path / "x.xlsx"
    book.save(path)
    with pytest.raises(SheetError, match="No sheet with a BOQ header"):
        parse_boq(path, "xlsx")
    with pytest.raises(SheetError, match="could not be read"):
        read_sheets(tmp_path / "missing.xlsx", "xlsx")


def test_csv_with_arabic_text_and_windows_encoding(tmp_path):
    path = tmp_path / "boq.csv"
    text = "م,بيان الاعمال,الوحدة,الكمية\n,أولا : أعمال ترابية,,\n1,حفر للاساسات,م3,100\n2,ردم,م3,\"1,250\"\n"
    path.write_bytes(text.encode("cp1256"))
    sheet = parse_boq(path, "csv")
    assert [(line.boq_item_no, line.qty) for line in sheet.lines] == [("1.1", 100.0), ("1.2", 1250.0)]


def test_ods_file_reads_like_xlsx(tmp_path):
    doc = OpenDocumentSpreadsheet()
    table = Table(name="BOQ")
    for values in [["x"], HEADER, *ROWS[:3]]:
        tr = TableRow()
        for v in values:
            if isinstance(v, (int, float)):
                tc = TableCell(valuetype="float", value=v)
                tc.addElement(P(text=str(v)))
            else:
                tc = TableCell(valuetype="string")
                tc.addElement(P(text="" if v is None else v))
            tr.addElement(tc)
        table.addElement(tr)
    doc.spreadsheet.addElement(table)
    path = tmp_path / "boq.ods"
    doc.save(str(path))
    sheet = parse_boq(path, "ods")
    assert [(line.boq_item_no, line.qty, line.unit_text) for line in sheet.lines] == [("1.1", 100.0, "م3"), ("1.2", 50.0, "م3")]
    assert cell_ref(2, 3) == "D2"


def test_units_map_to_the_erp_uom_the_erp_has():
    known = ["Cubic Meter", "SQ-Meter", "Meter - L", "K.G", "TON", "Nos", "Each"]
    expected = {"م3": "Cubic Meter", "م٣": "Cubic Meter", "m3": "Cubic Meter", "م2": "SQ-Meter", "م.ط": "Meter - L", "م ط": "Meter - L",
                "كجم": "K.G", "طن": "TON", "عدد": "Each", "NOS": "Nos", "Cubic Meter": "Cubic Meter", "cubic-meter": "Cubic Meter"}
    for text, name in expected.items():
        assert uom.match_uom(text, known) == name, text
    assert uom.match_uom("مقطوعية", known) is None  # the ERP has no Lump Sum here: ask
    assert uom.match_uom("", known) is None and uom.match_uom(None, known) is None
    assert uom.match_uom("م3", ["Each"]) is None  # the ERP has no cubic unit: ask, never guess
    assert uom.match_uom("م3", []) == "Cubic Meter"  # the list could not be read: the ERP checks it later


def test_closest_units_start_with_synonyms_the_erp_has():
    known = ["Each", "Nos", "TON", "K.G", "Cubic Meter"]
    assert uom.closest("عدد", known)[:2] == ["Each", "Nos"]
    assert len(uom.closest("???", known)) == 5 and set(uom.closest("???", known)) <= set(known)


SAMPLE = glob.glob("/home/frappe/contracting-hub/samples/*.xlsx")


@pytest.mark.skipif(not SAMPLE, reason="the contracting-hub sample BOQ is not on this machine")
def test_s15_the_real_sample_workbook_gives_the_83_lines_of_the_hubs_saved_run():
    import json
    sheet = parse_boq(Path(SAMPLE[0]), "xlsx", "BOQ")
    hub = json.load(open("/home/frappe/contracting-hub/samples/results/boq-model-run.json"))["choices"]
    assert sorted(line.boq_item_no for line in sheet.lines) == sorted(hub)
    assert len(sheet.lines) == 83 and sheet.checks == []
    assert [p.role for p in sheet.price_columns] == ["rate", "total"]  # the sample is a priced workbook: ignored, listed
    subs = [line for line in sheet.lines if line.parent_text]
    assert {line.boq_item_no for line in subs} >= {"3.1.ب", "3.1.ج", "3.1.د"}
    assert all(line.parent_text and line.qty for line in subs)
