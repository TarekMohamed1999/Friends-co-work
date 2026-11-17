from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import registry
from app.api.deps import current_user, err
from app.core.db import get_db
from app.models import Agent, AgentGrant, Department, User
from app.services import authz

router = APIRouter(prefix="/api/v1")


class LanguageBody(BaseModel):
    language: str


@router.patch("/me")
async def set_language(body: LanguageBody, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    if body.language not in ("en", "ar"):
        raise err(422, "ValidationError", "Language must be en or ar")
    user.language = body.language
    await db.commit()
    return {"language": user.language}


def dept_dict(d: Department) -> dict:
    return {"slug": d.slug, "name_en": d.name_en, "name_ar": d.name_ar, "icon": d.icon, "sort_order": d.sort_order}


@router.get("/departments")
async def list_departments(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    return [dept_dict(d) for d in await authz.visible_departments(db, user)]


@router.get("/departments/{slug}")
async def department_page(slug: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    from app.api.deps import department_or_404
    d = await department_or_404(db, slug)
    if not await authz.is_member(db, user, d):
        raise err(403, "PermissionError", "You do not have access to this department")
    agents = (await db.execute(select(Agent).where(Agent.department_id == d.id, Agent.kind == "agent",
                                                   Agent.is_enabled.is_(True)).order_by(Agent.slug))).scalars().all()
    grants = {g.agent_id: g for g in (await db.execute(select(AgentGrant).where(AgentGrant.user_id == user.id))).scalars()}
    cards = []
    for a in agents:
        _d = registry.get(a.slug)
        if _d is not None and _d.hidden:
            continue
        g = grants.get(a.id)
        cards.append({"slug": a.slug, "name_en": a.name_en, "name_ar": a.name_ar, "description_en": a.description_en,
                      "description_ar": a.description_ar, "can_run": bool(g and (g.can_run or g.can_approve)),
                      "can_approve": bool(g and g.can_approve)})
    runnable = any(c["can_run"] for c in cards)  # the chat is disabled when nothing can run (doc 03 C12)
    orch = (await db.execute(select(Agent).where(Agent.department_id == d.id, Agent.kind == "orchestrator"))).scalars().first()
    ready = bool(orch and orch.is_enabled and orch.connection_id and orch.model_id)  # the chat also needs its own model switched on
    return {**dept_dict(d), "agents": cards, "chat_enabled": runnable, "chat_ready": ready}
