from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import registry
from app.api.deps import current_user, err, require_grant
from app.core.db import get_db
from app.models import Agent, Department, User
from app.services import authz
from app.services import settings as settings_svc

router = APIRouter(prefix="/api/v1")


@router.get("/agents/{slug}")
async def agent_page(slug: str, agent: Agent = Depends(require_grant("run")), user: User = Depends(current_user),
                     db: AsyncSession = Depends(get_db)):
    """What the agent page needs: who the agent is, my rights, its input form and the upload limits.
    Needs the Run grant (an admin has no implicit rights, doc 03 §9). Orchestrators have no page."""
    if agent.kind != "agent":
        raise err(404, "NotFound", "Agent not found")
    dept = await db.get(Department, agent.department_id)
    values = await settings_svc.get_all(db)
    return {
        "slug": agent.slug, "name_en": agent.name_en, "name_ar": agent.name_ar,
        "description_en": agent.description_en, "description_ar": agent.description_ar,
        "department": {"slug": dept.slug, "name_en": dept.name_en, "name_ar": dept.name_ar, "icon": dept.icon, "sort_order": dept.sort_order},
        "can_run": True,  # the dependency already required the Run grant
        "can_approve": await authz.can(db, user, agent, "approve"),
        "is_enabled": agent.is_enabled,
        "can_correct": bool(getattr(registry.get(agent.slug), "can_correct", False)),
        "inputs": registry.get(agent.slug).input_fields if registry.get(agent.slug) else [],
        "limits": {"max_mb": values["upload.max_mb"], "max_pages": values["upload.max_pages"], "types": values["upload.types"]},
    }
