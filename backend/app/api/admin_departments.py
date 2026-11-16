import re
import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import err, require_admin
from app.core.db import get_db
from app.models import Department, User
from app.services import audit
from app.services.seed import orchestrator_for

router = APIRouter(prefix="/api/v1/admin/departments")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")


def _d(d: Department) -> dict:
    return {"id": str(d.id), "slug": d.slug, "name_en": d.name_en, "name_ar": d.name_ar, "icon": d.icon, "sort_order": d.sort_order,
            "is_active": d.is_active, "erp_department": d.erp_department,
            "monthly_budget_usd": float(d.monthly_budget_usd) if d.monthly_budget_usd is not None else None}


@router.get("")
async def list_departments(admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return [_d(d) for d in (await db.execute(select(Department).order_by(Department.sort_order, Department.slug))).scalars()]


class NewDept(BaseModel):
    slug: str
    name_en: str = Field(min_length=1)
    name_ar: str = Field(min_length=1)
    icon: str = "appstore"
    sort_order: int = 1000
    erp_department: str | None = None
    monthly_budget_usd: float | None = Field(default=None, ge=0)


@router.post("", status_code=201)
async def create(body: NewDept, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    if not SLUG.match(body.slug):
        raise err(422, "ValidationError", "The key must be lower-case letters, digits and dashes")
    if (await db.execute(select(Department.id).where(Department.slug == body.slug))).first():
        raise err(409, "Conflict", "A department with this key already exists")
    d = Department(**body.model_dump(exclude={"monthly_budget_usd"}), is_active=True,
                   monthly_budget_usd=Decimal(str(body.monthly_budget_usd)) if body.monthly_budget_usd is not None else None)
    db.add(d)
    await db.flush()
    db.add(orchestrator_for(d))  # one orchestrator per department (D13), disabled until it has agents
    audit.record(db, "department_changed", admin.id, "department", d.id, after=_d(d), ip=request.client.host if request.client else None)
    await db.commit()
    return _d(d)


class DeptPatch(BaseModel):
    name_en: str | None = Field(default=None, min_length=1)
    name_ar: str | None = Field(default=None, min_length=1)
    icon: str | None = None
    sort_order: int | None = None
    is_active: bool | None = None
    erp_department: str | None = None
    monthly_budget_usd: float | None = Field(default=None, ge=0)
    clear_budget: bool = False


@router.patch("/{dept_id}")
async def patch(dept_id: str, body: DeptPatch, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    try:
        d = await db.get(Department, uuid.UUID(dept_id))
    except ValueError:
        d = None
    if d is None:
        raise err(404, "NotFound", "Department not found")
    before = _d(d)
    for k, v in body.model_dump(exclude_unset=True, exclude={"monthly_budget_usd", "clear_budget"}).items():
        setattr(d, k, v)
    if body.clear_budget:
        d.monthly_budget_usd = None
    elif body.monthly_budget_usd is not None:
        d.monthly_budget_usd = Decimal(str(body.monthly_budget_usd))
    audit.record(db, "department_changed", admin.id, "department", d.id, before=before, after=_d(d), ip=request.client.host if request.client else None)
    await db.commit()
    return _d(d)
