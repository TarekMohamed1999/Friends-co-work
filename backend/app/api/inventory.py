"""The Inventory API (M-70): a department's reference documents. Members read and upload; the uploader or an admin deletes. Documents are indexed by the hidden
indexer agent; the librarian agent finds them at run time. Nothing here is memory: it never changes an agent's rules."""

import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user, department_or_404, err
from app.core import queue
from app.core.config import get_config
from app.core.db import get_db
from app.core.security import encrypt
from app.models import InventoryChunk, InventoryDocument, InventoryPrice, User
from app.services import audit, authz, intake
from app.services import inventory as inv
from app.services import settings as settings_svc

router = APIRouter(prefix="/api/v1")


def _dir(doc_id) -> Path:
    return get_config().files_dir / "inventory" / str(doc_id)


def _out(d: InventoryDocument, uploader: str | None) -> dict:
    meta = d.meta or {}
    return {"id": str(d.id), "title": d.title, "doc_type": d.doc_type, "source": d.source, "status": d.status, "error": d.error, "enabled": d.enabled, "filename": d.filename,
            "chunk_count": d.chunk_count, "price_rows": d.price_rows, "notes": d.notes, "uploader": uploader, "created_at": d.created_at.isoformat() if d.created_at else None,
            "supplier": meta.get("supplier"), "currency": meta.get("currency"), "list_date": meta.get("list_date"), "bad_rows": meta.get("bad_rows", 0)}


async def _doc_for(db: AsyncSession, user: User, doc_id: str) -> InventoryDocument:
    try:
        d = await db.get(InventoryDocument, uuid.UUID(doc_id))
    except ValueError:
        d = None
    if d is None:
        raise err(404, "NotFound", "Document not found")
    from app.models import Department
    dept = await db.get(Department, d.department_id)
    if not await authz.is_member(db, user, dept):
        raise err(404, "NotFound", "Document not found")  # another department's documents are not even visible
    return d


def _may_change(user: User, d: InventoryDocument) -> bool:
    return user.is_admin or d.user_id == user.id


@router.post("/departments/{slug}/inventory", status_code=202)
async def upload(slug: str, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    dept = await department_or_404(db, slug)
    if not await authz.is_member(db, user, dept):
        raise err(403, "PermissionError", "You do not have access to this department")
    form = await request.form()
    doc_type = str(form.get("doc_type") or "").strip()
    if doc_type not in inv.UPLOAD_TYPES:
        raise err(422, "ValidationError", "Choose the type of the document")
    up = form.get("file")
    if up is None or not hasattr(up, "read") or not getattr(up, "filename", ""):
        raise err(422, "ValidationError", "Choose a file")
    values = await settings_svc.get_all(db)
    doc = InventoryDocument(department_id=dept.id, user_id=user.id, doc_type=doc_type, title=(str(form.get("title") or "").strip() or up.filename)[:200],
                            notes=str(form.get("notes") or "").strip()[:2000], source="upload", status="queued",
                            meta={k: str(form.get(k)).strip()[:120] for k in ("supplier", "currency", "list_date", "project") if str(form.get(k) or "").strip()})
    db.add(doc)
    await db.flush()
    try:
        stored = await intake.save_upload(up, _dir(doc.id), int(values["upload.max_mb"]), [k for k in inv.SHEET_KINDS] + ["pdf"])
    except intake.IntakeError as e:
        await db.rollback()
        raise err(e.status, e.type, e.message) from None
    doc.filename, doc.storage_path = stored.filename, str(stored.path)
    try:
        run = await inv.start_indexing(db, doc, user.id)
    except inv.InventoryOff as e:
        await db.rollback()
        shutil.rmtree(_dir(doc.id), ignore_errors=True)
        raise err(409, "InventoryOff", str(e)) from None
    audit.record(db, "inventory_uploaded", user.id, "inventory_document", doc.id, after={"type": doc_type, "department": slug})
    token = request.cookies.get(get_config().session_cookie, "")
    await db.commit()
    await queue.enqueue("execute_run", str(run.id), encrypt(token))
    return {"id": str(doc.id), "status": doc.status}


@router.get("/departments/{slug}/inventory")
async def listing(slug: str, type: str | None = None, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    dept = await department_or_404(db, slug)
    if not await authz.is_member(db, user, dept):
        raise err(403, "PermissionError", "You do not have access to this department")
    q = select(InventoryDocument, User.full_name).outerjoin(User, User.id == InventoryDocument.user_id).where(InventoryDocument.department_id == dept.id)
    if type:
        q = q.where(InventoryDocument.doc_type == type)
    rows = (await db.execute(q.order_by(InventoryDocument.created_at.desc()).limit(500))).all()
    counts = dict((await db.execute(select(InventoryDocument.doc_type, func.count()).where(InventoryDocument.department_id == dept.id).group_by(InventoryDocument.doc_type))).all())
    ready = bool(await settings_svc.get(db, "inventory.enabled"))
    return {"documents": [_out(d, name) for d, name in rows], "counts": counts, "types": list(inv.UPLOAD_TYPES), "enabled": ready}


@router.get("/inventory/{doc_id}")
async def document_detail(doc_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    d = await _doc_for(db, user, doc_id)
    chunks = (await db.execute(select(InventoryChunk.text).where(InventoryChunk.document_id == d.id).order_by(InventoryChunk.seq).limit(3))).scalars().all()
    prices = (await db.execute(select(InventoryPrice).where(InventoryPrice.document_id == d.id).limit(5))).scalars().all()
    return {**_out(d, None), "preview": [c[:300] for c in chunks], "price_preview": [{"item": p.item_name, "unit": p.unit, "rate": float(p.rate)} for p in prices]}


class Patch(BaseModel):
    title: str | None = None
    doc_type: str | None = None
    notes: str | None = None
    enabled: bool | None = None


@router.patch("/inventory/{doc_id}")
async def change_document(doc_id: str, body: Patch, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    d = await _doc_for(db, user, doc_id)
    if not _may_change(user, d):
        raise err(403, "PermissionError", "Only the uploader or an administrator can change this document")
    if body.title is not None and body.title.strip():
        d.title = body.title.strip()[:200]
    if body.notes is not None:
        d.notes = body.notes.strip()[:2000]
    if body.doc_type is not None:
        if body.doc_type not in inv.UPLOAD_TYPES or d.source == "run":
            raise err(422, "ValidationError", "This document's type cannot be changed")
        d.doc_type = body.doc_type
    if body.enabled is not None:
        d.enabled = body.enabled
    audit.record(db, "inventory_changed", user.id, "inventory_document", d.id, after={"enabled": d.enabled})
    await db.commit()
    return _out(d, None)


@router.delete("/inventory/{doc_id}")
async def delete_document(doc_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    d = await _doc_for(db, user, doc_id)
    if not _may_change(user, d):
        raise err(403, "PermissionError", "Only the uploader or an administrator can delete this document")
    audit.record(db, "inventory_deleted", user.id, "inventory_document", d.id, after={"type": d.doc_type})
    await db.execute(delete(InventoryDocument).where(InventoryDocument.id == d.id))
    await db.commit()
    shutil.rmtree(_dir(d.id), ignore_errors=True)
    return {"deleted": True}


@router.post("/inventory/{doc_id}/reindex", status_code=202)
async def reindex(doc_id: str, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    d = await _doc_for(db, user, doc_id)
    if not _may_change(user, d):
        raise err(403, "PermissionError", "Only the uploader or an administrator can reindex this document")
    d.status, d.error = "queued", None
    try:
        run = await inv.start_indexing(db, d, user.id)
    except inv.InventoryOff as e:
        await db.rollback()
        raise err(409, "InventoryOff", str(e)) from None
    token = request.cookies.get(get_config().session_cookie, "")
    await db.commit()
    await queue.enqueue("execute_run", str(run.id), encrypt(token))
    return {"id": str(d.id), "status": d.status}
