import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import err, require_admin
from app.core.db import get_db
from app.models import Agent, AgentGrant, Department, DepartmentMember, User
from app.services import audit, sessions

router = APIRouter(prefix="/api/v1/admin/users")


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _user_dict(u: User) -> dict:
    return {"id": str(u.id), "erp_user": u.erp_user, "full_name": u.full_name, "language": u.language, "is_admin": u.is_admin,
            "is_active": u.is_active, "monthly_budget_usd": float(u.monthly_budget_usd) if u.monthly_budget_usd is not None else None,
            "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None}


async def _get(db: AsyncSession, user_id: str) -> User:
    try:
        u = await db.get(User, uuid.UUID(user_id))
    except ValueError:
        u = None
    if u is None:
        raise err(404, "NotFound", "User not found")
    return u


async def _access(db: AsyncSession, u: User) -> dict:
    depts = (await db.execute(select(Department.slug).join(DepartmentMember, DepartmentMember.department_id == Department.id)
                              .where(DepartmentMember.user_id == u.id).order_by(Department.slug))).scalars().all()
    rows = (await db.execute(select(Agent.slug, AgentGrant.can_run, AgentGrant.can_approve).join(AgentGrant, AgentGrant.agent_id == Agent.id)
                             .where(AgentGrant.user_id == u.id).order_by(Agent.slug))).all()
    return {"departments": list(depts), "grants": [{"agent": s, "can_run": r or a, "can_approve": a} for s, r, a in rows]}


@router.get("")
async def list_users(admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    users = (await db.execute(select(User).order_by(User.erp_user))).scalars().all()
    counts = dict((await db.execute(select(DepartmentMember.user_id, func.count())
                   .group_by(DepartmentMember.user_id))).all())
    return [{**_user_dict(u), "department_count": counts.get(u.id, 0)} for u in users]


@router.get("/{user_id}")
async def get_user(user_id: str, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    u = await _get(db, user_id)
    return {**_user_dict(u), **await _access(db, u)}


class NewUser(BaseModel):
    erp_user: str = Field(min_length=1, max_length=140)
    is_admin: bool = False


@router.post("", status_code=201)
async def pre_register(body: NewUser, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    name = body.erp_user.strip()
    if (await db.execute(select(User.id).where(User.erp_user == name))).first():
        raise err(409, "Conflict", "This user is already registered")
    u = User(erp_user=name, full_name=name, is_admin=body.is_admin, is_active=True, language="")
    db.add(u)
    await db.flush()
    audit.record(db, "user_changed", admin.id, "user", u.id, after={"erp_user": name, "is_admin": body.is_admin, "pre_registered": True}, ip=_ip(request))
    await db.commit()
    return _user_dict(u)


class UserPatch(BaseModel):
    is_active: bool | None = None
    is_admin: bool | None = None
    monthly_budget_usd: float | None = Field(default=None, ge=0)
    clear_budget: bool = False


@router.patch("/{user_id}")
async def patch_user(user_id: str, body: UserPatch, request: Request, admin: User = Depends(require_admin),
                     db: AsyncSession = Depends(get_db)):
    u = await _get(db, user_id)
    before = _user_dict(u)
    if u.id == admin.id and (body.is_active is False or body.is_admin is False):
        raise err(422, "ValidationError", "You cannot disable or demote your own account")
    if body.is_active is not None:
        u.is_active = body.is_active
    if body.is_admin is not None:
        u.is_admin = body.is_admin
    if body.clear_budget:
        u.monthly_budget_usd = None
    elif body.monthly_budget_usd is not None:
        u.monthly_budget_usd = Decimal(str(body.monthly_budget_usd))
    audit.record(db, "user_changed", admin.id, "user", u.id, before=before, after=_user_dict(u), ip=_ip(request))
    await db.commit()
    if body.is_active is False:
        await sessions.revoke_user(str(u.id))  # disabling signs the user out everywhere, immediately
    return _user_dict(u)


class GrantIn(BaseModel):
    agent: str
    can_run: bool = True
    can_approve: bool = False


class AccessIn(BaseModel):
    departments: list[str]
    grants: list[GrantIn] = []


@router.put("/{user_id}/access")
async def set_access(user_id: str, body: AccessIn, request: Request, admin: User = Depends(require_admin),
                     db: AsyncSession = Depends(get_db)):
    """Replace the user's department tabs and agent grants. Approve implies Run. An agent grant needs its department."""
    u = await _get(db, user_id)
    before = await _access(db, u)
    depts = {d.slug: d for d in (await db.execute(select(Department).where(Department.slug.in_(body.departments)))).scalars()}
    missing = set(body.departments) - set(depts)
    if missing:
        raise err(422, "ValidationError", f"Unknown department: {', '.join(sorted(missing))}")
    agents = {a.slug: a for a in (await db.execute(select(Agent).where(Agent.slug.in_([g.agent for g in body.grants])))).scalars()}
    for g in body.grants:
        a = agents.get(g.agent)
        if a is None:
            raise err(422, "ValidationError", f"Unknown agent: {g.agent}")
        if a.department_id not in {d.id for d in depts.values()}:
            raise err(422, "ValidationError", f"Give the user the {g.agent.split('.')[0]} department before granting its agents")
    await db.execute(delete(DepartmentMember).where(DepartmentMember.user_id == u.id))
    await db.execute(delete(AgentGrant).where(AgentGrant.user_id == u.id))
    for d in depts.values():
        db.add(DepartmentMember(user_id=u.id, department_id=d.id))
    for g in body.grants:
        if g.can_run or g.can_approve:
            db.add(AgentGrant(user_id=u.id, agent_id=agents[g.agent].id, can_run=True, can_approve=g.can_approve))
    await db.flush()
    audit.record(db, "grant_changed", admin.id, "user", u.id, before=before, after=await _access(db, u), ip=_ip(request))
    await db.commit()
    return await _access(db, u)
