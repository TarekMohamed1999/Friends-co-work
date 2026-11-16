"""Who may see and do what. Evaluated against the database on every request (no cache), so
revocation is immediate (doc 03 C6)."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Agent, AgentGrant, Department, DepartmentMember, User


async def visible_departments(db: AsyncSession, user: User) -> list[Department]:
    q = select(Department).where(Department.is_active.is_(True)).order_by(Department.sort_order, Department.slug)
    if not user.is_admin:
        q = q.join(DepartmentMember, DepartmentMember.department_id == Department.id).where(DepartmentMember.user_id == user.id)
    return list((await db.execute(q)).scalars())


async def is_member(db: AsyncSession, user: User, dept: Department) -> bool:
    if user.is_admin:
        return True
    row = await db.execute(select(DepartmentMember.id).where(
        DepartmentMember.user_id == user.id, DepartmentMember.department_id == dept.id))
    return row.first() is not None


async def grant_for(db: AsyncSession, user: User, agent: Agent) -> AgentGrant | None:
    return (await db.execute(select(AgentGrant).where(
        AgentGrant.user_id == user.id, AgentGrant.agent_id == agent.id))).scalar_one_or_none()


async def can(db: AsyncSession, user: User, agent: Agent, right: str) -> bool:
    """right is 'run' or 'approve'. Admins have no implicit rights: they need grants too (doc 03 §9)."""
    g = await grant_for(db, user, agent)
    if g is None:
        return False
    return bool(g.can_approve) if right == "approve" else bool(g.can_run or g.can_approve)
