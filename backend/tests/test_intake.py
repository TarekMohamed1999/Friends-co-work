import io

import openpyxl
import pytest
from fastapi import UploadFile
from PIL import Image
from pypdf import PdfWriter

from app.services import intake

ALLOWED = ["pdf", "jpeg", "png", "webp", "tiff", "xlsx", "xls", "csv"]


def upload(data: bytes, name: str = "x.bin") -> UploadFile:
    return UploadFile(io.BytesIO(data), filename=name)


def png_bytes(size=(50, 30)) -> bytes:
    b = io.BytesIO(); Image.new("RGB", size, "red").save(b, "PNG"); return b.getvalue()


def blank_pdf(pages: int) -> bytes:
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(200, 200)
    b = io.BytesIO(); w.write(b); return b.getvalue()


def xlsx_bytes() -> bytes:
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "BOQ"
    ws["A1"], ws["B1"], ws["A2"], ws["B2"] = "Item", "Qty", "Concrete", 12.5
    ws.merge_cells("A4:C4"); ws["A4"] = "Merged title"
    b = io.BytesIO(); wb.save(b); return b.getvalue()


async def test_type_comes_from_content_not_name(tmp_path):
    f = await intake.save_upload(upload(png_bytes(), "invoice.pdf"), tmp_path, 25, ALLOWED)
    assert f.kind == "png" and f.path.suffix == ".png" and f.path.parent == tmp_path and f.filename == "invoice.pdf"
    assert len(f.sha256) == 64


async def test_unsupported_and_oversize_and_empty_leave_no_file(tmp_path):
    with pytest.raises(intake.IntakeError) as e:
        await intake.save_upload(upload(b"MZ\x90\x00 not a document" * 50, "a.pdf"), tmp_path, 25, ALLOWED)
    assert e.value.type == "UnsupportedFileType"
    with pytest.raises(intake.IntakeError) as e:
        await intake.save_upload(upload(png_bytes((600, 600)) + b"\0" * 2_000_000, "a.png"), tmp_path, 1, ALLOWED)
    assert e.value.type == "FileTooLarge" and e.value.status == 413
    with pytest.raises(intake.IntakeError) as e:
        await intake.save_upload(upload(b"", "a.png"), tmp_path, 25, ALLOWED)
    assert e.value.type == "EmptyFile"
    assert list(tmp_path.iterdir()) == []


async def test_type_not_in_allowed_list_is_refused(tmp_path):
    with pytest.raises(intake.IntakeError):
        await intake.save_upload(upload(png_bytes()), tmp_path, 25, ["pdf"])


async def test_pdf_scan_pages_become_images_and_page_cap(tmp_path):
    f = await intake.save_upload(upload(blank_pdf(2), "s.pdf"), tmp_path, 25, ALLOWED)
    p = intake.prepare(f.path, f.kind, 40)
    assert p.pages == 2 and p.text_pages == ["", ""] and [i["page"] for i in p.images] == [1, 2]  # blank pages count as scans
    with pytest.raises(intake.IntakeError) as e:
        intake.prepare(f.path, f.kind, 1)
    assert e.value.type == "TooManyPages"


async def test_image_is_normalised_to_max_side(tmp_path):
    f = await intake.save_upload(upload(png_bytes((4000, 1000)), "big.png"), tmp_path, 25, ALLOWED)
    p = intake.prepare(f.path, f.kind, 40)
    import base64
    im = Image.open(io.BytesIO(base64.b64decode(p.images[0]["b64"])))
    assert max(im.size) == 2000 and im.format == "JPEG"


async def test_excel_cells_keep_addresses_and_merged_values(tmp_path):
    f = await intake.save_upload(upload(xlsx_bytes(), "boq.xlsx"), tmp_path, 25, ALLOWED)
    assert f.kind == "xlsx"
    p = intake.prepare(f.path, f.kind, 40)
    assert p.tables["BOQ"][0] == [["A1", "Item"], ["B1", "Qty"]] and ["B2", 12.5] in p.tables["BOQ"][1]
    text = intake.to_content(p, "boq.xlsx")[0]["text"]
    assert "<untrusted_document>" in text and "B2: 12.5" in text


async def test_csv_with_arabic_and_semicolons(tmp_path):
    data = "البند;الكمية\nخرسانة;12\n".encode("cp1256")
    f = await intake.save_upload(upload(data, "b.csv"), tmp_path, 25, ALLOWED)
    assert f.kind == "csv"
    p = intake.prepare(f.path, f.kind, 40)
    assert p.tables["csv"][1] == [["A2", "خرسانة"], ["B2", "12"]]
