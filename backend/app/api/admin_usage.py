from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import err, require_admin
from app.core.db import get_db
from app.models import Agent, Department, LlmCall, Run, User
from app.services import budgets
from app.services import settings as settings_svc

router = APIRouter(prefix="/api/v1/admin")

GROUPS = {
    "day": lambda: (cast(LlmCall.created_at, Date), cast(LlmCall.created_at, Date)),
    "agent": lambda: (Agent.slug, Agent.slug),
    "department": lambda: (Department.slug, Department.slug),
    "user": lambda: (User.erp_user, User.erp_user),
    "model": lambda: (LlmCall.model_id, LlmCall.model_id),
    "parent": lambda: (func.coalesce(Run.parent_run_id, Run.id), func.coalesce(Run.parent_run_id, Run.id)),  # a package and all its child runs together
}


@router.get("/usage")
async def usage(group_by: str = Query("day"), from_: date | None = Query(None, alias="from"), to: date | None = None,
                admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    """Cost per day, agent, department, user or model. USD is the sum of the recorded calls; EGP converts each
    call with the rate stored on its run when the run started, so a later rate change never rewrites history."""
    if group_by not in GROUPS:
        raise err(422, "ValidationError", "group_by must be one of: " + ", ".join(GROUPS))
    to = to or date.today()
    from_ = from_ or (to - timedelta(days=29))
    key, label = GROUPS[group_by]()
    fallback = Decimal(str((await settings_svc.get(db, "fx.usd_egp"))["rate"]))
    q = (select(label.label("k"), func.count().label("calls"), func.coalesce(func.sum(LlmCall.input_tokens), 0), func.coalesce(func.sum(LlmCall.output_tokens), 0),
                func.coalesce(func.sum(LlmCall.cost_usd), 0), func.coalesce(func.sum(LlmCall.cost_usd * func.coalesce(Run.fx_usd_egp, fallback)), 0))
         .select_from(LlmCall).join(Run, Run.id == LlmCall.run_id).join(Agent, Agent.id == Run.agent_id)
         .join(Department, Department.id == Run.department_id).join(User, User.id == Run.user_id)
         .where(LlmCall.created_at >= datetime.combine(from_, datetime.min.time(), tzinfo=timezone.utc),
                LlmCall.created_at < datetime.combine(to + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc))
         .group_by(key).order_by(label))
    rows = [{"key": str(k), "calls": c, "input_tokens": int(i), "output_tokens": int(o), "cost_usd": float(usd), "cost_egp": float(egp)}
            for k, c, i, o, usd, egp in (await db.execute(q)).all()]
    return {"group_by": group_by, "from": from_.isoformat(), "to": to.isoformat(), "rows": rows,
            "total": {"calls": sum(r["calls"] for r in rows), "cost_usd": round(sum(r["cost_usd"] for r in rows), 6), "cost_egp": round(sum(r["cost_egp"] for r in rows), 4)}}


@router.get("/budgets")
async def budget_status(admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    """Month-to-date spend against every limit that is set; the admin banner shows the ones at alert or blocked."""
    return await budgets.status_of(db)
