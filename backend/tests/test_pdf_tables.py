"""T1 text-layer PDFs: a hand-built PDF (Helvetica, no fonts to embed) becomes sheet rows and then the same BOQ lines as a spreadsheet."""

import pytest

from app.agents.departments.tender.boq_sheet import parse_boq_pdf
from app.agents.departments.tender.pdf_tables import _fix_unit, read_pdf_rows
from app.agents.departments.tender.sheets import SheetError

# Column x positions (points) of the test layout: item no, description, unit, quantity
X = {"no": 40, "desc": 90, "unit": 400, "qty": 460}
HEADER = [(X["no"], "No"), (X["desc"], "Description"), (X["unit"], "Unit"), (X["qty"], "Quantity")]


def make_pdf(pages: list[list[tuple[float, float, str]]]) -> bytes:
    """A minimal PDF: each page is a list of (x, y, text); y is from the top of an A4 page."""
    objs: list[bytes] = []

    def add(b: bytes) -> int:
        objs.append(b)
        return len(objs)

    add(b"<< /Type /Catalog /Pages 2 0 R >>")
    add(b"")  # pages, filled in below
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    kids = []
    for items in pages:
        stream = "".join(f"BT /F1 11 Tf {x} {842 - y} Td ({t.replace('(', '[').replace(')', ']')}) Tj ET\n" for x, y, t in items).encode()
        content = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"endstream")
        kids.append(add(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents %d 0 R /Resources << /Font << /F1 %d 0 R >> >> >>" % (content, font)))
    objs[1] = b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % k for k in kids) + b"] /Count %d >>" % len(kids)
    out = b"%PDF-1.4\n"
    offsets = []
    for i, o in enumerate(objs, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, xref)


def row(y, no, desc, unit, qty):
    return [(X["no"], y, no), (X["desc"], y, desc), (X["unit"], y, unit), (X["qty"], y, qty)]


def write(tmp_path, pages):
    path = tmp_path / "boq.pdf"
    path.write_bytes(make_pdf(pages))
    return path


PAGE1 = [(x, 60, t) for x, t in HEADER] + [(90, 100, "First : Excavation works"),
                                          *row(130, "1", "Excavate for foundations in all soil types", "m3", "1,200"),
                                          *row(180, "2", "Backfill with clean sand", "m3", "300")]
PAGE2 = [*row(60, "3", "Concrete blinding 100 mm thick", "m2", "75.5")]  # the header is not repeated on this page


def test_lines_continue_across_pages_without_a_repeated_header(tmp_path):
    boq = parse_boq_pdf(write(tmp_path, [PAGE1, PAGE2]))
    assert [(x.boq_item_no, x.unit_text, x.qty, x.page) for x in boq.lines] == [("0.1", "m3", 1200.0, 1), ("0.2", "m3", 300.0, 1), ("0.3", "m2", 75.5, 2)]
    assert boq.lines[0].description == "Excavate for foundations in all soil types" and boq.lines[0].desc_cell == "page 1"
    assert boq.pages_not_read == []


def test_a_repeated_header_on_every_page_is_not_a_line(tmp_path):
    page2 = [(x, 60, t) for x, t in HEADER] + [*row(90, "3", "Concrete blinding", "m2", "75")]
    boq = parse_boq_pdf(write(tmp_path, [PAGE1, page2]))
    assert [x.boq_item_no for x in boq.lines] == ["0.1", "0.2", "0.3"]


def test_values_beside_a_block_of_lines_belong_to_one_row_and_close_rows_do_not_merge(tmp_path):
    page = [(x, 60, t) for x, t in HEADER] + [
        (X["no"], 150, "1"), (X["unit"], 150, "m3"), (X["qty"], 150, "830"),
        (90, 130, "Reinforced concrete for foundations"), (90, 143, "including formwork and curing"), (90, 156, "to the specification"),
        *row(169, "2", "For columns", "m3", "420"),
        *row(182, "3", "For walls", "m3", "185"),
    ]
    boq = parse_boq_pdf(write(tmp_path, [page]))
    assert [(x.item_no, x.qty) for x in boq.lines] == [("1", 830.0), ("2", 420.0), ("3", 185.0)]
    assert "formwork" in boq.lines[0].description and boq.lines[1].description == "For columns"


def test_a_page_without_text_is_listed_not_read_and_the_text_pages_are_kept(tmp_path):
    boq = parse_boq_pdf(write(tmp_path, [PAGE1, [], PAGE2]))
    assert boq.pages_not_read == [2]
    assert [x.qty for x in boq.lines] == [1200.0, 300.0, 75.5] and boq.lines[2].page == 3


def test_a_pdf_with_no_text_at_all_is_a_scan(tmp_path):
    with pytest.raises(SheetError, match="no text layer"):
        parse_boq_pdf(write(tmp_path, [[], []]))


def test_a_pdf_with_text_but_no_boq_header_is_refused(tmp_path):
    with pytest.raises(SheetError, match="No BOQ header"):
        parse_boq_pdf(write(tmp_path, [[(60, 100, "Some letter about the project, nothing tabular in it at all.")]]))


def test_damaged_pdf_is_a_plain_message(tmp_path):
    path = tmp_path / "bad.pdf"
    path.write_bytes(b"%PDF-1.4 not really")
    with pytest.raises(SheetError, match="could not be read"):
        read_pdf_rows(path)


@pytest.mark.parametrize("raw,fixed", [("3م", "م3"), ("2 م", "م2"), (".م ط", "م.ط"), ("م3", "م3"), ("Nos", "Nos"), ("m.l", "m.l")])
def test_arabic_units_come_out_in_spreadsheet_order(raw, fixed):
    assert _fix_unit(raw) == fixed


def test_arabic_pdf_made_by_libreoffice_reads_like_its_spreadsheet():
    """tests/data/boq_ar.pdf is the Arabic test workbook of test_boq_parser_agent printed by LibreOffice (right-to-left, wrapped lines, م3 and م.ط)."""
    from pathlib import Path
    boq = parse_boq_pdf(Path(__file__).parent / "data" / "boq_ar.pdf")
    assert [(x.boq_item_no, x.unit_text, x.qty) for x in boq.lines] == [
        ("1.1", "م3", 100.0), ("1.2", "م3", 50.0), ("2.1", "م3", 10.0), ("2.1.ب", "م3", 5.0), ("2.3", "مقطوعية", 2.0), ("2.4", "م.ط", 7.0)]
    assert boq.lines[3].parent_text and all(x.page == 1 for x in boq.lines)


def test_a_figure_on_the_amount_row_below_an_item_is_that_items_quantity():
    """Real run: pages print the item, a "which total in m3" row and an "only ... (words)" row holding the unit and figure. The model filed the
    figure under "total", so the items had no quantity and were dropped as notes (items 6-10 of the sample)."""
    from app.agents.departments.tender.boq_sheet import parse_boq_scans
    from app.agents.departments.tender.scan_reader import ScanPage, ScanRow, to_dicts
    page = ScanPage(rows=[
        ScanRow(kind="line", item_no="٦", description="بالمتر المكعب توريد وعمل خرسانة عادية"),
        ScanRow(kind="total", description="ما جميعه بالمتر المكعب"),
        ScanRow(kind="total", description="فقط ستمائة ثمانية وثمانون لا غير", unit="م٣", quantity_text="٦٨٨", quote="م٣ ٦٨٨", confidence=0.99),
        ScanRow(kind="line", item_no="٧", description="بالمتر المكعب خرسانة مسلحة"),
        ScanRow(kind="total", description="فقط ألفان وستمائة وخمسة وعشرون لا غير", unit="م٣", quantity_text="٢٦٢٥", quote="م٣ ٢٦٢٥", confidence=0.99),
    ])
    rows = to_dicts(page, 0.8)
    assert [r["kind"] for r in rows] == ["line", "total", "line"]  # the amount rows that carried a figure were used up
    boq = parse_boq_scans({11: rows}, [])
    assert [(x.qty, x.page) for x in boq.lines] == [(688.0, 11), (2625.0, 11)]
    assert all(any("amount row below" in p for p in x.problems) for x in boq.lines)  # the engineer confirms a moved quantity
    inline = to_dicts(ScanPage(rows=[ScanRow(kind="line", item_no="1", description="حفر", unit="م3", quantity_text="9750", quote="م3 9750"),
                                     ScanRow(kind="total", description="فقط", unit="م3", quantity_text="55", quote="55")]), 0.8)
    assert inline[0]["quantity_text"] == "9750" and inline[0]["flag"] is None  # a line with its own quantity is untouched
