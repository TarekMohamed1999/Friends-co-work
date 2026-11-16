from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin
from app.core.db import get_db
from app.models import User
from app.services import health

router = APIRouter()


@router.get("/healthz")
async def healthz():
    return {"ok": True}


@router.get("/readyz")
async def readyz(response: Response):
    checks = await health.probe()
    ready = checks.get("database") == "ok" and checks.get("redis") == "ok"
    response.status_code = 200 if ready else 503
    return {"ready": ready, "checks": checks}


@router.get("/api/v1/admin/health")
async def admin_health(admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await health.snapshot(db)
