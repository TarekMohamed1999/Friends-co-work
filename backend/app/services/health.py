"""Health snapshot for /readyz and the admin Health page (doc 03 C18, §10).

Readiness depends only on the database and Redis. The worker, the ERP and the model provider are reported
(and raise banners for administrators) but do not make the API "not ready": the app still serves its pages."""

import shutil
import time
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_config
from app.core.db import engine
from app.core.redis import redis
from app.erp import gateway
from app.models import Agent, LlmCall

HEARTBEAT_MAX_AGE_S = 45
PROVIDER_CACHE_S = 60
ERROR_RATE_ALERT = 0.20
MIN_CALLS_FOR_RATE = 5  # one failed call out of two is not a trend

_provider_cache: tuple[float, str] | None = None


async def _database() -> str:
    try:
        async with engine().connect() as c:
            await c.execute(text("select 1"))
        return "ok"
    except Exception:
        return "down"


async def _erp() -> str:
    try:
        t = await gateway.current_target()
        async with httpx.AsyncClient(base_url=t.base_url, headers={"Host": t.host_header} if t.host_header else {}, timeout=5) as c:
            r = await c.get("/api/method/frappe.ping")
        return "ok" if r.status_code == 200 else "down"
    except Exception:
        return "down"


async def provider_status() -> str:
    """OpenRouter `/models`, cached for 60 seconds so the health page cannot hammer the provider."""
    global _provider_cache
    if _provider_cache and time.monotonic() - _provider_cache[0] < PROVIDER_CACHE_S:
        return _provider_cache[1]
    try:
        async with httpx.AsyncClient(timeout=5) as c:
            r = await c.get(get_config().openrouter_base_url.rstrip("/") + "/models")
        status = "ok" if r.status_code == 200 else "down"
    except Exception:
        status = "down"
    _provider_cache = (time.monotonic(), status)
    return status


def reset_provider_cache() -> None:
    global _provider_cache
    _provider_cache = None


def _memory() -> dict | None:
    try:
        info = {}
        with open("/proc/meminfo") as f:
            for line in f:
                k, v = line.split(":", 1)
                info[k] = int(v.split()[0]) * 1024
        total, avail = info["MemTotal"], info["MemAvailable"]
        return {"total_bytes": total, "available_bytes": avail}
    except Exception:
        return None  # not Linux


def _disk() -> dict | None:
    try:
        path = get_config().files_dir
        while not path.exists() and path != path.parent:
            path = path.parent
        u = shutil.disk_usage(path)
        return {"total_bytes": u.total, "free_bytes": u.free}
    except Exception:
        return None


async def probe() -> dict:
    """The checks `/readyz` returns. Never raises."""
    checks = {"database": await _database()}
    try:
        await redis().ping()
        checks["redis"] = "ok"
        hb = await redis().get("worker:heartbeat")
        checks["worker"] = "ok" if hb and time.time() - float(hb) < HEARTBEAT_MAX_AGE_S else "no heartbeat"
    except Exception:
        checks["redis"] = "down"
    checks["erp"] = await _erp()
    checks["provider"] = await provider_status()
    return checks


async def queue_depth() -> int | None:
    try:
        return int(await redis().zcard("arq:queue"))
    except Exception:
        return None


async def provider_error_rate(db: AsyncSession) -> dict:
    """Share of model calls in the last hour that failed (HTTP status 400 or above, or none recorded)."""
    since = datetime.now(timezone.utc) - timedelta(hours=1)
    failed = (LlmCall.http_status.is_(None)) | (LlmCall.http_status >= 400)
    total, bad = (await db.execute(select(func.count(), func.count().filter(failed)).where(LlmCall.created_at >= since))).one()
    return {"calls": int(total), "failed": int(bad), "rate": (bad / total) if total else 0.0}


def alerts_for(checks: dict, errors: dict) -> list[str]:
    """Banner keys for administrators (doc 03 §10). The frontend translates them."""
    out = []
    if checks.get("worker") != "ok":
        out.append("worker_missing")
    if checks.get("erp") != "ok":
        out.append("erp_down")
    if checks.get("provider") != "ok":
        out.append("provider_down")
    if checks.get("pricing_reader") not in (None, "ok"):
        out.append("pricing_reader")
    if errors["calls"] >= MIN_CALLS_FOR_RATE and errors["rate"] > ERROR_RATE_ALERT:
        out.append("provider_errors")
    return out


async def pricing_reader_status(db: AsyncSession) -> str | None:
    """Only when the pricing agent is switched on: is the read-only reader account set up and can it log in? (M-58)"""
    from app.services import price_reader
    on = (await db.execute(select(Agent.id).where(Agent.slug == "tender.pricing", Agent.is_enabled.is_(True)))).first()
    if on is None:
        return None
    if not price_reader.configured():
        return "not configured"
    try:
        await price_reader._sid(db, fresh=True)
        return "ok"
    except Exception:
        return "login failed"


async def snapshot(db: AsyncSession) -> dict:
    checks = await probe()
    reader = await pricing_reader_status(db)
    if reader is not None:
        checks["pricing_reader"] = reader
    errors = await provider_error_rate(db)
    hb_age = None
    try:
        hb = await redis().get("worker:heartbeat")
        hb_age = round(time.time() - float(hb), 1) if hb else None
    except Exception:
        pass
    return {"checks": checks, "alerts": alerts_for(checks, errors), "queue_depth": await queue_depth(), "worker_heartbeat_age_s": hb_age,
            "provider_errors_last_hour": errors, "memory": _memory(), "disk": _disk()}
