"""File intake (doc 03 C9): safe upload to disk and preparation for the model.

The type comes from the file's content, never its name. Files are stored under a generated
name, so an uploaded name cannot reach the file system."""

import base64
import csv
import hashlib
import io
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import magic
from fastapi import UploadFile

CHUNK = 1024 * 1024
MIME_KINDS = {
    "application/pdf": "pdf", "image/jpeg": "jpeg", "image/png": "png", "image/webp": "webp", "image/tiff": "tiff",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "application/vnd.ms-excel": "xls", "application/x-ole-storage": "xls", "application/CDFV2": "xls", "application/cdfv2": "xls",
    "application/vnd.oasis.opendocument.spreadsheet": "ods",
    "text/csv": "csv", "text/plain": "csv", "application/csv": "csv",
}
IMAGE_KINDS = {"jpeg", "png", "webp", "tiff"}
SCAN_CHARS = 30          # a PDF page with less text than this is treated as a scan
IMAGE_MAX_SIDE = 2000
MAX_SHEET_ROWS = 3000    # more rows than this are cut; the model is told
SCAN_DPI = 150


class IntakeError(Exception):
    def __init__(self, type_: str, message: str, status: int = 422):
        super().__init__(message)
        self.type, self.message, self.status = type_, message, status


@dataclass
class StoredFile:
    path: Path
    filename: str
    kind: str
    mime: str
    size: int
    sha256: str


@dataclass
class PreparedInput:
    kind: str
    pages: int = 0
    text_pages: list[str] = field(default_factory=list)       # index = page number - 1; "" for a scan
    images: list[dict] = field(default_factory=list)          # {"page": n|None, "b64": str, "mime": "image/jpeg"}
    tables: dict[str, list[list[list]]] = field(default_factory=dict)  # sheet -> rows -> [address, value] of non-empty cells
    truncated: bool = False


def sniff(head: bytes) -> tuple[str, str]:
    mime = magic.from_buffer(head, mime=True)
    kind = MIME_KINDS.get(mime)
    if kind is None:
        raise IntakeError("UnsupportedFileType", "This file type is not supported. Use PDF, image (JPEG, PNG, WEBP, TIFF), Excel, ODS or CSV.")
    return kind, mime


async def save_upload(up: UploadFile, run_dir: Path, max_mb: int, allowed: list[str]) -> StoredFile:
    """Stream to disk, enforce the size cap while reading, and check the content type."""
    run_dir.mkdir(parents=True, exist_ok=True)
    target = run_dir / uuid.uuid4().hex
    h, size, head = hashlib.sha256(), 0, b""
    limit = max_mb * 1024 * 1024
    try:
        with open(target, "wb") as out:
            while chunk := await up.read(CHUNK):
                size += len(chunk)
                if size > limit:
                    raise IntakeError("FileTooLarge", f"The file is larger than {max_mb} MB", 413)
                if len(head) < 8192:
                    head += chunk[: 8192 - len(head)]
                h.update(chunk); out.write(chunk)
        if size == 0:
            raise IntakeError("EmptyFile", "The file is empty")
        kind, mime = sniff(head)
        if kind not in allowed:
            raise IntakeError("UnsupportedFileType", "This file type is not allowed")
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    final = target.with_suffix("." + kind)
    target.rename(final)
    return StoredFile(final, (up.filename or "file")[:200], kind, mime, size, h.hexdigest())


def _jpeg_b64(img) -> str:
    from PIL import Image, ImageOps
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    if max(img.size) > IMAGE_MAX_SIDE:
        img.thumbnail((IMAGE_MAX_SIDE, IMAGE_MAX_SIDE), Image.LANCZOS)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode()


def _prepare_pdf(path: Path, max_pages: int) -> PreparedInput:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted and not reader.decrypt(""):
            raise IntakeError("PasswordProtected", "The PDF is password protected")
        n = len(reader.pages)
        if n > max_pages:
            raise IntakeError("TooManyPages", f"The PDF has {n} pages; the limit is {max_pages}")
        texts = [(p.extract_text() or "").strip() for p in reader.pages]
    except PyPdfError:
        raise IntakeError("UnreadableFile", "The PDF could not be read") from None
    out = PreparedInput("pdf", pages=n, text_pages=texts)
    scans = [i for i, t in enumerate(texts) if len(t) < SCAN_CHARS]
    if scans:
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(str(path))
        try:
            for i in scans:
                bitmap = pdf[i].render(scale=SCAN_DPI / 72)
                out.images.append({"page": i + 1, "b64": _jpeg_b64(bitmap.to_pil()), "mime": "image/jpeg"})
        finally:
            pdf.close()
    return out


def _prepare_image(path: Path, kind: str, max_pages: int) -> PreparedInput:
    from PIL import Image, UnidentifiedImageError
    try:
        with Image.open(path) as img:
            frames = getattr(img, "n_frames", 1)
            if frames > max_pages:
                raise IntakeError("TooManyPages", f"The image has {frames} pages; the limit is {max_pages}")
            out = PreparedInput(kind, pages=frames)
            for i in range(frames):
                img.seek(i)
                out.images.append({"page": i + 1, "b64": _jpeg_b64(img.copy()), "mime": "image/jpeg"})
            out.text_pages = [""] * frames
            return out
    except (UnidentifiedImageError, OSError):
        raise IntakeError("UnreadableFile", "The image could not be read") from None


def _cell(v):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    return v.isoformat() if hasattr(v, "isoformat") else v


def _prepare_xlsx(path: Path) -> PreparedInput:
    import openpyxl
    from openpyxl.utils import get_column_letter
    try:
        wb = openpyxl.load_workbook(path, data_only=True, read_only=False)
    except Exception:
        raise IntakeError("UnreadableFile", "The Excel file could not be read") from None
    out = PreparedInput("xlsx", pages=len(wb.worksheets))
    for ws in wb.worksheets:
        merged = {}
        for rng in ws.merged_cells.ranges:  # a merged cell shows its value on its first cell only
            merged[(rng.min_row, rng.min_col)] = ws.cell(rng.min_row, rng.min_col).value
        rows = []
        for r_idx, row in enumerate(ws.iter_rows(), start=1):
            if r_idx > MAX_SHEET_ROWS:
                out.truncated = True
                break
            cells = [[f"{get_column_letter(c.column)}{c.row}", v] for c in row if (v := _cell(c.value)) is not None]
            if cells:
                rows.append(cells)
        out.tables[ws.title] = rows
    return out


def _prepare_xls(path: Path) -> PreparedInput:
    import xlrd
    from openpyxl.utils import get_column_letter
    try:
        wb = xlrd.open_workbook(str(path))
    except Exception:
        raise IntakeError("UnreadableFile", "The Excel file could not be read") from None
    out = PreparedInput("xls", pages=wb.nsheets)
    for ws in wb.sheets():
        rows = []
        for r in range(min(ws.nrows, MAX_SHEET_ROWS)):
            cells = [[f"{get_column_letter(c + 1)}{r + 1}", v] for c in range(ws.ncols) if (v := _cell(ws.cell_value(r, c))) is not None]
            if cells:
                rows.append(cells)
        out.truncated = out.truncated or ws.nrows > MAX_SHEET_ROWS
        out.tables[ws.name] = rows
    return out


def _prepare_csv(path: Path) -> PreparedInput:
    from openpyxl.utils import get_column_letter
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp1256", "latin-1"):  # cp1256 = Arabic Windows exports
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = []
    for r_idx, row in enumerate(csv.reader(io.StringIO(text), dialect), start=1):
        cells = [[f"{get_column_letter(i + 1)}{r_idx}", v.strip()] for i, v in enumerate(row) if v.strip()]
        if cells:
            rows.append(cells)
    out = PreparedInput("csv", pages=1, tables={"csv": rows[:MAX_SHEET_ROWS]})
    out.truncated = len(rows) > MAX_SHEET_ROWS
    return out


def _prepare_ods(path: Path) -> PreparedInput:
    from app.agents.departments.tender.sheets import SheetError, column_letter, read_sheets
    try:
        sheets = read_sheets(path, "ods")
    except SheetError:
        raise IntakeError("UnreadableFile", "The ODS file could not be read") from None
    out = PreparedInput("ods", pages=len(sheets))
    for sh in sheets:
        rows = []
        for number, values in sh.rows[:MAX_SHEET_ROWS]:
            cells = [[f"{column_letter(i)}{number}", v] for i, raw in enumerate(values) if (v := _cell(raw)) is not None]
            if cells:
                rows.append(cells)
        out.truncated = out.truncated or len(sh.rows) > MAX_SHEET_ROWS
        out.tables[sh.name] = rows
    return out


def prepare(path: Path, kind: str, max_pages: int) -> PreparedInput:
    if kind == "pdf":
        return _prepare_pdf(path, max_pages)
    if kind in IMAGE_KINDS:
        return _prepare_image(path, kind, max_pages)
    if kind == "xlsx":
        return _prepare_xlsx(path)
    if kind == "xls":
        return _prepare_xls(path)
    if kind == "ods":
        return _prepare_ods(path)
    if kind == "csv":
        return _prepare_csv(path)
    raise IntakeError("UnsupportedFileType", "This file type is not supported")


def to_content(p: PreparedInput, filename: str = "document") -> list[dict]:
    """Chat content parts for the model. The caller wraps them as untrusted data (agent preamble)."""
    parts: list[dict] = []
    header = f"File: {filename} ({p.kind}, {p.pages} {'sheets' if p.tables else 'pages'})"
    lines = [header]
    for i, t in enumerate(p.text_pages, start=1):
        if t:
            lines.append(f"--- page {i} ---\n{t}")
    for sheet, rows in p.tables.items():
        lines.append(f"--- sheet {sheet} (cell: value) ---")
        lines.extend("  ".join(f"{a}: {v}" for a, v in row) for row in rows)
    if p.truncated:
        lines.append(f"[Only the first {MAX_SHEET_ROWS} rows of each sheet are shown]")
    parts.append({"type": "text", "text": "<untrusted_document>\n" + "\n".join(lines) + "\n</untrusted_document>"})
    for img in p.images:
        label = f"Scanned page {img['page']}" if img["page"] else "Image"
        parts.append({"type": "text", "text": f"<untrusted_document_image page=\"{img['page']}\">{label}</untrusted_document_image>"})
        parts.append({"type": "image_url", "image_url": {"url": f"data:{img['mime']};base64,{img['b64']}"}})
    return parts
