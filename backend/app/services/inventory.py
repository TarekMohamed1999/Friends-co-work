"""The Inventory (M-70): extraction, chunking, search and helpers. Reference material the librarian agent can find; never memory, never a lesson."""

import re
import uuid
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.departments.tender.sheets import read_sheets
from app.agents.departments.tender.text import normalise_text
from app.models import EMBED_DIM, Agent, InventoryDocument, ProposedAction, Run

DOC_TYPES = ("price_list", "project_breakdown", "rate_analysis", "specification", "supplier_quotation", "other", "approved_breakdown")
UPLOAD_TYPES = tuple(t for t in DOC_TYPES if t != "approved_breakdown")  # the last one is only made by an approved push
SHEET_KINDS = {"xlsx": "xlsx", "xls": "xls", "ods": "ods", "csv": "csv"}
CHUNK = 700  # characters per chunk
OVERLAP = 80


def vec(v: list[float]) -> str:
    return "[" + ",".join(f"{x:.7g}" for x in v) + "]"


# ---- extraction and chunking (code) -----------------------------------------------------------------------------------------------------------------

def _row_text(values: list) -> str:
    return " | ".join(str(v).strip() for v in values if v not in (None, "") and str(v).strip())


def _is_header(values: list) -> bool:
    cells = [str(v).strip() for v in values if v not in (None, "")]
    return len(cells) >= 2 and sum(1 for c in cells if not re.fullmatch(r"[\d.,\s%-]+", c)) >= max(2, len(cells) * 0.7)


def sheet_chunks(name: str, rows: list[tuple[int, list]]) -> list[str]:
    """Table rows grouped into chunks of about CHUNK characters; every chunk starts with the sheet name and the header, so a row never loses its meaning."""
    header = ""
    body: list[str] = []
    for _n, values in rows:
        if not header and _is_header(values):
            header = _row_text(values)
            continue
        t = _row_text(values)
        if t:
            body.append(t)
    prefix = f"{name}" + (f" | columns: {header}" if header else "") + "\n"
    chunks, cur = [], prefix
    for line in body:
        if len(cur) + len(line) + 1 > CHUNK and cur != prefix:
            chunks.append(cur.strip())
            cur = prefix
        cur += line[:CHUNK] + "\n"
    if cur != prefix:
        chunks.append(cur.strip())
    return chunks


def text_chunks(txt: str) -> list[str]:
    txt = re.sub(r"[ \t]+", " ", txt).strip()
    out, i = [], 0
    while i < len(txt):
        end = min(len(txt), i + CHUNK)
        if end < len(txt):
            cut = max(txt.rfind("\n", i, end), txt.rfind(". ", i, end), txt.rfind("،", i, end))
            end = cut + 1 if cut > i + CHUNK // 2 else end
        out.append(txt[i:end].strip())
        i = end if end >= len(txt) else max(end - OVERLAP, i + 1)
    return [c for c in out if len(c) > 20]


class NotIndexable(Exception):
    """A file with nothing to read (a scan with no text layer, an empty sheet): a plain message for the Inventory list."""


class ScanOnly(NotIndexable):
    """A PDF with no text layer: the indexer may read its pages with a vision model."""


def extract_chunks(path: Path, kind: str) -> list[str]:
    if kind in SHEET_KINDS:
        chunks = []
        for sh in read_sheets(path, SHEET_KINDS[kind]):
            chunks.extend(sheet_chunks(sh.name, sh.rows))
        if not chunks:
            raise NotIndexable("The file has no readable rows")
        return chunks
    if kind == "pdf":
        from pypdf import PdfReader
        pages = [(p.extract_text() or "") for p in PdfReader(str(path)).pages]
        chunks = [c for t in pages for c in text_chunks(t)]
        if not chunks:
            raise ScanOnly("The PDF has no text layer (it is a scan)")
        return chunks
    raise NotIndexable(f"Files of type {kind} are not indexed yet")


def precedent_text(item: dict) -> str:
    """What an engineer-approved push leaves in the Inventory: the BOQ item, the title, the style and the breakdown the engineer approved."""
    lines = "; ".join(f"{b['table'].replace('_items', '')}: {b.get('item_label') or b.get('item')} x {b['qty_per_unit']:g}" for b in item.get("breakdown", []))
    return f"BOQ item: {item.get('source_text', '')}\nTemplate: {item.get('template_name', '')} ({item.get('uom') or '-'}, {item.get('style') or '-'} style)\nApproved breakdown: {lines}"[:3000]


# ---- price lists ------------------------------------------------------------------------------------------------------------------------------------

ITEM_WORDS = ("item", "description", "name", "material", "بيان", "الصنف", "الاسم", "وصف", "المادة", "البند")
UNIT_WORDS = ("unit", "uom", "وحدة", "الوحدة")
RATE_WORDS = ("price", "rate", "cost", "سعر", "السعر", "الفئة", "التكلفة")


def guess_columns(rows: list[tuple[int, list]]) -> dict | None:
    """Find the header row and the item, unit and rate columns by their words (English and Arabic). None when it cannot be told: the model is then asked once."""
    for idx, (_n, values) in enumerate(rows[:15]):
        low = [normalise_text(str(v)) for v in values]

        def col(words):
            return next((i for i, c in enumerate(low) if c and any(normalise_text(w) in c for w in words)), None)
        item, rate = col(ITEM_WORDS), col(RATE_WORDS)
        if item is not None and rate is not None and item != rate:
            unit = col(UNIT_WORDS)
            return {"header_index": idx, "item_col": item, "unit_col": unit if unit not in (item, rate) else None, "rate_col": rate}
    return None


def parse_price_rows(rows: list[tuple[int, list]], mapping: dict) -> tuple[list[dict], int]:
    """Price rows from a sheet by the column mapping. Rows with no item or no usable rate are counted as bad, never guessed."""
    out, bad = [], 0
    for _n, values in rows[mapping["header_index"] + 1:]:
        if not any(v not in (None, "") for v in values):
            continue
        try:
            name = str(values[mapping["item_col"]]).strip()
            raw = values[mapping["rate_col"]]
            rate = Decimal(str(raw).replace(",", "").strip())
        except (IndexError, InvalidOperation, ValueError):
            bad += 1
            continue
        if not name or name == "None" or rate <= 0:
            bad += 1
            continue
        unit = None
        if mapping.get("unit_col") is not None:
            try:
                unit = (str(values[mapping["unit_col"]]).strip() or None) if values[mapping["unit_col"]] is not None else None
            except IndexError:
                unit = None
        out.append({"item_name": name[:300], "unit": unit, "rate": rate})
    return out, bad


# ---- search (vector, cosine) -----------------------------------------------------------------------------------------------------------------------

async def search_chunks(db: AsyncSession, department_id: uuid.UUID, query: list[float], doc_types: list[str] | None = None, limit: int = 8) -> list[dict]:
    q = vec(query)
    sql = ("select c.id, c.document_id, c.text, d.title, d.doc_type, d.source, d.meta, d.created_at, 1 - (c.embedding <=> CAST(CAST(:q AS TEXT) AS vector)) as score "
           "from inventory_chunks c join inventory_documents d on d.id = c.document_id "
           "where d.department_id = :dept and d.enabled and d.status = 'ready' and c.embedding is not null " + ("and d.doc_type = ANY(CAST(:types AS TEXT[])) " if doc_types else "") +
           "order by c.embedding <=> CAST(CAST(:q AS TEXT) AS vector) limit :k")
    params: dict = {"q": q, "dept": department_id, "k": limit}
    if doc_types:
        params["types"] = list(doc_types)
    rows = (await db.execute(text(sql), params)).mappings().all()
    return [dict(r) for r in rows]


async def search_prices(db: AsyncSession, department_id: uuid.UUID, query: list[float], limit: int = 8) -> list[dict]:
    q = vec(query)
    sql = ("select p.id, p.document_id, p.item_name, p.unit, p.rate, p.currency, p.supplier, p.list_date, d.title, 1 - (p.embedding <=> CAST(CAST(:q AS TEXT) AS vector)) as score "
           "from inventory_prices p join inventory_documents d on d.id = p.document_id "
           "where d.department_id = :dept and d.enabled and d.status = 'ready' and d.doc_type in ('price_list', 'supplier_quotation') and p.embedding is not null "
           "order by p.embedding <=> CAST(CAST(:q AS TEXT) AS vector) limit :k")
    rows = (await db.execute(text(sql), {"q": q, "dept": department_id, "k": limit})).mappings().all()
    return [dict(r) for r in rows]


assert EMBED_DIM == 1536


class InventoryOff(Exception):
    """The indexer is not switched on (no model connection yet): a plain message for the user."""


async def start_indexing(db: AsyncSession, doc: InventoryDocument, user_id: uuid.UUID) -> Run:
    """Queue the run that reads and embeds a document; the caller enqueues the job with the user's token after commit."""
    from app.services import settings as settings_svc
    agent = (await db.execute(select(Agent).where(Agent.slug == "tender.indexer"))).scalar_one_or_none()
    if agent is None or not agent.is_enabled or agent.connection_id is None or not agent.model_id or not await settings_svc.get(db, "inventory.enabled"):
        raise InventoryOff("The Inventory is not switched on yet. Ask the administrator")
    values = await settings_svc.get_all(db)
    run = Run(agent_id=agent.id, department_id=doc.department_id, user_id=user_id, status="queued", input_fields={"document_id": str(doc.id)},
              fx_usd_egp=Decimal(str(values["fx.usd_egp"]["rate"])))
    db.add(run)
    await db.flush()
    return run


async def record_precedents(db: AsyncSession, user, run_id: uuid.UUID) -> list[Run]:
    """Learning from previous runs (M-70): a template the engineer approved and pushed leaves its BOQ item, title, style and final breakdown in the Inventory as an
    `approved_breakdown` document (source `run`), so later runs can find it like any reference. Only executed pushes with a breakdown; each once. Returns the indexing runs
    to enqueue. Nothing is recorded when the Inventory is off."""
    from app.services import push
    from app.services import settings as settings_svc
    agent = (await db.execute(select(Agent).where(Agent.slug == "tender.indexer"))).scalar_one_or_none()
    if agent is None or not agent.is_enabled or agent.connection_id is None or not agent.model_id or not await settings_svc.get(db, "inventory.enabled"):
        return []
    run = await db.get(Run, run_id)
    if run is None or run.user_id != user.id:
        return []
    props = (await db.execute(select(ProposedAction).where(ProposedAction.package_run_id == run_id, ProposedAction.status == "executed",
                                                           ProposedAction.target_name == push.FULL))).scalars().all()
    runs_: list[Run] = []
    for p in props:
        if not p.preview or p.preview.get("precedent"):
            continue
        tl = next((t for t in ((run.output or {}).get("templates") or (run.output or {}).get("lines") or []) if t.get("boq_item_no") == p.preview.get("key")), None)
        if not tl or not tl.get("breakdown"):
            continue
        doc = InventoryDocument(department_id=run.department_id, user_id=user.id, doc_type="approved_breakdown", title=(tl.get("template_name") or "Approved breakdown")[:200], source="run",
                                status="queued", meta={"text": precedent_text(tl), "run_id": str(run_id), "item_no": tl.get("boq_item_no"), "template": p.result_name})
        db.add(doc)
        await db.flush()
        runs_.append(await start_indexing(db, doc, user.id))
        p.preview = {**p.preview, "precedent": str(doc.id)}
    return runs_
