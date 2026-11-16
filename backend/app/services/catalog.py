"""Model catalogue (doc 03 C8): refresh from OpenRouter, and the filter behind the agent model picker."""

from datetime import datetime, timezone
from decimal import Decimal

import httpx
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decrypt
from app.models import ModelCatalog, ModelConnection


def _per_mtok(v) -> Decimal | None:
    """USD per million tokens. A missing, negative (OpenRouter uses -1 for variable pricing) or absurd price is unknown (None)."""
    try:
        d = (Decimal(str(v)) * 1_000_000).quantize(Decimal("0.000001")) if v is not None else None
    except Exception:
        return None
    return d if d is not None and 0 <= d < 1_000_000 else None


def zdr_model_ids(endpoints: list[dict]) -> set[str]:
    """Models with at least one zero-retention endpoint that does not retain for safety.
    The ZDR list alone is not a full filter (staging S1): it also holds `:free` models and endpoints
    that report `safety_retention`."""
    ok = set()
    for e in endpoints:
        mid = e.get("model_id") or ""
        if mid and not mid.endswith(":free") and not e.get("safety_retention"):
            ok.add(mid)
    return ok


def parse_openrouter(models: list[dict], endpoints: list[dict]) -> list[dict]:
    zdr = zdr_model_ids(endpoints)
    rows = []
    for m in models:
        mid = m.get("id")
        if not mid:
            continue
        params = set(m.get("supported_parameters") or [])
        price = m.get("pricing") or {}
        rows.append({
            "model_id": mid, "display_name": m.get("name") or mid,
            "price_in_per_mtok": _per_mtok(price.get("prompt")), "price_out_per_mtok": _per_mtok(price.get("completion")),
            "price_cached_in_per_mtok": _per_mtok(price.get("input_cache_read")),
            "context_length": m.get("context_length"),
            "supports_vision": "image" in ((m.get("architecture") or {}).get("input_modalities") or []),
            "supports_tools": "tools" in params,
            "supports_json_schema": "structured_outputs" in params or "response_format" in params,
            "zdr_available": mid in zdr and not mid.endswith(":free"),
        })
    return rows


async def refresh_openrouter(db: AsyncSession, conn: ModelConnection, http: httpx.AsyncClient | None = None) -> int:
    """Replace the catalogue rows of an OpenRouter connection. Returns the number of models stored."""
    own = http is None
    http = http or httpx.AsyncClient(timeout=30)
    try:
        base = conn.base_url.rstrip("/")
        headers = {"Authorization": f"Bearer {decrypt(conn.api_key_enc)}"} if conn.api_key_enc else {}
        models = (await http.get(f"{base}/models", headers=headers)).raise_for_status().json().get("data", [])
        endpoints = (await http.get(f"{base}/endpoints/zdr", headers=headers)).raise_for_status().json().get("data", [])
    finally:
        if own:
            await http.aclose()
    rows = parse_openrouter(models, endpoints)
    now = datetime.now(timezone.utc)
    await db.execute(delete(ModelCatalog).where(ModelCatalog.connection_id == conn.id))
    db.add_all(ModelCatalog(connection_id=conn.id, refreshed_at=now, **r) for r in rows)
    await db.flush()
    return len(rows)


def picker_filter(conn: ModelConnection, required: list[str]):
    """SQL conditions for the models an admin may pick for an agent on this connection."""
    conds = [ModelCatalog.connection_id == conn.id]
    if conn.kind == "openrouter":
        conds.append(ModelCatalog.zdr_available.is_(True))
    elif conn.zdr_attested_at is None:
        conds.append(ModelCatalog.id.is_(None))  # unattested: nothing may be picked
    for cap, col in (("vision", ModelCatalog.supports_vision), ("tools", ModelCatalog.supports_tools), ("json_schema", ModelCatalog.supports_json_schema)):
        if cap in required:
            conds.append(col.is_(True))
    return conds


async def pickable_models(db: AsyncSession, conn: ModelConnection, required: list[str]) -> list[ModelCatalog]:
    q = select(ModelCatalog).where(*picker_filter(conn, required)).order_by(ModelCatalog.price_out_per_mtok.nulls_last(), ModelCatalog.model_id)
    return list((await db.execute(q)).scalars())
