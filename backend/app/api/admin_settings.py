import httpx
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import err, require_admin
from app.core.db import get_db
from app.erp import gateway
from app.models import User
from app.services import audit, sessions
from app.services import settings as svc

router = APIRouter(prefix="/api/v1/admin/settings")
ERP_KEYS = ("erp.base_url", "erp.host_header", "erp.verify_tls")


async def _effective(db: AsyncSession) -> dict:
    values = await svc.get_all(db)
    boot = gateway.bootstrap_target()
    values["erp.base_url"] = values["erp.base_url"] or boot.base_url
    values["erp.host_header"] = values["erp.host_header"] or boot.host_header
    return values


@router.get("")
async def get_settings(admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await _effective(db)


class ErpTest(BaseModel):
    base_url: str
    host_header: str | None = None
    verify_tls: bool = True


async def ping(t: ErpTest) -> dict:
    if not t.base_url.startswith(("http://", "https://")):
        return {"ok": False, "message": "The ERP address must start with http:// or https://"}
    headers = {"Host": t.host_header} if t.host_header else {}
    try:
        async with httpx.AsyncClient(base_url=t.base_url.rstrip("/"), headers=headers, timeout=8, verify=t.verify_tls) as c:
            r = await c.get("/api/method/frappe.ping")
        if r.status_code == 200 and r.json().get("message") == "pong":
            return {"ok": True, "message": "Connected"}
        return {"ok": False, "message": f"The server answered, but it does not look like an ERPNext site (HTTP {r.status_code})"}
    except (httpx.HTTPError, ValueError) as e:
        return {"ok": False, "message": f"Could not reach the ERP: {type(e).__name__}"}


@router.post("/erp/test")
async def test_erp(body: ErpTest, admin: User = Depends(require_admin)):
    return await ping(body)


class Patch(BaseModel):
    values: dict


@router.patch("")
async def patch_settings(body: Patch, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    ip = request.client.host if request.client else None
    current = await _effective(db)
    try:
        for k, v in body.values.items():
            svc.validate(k, v)
    except svc.SettingError as e:
        raise err(422, "ValidationError", str(e)) from None
    if "erp.epoch" in body.values:
        raise err(422, "ValidationError", "erp.epoch is managed by the server")
    erp_changed = any(k in body.values and body.values[k] != current[k] for k in ERP_KEYS)
    if erp_changed:
        new = {k: body.values.get(k, current[k]) for k in ERP_KEYS}
        if not new["erp.base_url"]:
            raise err(422, "ValidationError", "The ERP address is required")
        result = await ping(ErpTest(base_url=new["erp.base_url"], host_header=new["erp.host_header"], verify_tls=bool(new["erp.verify_tls"])))
        if not result["ok"]:  # the connection test must succeed before the target changes
            raise err(422, "ErpTestFailed", result["message"])
    for k, v in body.values.items():
        if current.get(k) != v:
            await svc.put(db, k, v, admin.id)
            audit.record(db, "settings_changed", admin.id, "setting", k, before={"value": current.get(k)}, after={"value": v}, ip=ip)
    if erp_changed:
        epoch = int(current["erp.epoch"]) + 1
        await svc.put(db, "erp.epoch", epoch, admin.id)
        audit.record(db, "erp_target_changed", admin.id, "setting", "erp", before={k: current[k] for k in ERP_KEYS},
                     after={k: body.values.get(k, current[k]) for k in ERP_KEYS}, ip=ip)
    await db.commit()
    if erp_changed:
        gateway.set_target(None)
        await sessions.revoke_all()  # everybody, including this admin, signs in again against the new ERP
    return {"saved": True, "erp_changed": erp_changed, "settings": await _effective(db)}
