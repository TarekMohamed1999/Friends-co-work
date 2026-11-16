import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import err, require_admin
from app.core.db import get_db
from app.models import Agent, Department, ModelConnection, User
from app.services import audit, catalog

router = APIRouter(prefix="/api/v1/admin/agents")


@router.get("")
async def list_agents(admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    """Agents that can be granted to users (orchestrators are not granted; they follow department access)."""
    rows = (await db.execute(
        select(Agent, Department.slug).join(Department, Department.id == Agent.department_id)
        .where(Agent.kind == "agent").order_by(Department.sort_order, Agent.slug))).all()
    return [{"id": str(a.id), "slug": a.slug, "name_en": a.name_en, "name_ar": a.name_ar, "department": d, "is_enabled": a.is_enabled,
             "model_id": a.model_id} for a, d in rows]


def _f(v):
    return float(v) if v is not None else None


def _out(a: Agent, dept: str) -> dict:
    return {"id": str(a.id), "slug": a.slug, "kind": a.kind, "department": dept, "name_en": a.name_en, "name_ar": a.name_ar,
            "description_en": a.description_en, "description_ar": a.description_ar, "is_enabled": a.is_enabled,
            "required_capabilities": a.required_capabilities, "prompt_version": a.prompt_version, "code_version": a.code_version,
            "connection_id": str(a.connection_id) if a.connection_id else None, "model_id": a.model_id,
            "temperature": _f(a.temperature), "max_output_tokens": a.max_output_tokens, "timeout_s": a.timeout_s, "max_turns": a.max_turns,
            "monthly_budget_usd": _f(a.monthly_budget_usd), "run_cost_cap_usd": _f(a.run_cost_cap_usd)}


async def _agent(db: AsyncSession, agent_id: str) -> tuple[Agent, str]:
    try:
        a = await db.get(Agent, uuid.UUID(agent_id))
    except ValueError:
        a = None
    if a is None:
        raise err(404, "NotFound", "Agent not found")
    return a, (await db.get(Department, a.department_id)).slug


@router.get("/{agent_id}")
async def get_agent(agent_id: str, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    a, dept = await _agent(db, agent_id)
    return _out(a, dept)


class AgentPatch(BaseModel):
    is_enabled: bool | None = None
    connection_id: str | None = None
    model_id: str | None = None
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_output_tokens: int | None = Field(default=None, ge=1, le=200_000)
    timeout_s: int | None = Field(default=None, ge=5, le=1800)
    max_turns: int | None = Field(default=None, ge=1, le=50)
    monthly_budget_usd: float | None = Field(default=None, ge=0)
    clear_budget: bool = False
    run_cost_cap_usd: float | None = Field(default=None, gt=0)


@router.patch("/{agent_id}")
async def patch_agent(agent_id: str, body: AgentPatch, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    a, dept = await _agent(db, agent_id)
    before = _out(a, dept)
    data = body.model_dump(exclude_unset=True)
    if "connection_id" in data or "model_id" in data:  # the model must be one the picker would offer
        conn_id = data.get("connection_id", str(a.connection_id) if a.connection_id else None)
        model_id = data.get("model_id", a.model_id)
        if conn_id and model_id:
            try:
                conn = await db.get(ModelConnection, uuid.UUID(conn_id))
            except ValueError:
                conn = None
            if conn is None or not conn.is_active:
                raise err(422, "ValidationError", "Unknown or inactive connection")
            ok = [m.model_id for m in await catalog.pickable_models(db, conn, a.required_capabilities or [])]
            if model_id not in ok:
                raise err(422, "ValidationError", "This model is not allowed for the agent: it needs zero retention and the capabilities the agent requires")
            a.connection_id, a.model_id = conn.id, model_id
        else:
            a.connection_id, a.model_id = (uuid.UUID(conn_id) if conn_id else None), model_id
    for k in ("temperature", "max_output_tokens", "timeout_s", "max_turns"):
        if k in data:
            setattr(a, k, Decimal(str(data[k])) if k == "temperature" and data[k] is not None else data[k])
    if body.clear_budget:
        a.monthly_budget_usd = None
    elif body.monthly_budget_usd is not None:
        a.monthly_budget_usd = Decimal(str(body.monthly_budget_usd))
    if body.run_cost_cap_usd is not None:
        a.run_cost_cap_usd = Decimal(str(body.run_cost_cap_usd))
    if body.is_enabled is not None:
        if body.is_enabled and (a.connection_id is None or not a.model_id):
            raise err(422, "ValidationError", "Choose a connection and a model before enabling the agent")
        a.is_enabled = body.is_enabled
    audit.record(db, "agent_changed", admin.id, "agent", a.id, before=before, after=_out(a, dept), ip=request.client.host if request.client else None)
    await db.commit()
    return _out(a, dept)
