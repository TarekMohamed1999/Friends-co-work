import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import err, require_admin
from app.core.db import get_db
from app.core.security import decrypt, encrypt
from app.models import ModelCatalog, ModelConnection, User
from app.services import audit, catalog

router = APIRouter(prefix="/api/v1/admin/connections")


def _ip(request: Request):
    return request.client.host if request.client else None


async def _c(db: AsyncSession, conn_id: str) -> ModelConnection:
    try:
        c = await db.get(ModelConnection, uuid.UUID(conn_id))
    except ValueError:
        c = None
    if c is None:
        raise err(404, "NotFound", "Connection not found")
    return c


async def _out(db: AsyncSession, c: ModelConnection) -> dict:
    n = (await db.execute(select(func.count()).select_from(ModelCatalog).where(ModelCatalog.connection_id == c.id))).scalar_one()
    return {"id": str(c.id), "name": c.name, "kind": c.kind, "base_url": c.base_url,
            "key_last4": c.key_last4, "has_key": c.api_key_enc is not None,  # the key itself is never returned
            "zdr_attested_at": c.zdr_attested_at.isoformat() if c.zdr_attested_at else None,
            "is_active": c.is_active, "is_default": c.is_default, "models": n}


def _check_url(url: str) -> str:
    u = urlparse(url)
    if u.scheme == "https" or (u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1")):
        return url.rstrip("/")
    raise err(422, "ValidationError", "The address must start with https:// (http is allowed only for localhost)")


@router.get("")
async def list_connections(admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return [await _out(db, c) for c in (await db.execute(select(ModelConnection).order_by(ModelConnection.name))).scalars()]


class NewConn(BaseModel):
    name: str = Field(min_length=1)
    kind: str = Field(pattern="^(openrouter|openai_compatible)$")
    base_url: str
    api_key: str = Field(min_length=1)


@router.post("", status_code=201)
async def create(body: NewConn, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    if (await db.execute(select(ModelConnection.id).where(ModelConnection.name == body.name))).first():
        raise err(409, "Conflict", "A connection with this name already exists")
    first = (await db.execute(select(func.count()).select_from(ModelConnection))).scalar_one() == 0
    c = ModelConnection(name=body.name, kind=body.kind, base_url=_check_url(body.base_url), api_key_enc=encrypt(body.api_key),
                        key_last4=body.api_key[-4:], is_default=first)
    db.add(c)
    await db.flush()
    audit.record(db, "connection_changed", admin.id, "connection", c.id,
                 after={"name": c.name, "kind": c.kind, "base_url": c.base_url, "key": "set"}, ip=_ip(request))
    await db.commit()
    return await _out(db, c)


class ConnPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1)
    base_url: str | None = None
    api_key: str | None = Field(default=None, min_length=1)
    is_active: bool | None = None
    is_default: bool | None = None


@router.patch("/{conn_id}")
async def patch(conn_id: str, body: ConnPatch, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    c = await _c(db, conn_id)
    before = await _out(db, c)
    if body.name is not None:
        c.name = body.name
    if body.base_url is not None:
        c.base_url = _check_url(body.base_url)
        if c.kind != "openrouter":
            c.zdr_attested_at = c.zdr_attested_by = None  # a new address needs a new attestation
    if body.api_key is not None:
        c.api_key_enc, c.key_last4 = encrypt(body.api_key), body.api_key[-4:]
    if body.is_active is not None:
        c.is_active = body.is_active
    if body.is_default:
        await db.execute(update(ModelConnection).values(is_default=False))
        c.is_default = True
    audit.record(db, "connection_changed", admin.id, "connection", c.id, before=before, after=await _out(db, c), ip=_ip(request))
    await db.commit()
    return await _out(db, c)


@router.post("/{conn_id}/test")
async def test(conn_id: str, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    c = await _c(db, conn_id)
    try:
        async with httpx.AsyncClient(timeout=15) as http:
            r = await http.get(f"{c.base_url}/models", headers={"Authorization": f"Bearer {decrypt(c.api_key_enc)}"} if c.api_key_enc else {})
        return {"ok": r.status_code == 200, "status": r.status_code}
    except httpx.HTTPError as e:
        return {"ok": False, "status": None, "error": type(e).__name__}


@router.post("/{conn_id}/refresh-models")
async def refresh(conn_id: str, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    c = await _c(db, conn_id)
    if c.kind != "openrouter":
        raise err(422, "ValidationError", "Models of this connection are entered by hand")
    try:
        n = await catalog.refresh_openrouter(db, c)
    except httpx.HTTPError as e:
        raise err(502, "ProviderError", f"Could not load the model list ({type(e).__name__})") from None
    audit.record(db, "models_refreshed", admin.id, "connection", c.id, after={"models": n}, ip=_ip(request))
    await db.commit()
    return {"models": n}


@router.post("/{conn_id}/attest-zdr")
async def attest(conn_id: str, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    """The admin states that this provider keeps no prompts and does not train on them (BR-03)."""
    c = await _c(db, conn_id)
    c.zdr_attested_at, c.zdr_attested_by = datetime.now(timezone.utc), admin.id
    audit.record(db, "zdr_attested", admin.id, "connection", c.id, ip=_ip(request))
    await db.commit()
    return await _out(db, c)


class ModelIn(BaseModel):
    model_id: str = Field(min_length=1)
    display_name: str = ""
    price_in_per_mtok: float | None = Field(default=None, ge=0)
    price_out_per_mtok: float | None = Field(default=None, ge=0)
    context_length: int | None = None
    supports_vision: bool = False
    supports_tools: bool = False
    supports_json_schema: bool = False


@router.post("/{conn_id}/models", status_code=201)
async def add_model(conn_id: str, body: ModelIn, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    """Hand-entered model row for an OpenAI-compatible connection."""
    c = await _c(db, conn_id)
    if c.kind == "openrouter":
        raise err(422, "ValidationError", "Models of an OpenRouter connection come from the catalogue")
    db.add(ModelCatalog(connection_id=c.id, zdr_available=True, refreshed_at=datetime.now(timezone.utc), **body.model_dump()))
    await db.commit()
    return {"ok": True}


def model_out(m: ModelCatalog) -> dict:
    f = lambda v: float(v) if v is not None else None  # noqa: E731
    return {"model_id": m.model_id, "display_name": m.display_name, "price_in_per_mtok": f(m.price_in_per_mtok),
            "price_out_per_mtok": f(m.price_out_per_mtok), "context_length": m.context_length, "supports_vision": m.supports_vision,
            "supports_tools": m.supports_tools, "supports_json_schema": m.supports_json_schema, "zdr_available": m.zdr_available}


@router.get("/{conn_id}/models")
async def models(conn_id: str, capabilities: str = "", admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    """The models an agent may use on this connection: zero-retention only, and with the capabilities asked for (`vision,tools`)."""
    c = await _c(db, conn_id)
    required = [x for x in capabilities.split(",") if x]
    return [model_out(m) for m in await catalog.pickable_models(db, c, required)]
