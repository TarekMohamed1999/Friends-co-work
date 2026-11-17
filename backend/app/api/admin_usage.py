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


def _filters(from_: date | None, to: date | None, agent: str | None, model: str | None, department: str | None, user: str | None):
    """The where-clauses both usage endpoints share: the date range (inclusive) and the optional drill-down filters."""
    to = to or date.today()
    from_ = from_ or (to - timedelta(days=29))
    conds = [LlmCall.created_at >= datetime.combine(from_, datetime.min.time(), tzinfo=timezone.utc),
             LlmCall.created_at < datetime.combine(to + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)]
    for col, val in ((Agent.slug, agent), (LlmCall.model_id, model), (Department.slug, department), (User.erp_user, user)):
        if val:
            conds.append(col == val)
    return from_, to, conds


def _joined(q):
    return (q.select_from(LlmCall).join(Run, Run.id == LlmCall.run_id).join(Agent, Agent.id == Run.agent_id)
            .join(Department, Department.id == Run.department_id).join(User, User.id == Run.user_id))


@router.get("/usage")
async def usage(group_by: str = Query("day"), from_: date | None = Query(None, alias="from"), to: date | None = None,
                agent: str | None = None, model: str | None = None, department: str | None = None, user: str | None = None,
                admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    """Cost per day, agent, department, user or model. USD is the sum of the recorded calls; EGP converts each
    call with the rate stored on its run when the run started, so a later rate change never rewrites history.
    `agent`, `model`, `department` and `user` narrow the report (drill-down)."""
    if group_by not in GROUPS:
        raise err(422, "ValidationError", "group_by must be one of: " + ", ".join(GROUPS))
    from_, to, conds = _filters(from_, to, agent, model, department, user)
    key, label = GROUPS[group_by]()
    fallback = Decimal(str((await settings_svc.get(db, "fx.usd_egp"))["rate"]))
    # the agent's display names ride along (constant per slug, so they do not change the grouping)
    q = _joined(select(label.label("k"), func.count().label("calls"), func.coalesce(func.sum(LlmCall.input_tokens), 0), func.coalesce(func.sum(LlmCall.output_tokens), 0),
                       func.coalesce(func.sum(LlmCall.cost_usd), 0), func.coalesce(func.sum(LlmCall.cost_usd * func.coalesce(Run.fx_usd_egp, fallback)), 0),
                       func.min(Agent.name_en), func.min(Agent.name_ar))).where(*conds).group_by(key).order_by(label)
    rows = [{"key": str(k), "calls": c, "input_tokens": int(i), "output_tokens": int(o), "cost_usd": float(usd), "cost_egp": float(egp),
             **({"name_en": ne, "name_ar": na} if group_by == "agent" else {})}
            for k, c, i, o, usd, egp, ne, na in (await db.execute(q)).all()]
    return {"group_by": group_by, "from": from_.isoformat(), "to": to.isoformat(), "rows": rows,
            "total": {"calls": sum(r["calls"] for r in rows), "cost_usd": round(sum(r["cost_usd"] for r in rows), 6), "cost_egp": round(sum(r["cost_egp"] for r in rows), 4)}}


@router.get("/usage/tasks")
async def usage_tasks(from_: date | None = Query(None, alias="from"), to: date | None = None,
                      agent: str | None = None, model: str | None = None, department: str | None = None, user: str | None = None,
                      sort: str = Query("cost", pattern="^(cost|date|time)$"), limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                      admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    """Cost per task, where a task is one run. Same rules as /usage: USD is the sum of the run's recorded calls (only the
    calls of `model` when that filter is set) and EGP uses the rate saved on the run. A child run is its own row
    and carries `parent_run_id`."""
    from_, to, conds = _filters(from_, to, agent, model, department, user)
    fallback = Decimal(str((await settings_svc.get(db, "fx.usd_egp"))["rate"]))
    usd, egp = func.sum(LlmCall.cost_usd), func.sum(LlmCall.cost_usd * func.coalesce(Run.fx_usd_egp, fallback))
    base = (select(Run.id, Run.summary, Run.status, Run.started_at, Run.created_at, Run.parent_run_id, Agent.slug, Agent.name_en, Agent.name_ar,
                   Department.slug, User.erp_user, func.count(), func.coalesce(func.sum(LlmCall.input_tokens), 0), func.coalesce(func.sum(LlmCall.output_tokens), 0),
                   func.coalesce(usd, 0), func.coalesce(egp, 0), func.string_agg(LlmCall.model_id.distinct(), ", "), Run.latency_ms)
            .group_by(Run.id, Agent.slug, Agent.name_en, Agent.name_ar, Department.slug, User.erp_user))
    q = _joined(base).where(*conds).order_by({"cost": func.coalesce(usd, 0).desc(), "date": Run.created_at.desc(), "time": func.coalesce(Run.latency_ms, 0).desc()}[sort], Run.id).limit(limit).offset(offset)
    rows = [{"id": str(rid), "summary": summ or "", "status": st, "started_at": (sa or ca).isoformat() if (sa or ca) else None,
             "parent_run_id": str(pid) if pid else None, "agent": aslug, "agent_name_en": ne, "agent_name_ar": na, "department": dslug, "user": u,
             "calls": c, "input_tokens": int(i), "output_tokens": int(o), "cost_usd": float(cu), "cost_egp": float(ce), "models": ms.split(", ") if ms else [], "duration_ms": lat}
            for rid, summ, st, sa, ca, pid, aslug, ne, na, dslug, u, c, i, o, cu, ce, ms, lat in (await db.execute(q)).all()]
    tq = _joined(select(func.count(func.distinct(Run.id)), func.coalesce(func.count(), 0), func.coalesce(usd, 0), func.coalesce(egp, 0))).where(*conds)
    n, calls, tu, te = (await db.execute(tq)).one()
    per_run = _joined(select(Run.latency_ms.label("lat"))).where(*conds).group_by(Run.id).subquery()  # one row per run, so time is not counted once per call
    tms = (await db.execute(select(func.coalesce(func.sum(per_run.c.lat), 0)))).scalar_one()
    return {"from": from_.isoformat(), "to": to.isoformat(), "rows": rows, "limit": limit, "offset": offset,
            "total": {"tasks": n, "calls": calls, "cost_usd": round(float(tu), 6), "cost_egp": round(float(te), 4), "duration_ms": int(tms)}}


@router.get("/budgets")
async def budget_status(admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    """Month-to-date spend against every limit that is set; the admin banner shows the ones at alert or blocked."""
    return await budgets.status_of(db)
