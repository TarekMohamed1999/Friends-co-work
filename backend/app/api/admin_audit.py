import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import err, require_admin
from app.core.db import get_db
from app.models import Agent, AuditEvent, Feedback, LlmCall, ProposedAction, Run, User
from app.services import run_events

router = APIRouter(prefix="/api/v1/admin")


def _start(d: date) -> datetime:
    return datetime.combine(d, datetime.min.time(), tzinfo=timezone.utc)


@router.get("/audit/runs")
async def audit_runs(agent: str | None = None, user: str | None = None, status: str | None = None, from_: date | None = Query(None, alias="from"),
                     to: date | None = None, limit: int = Query(100, ge=1, le=500), admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    q = (select(Run, Agent.slug, User.erp_user).join(Agent, Agent.id == Run.agent_id).join(User, User.id == Run.user_id)
         .order_by(Run.created_at.desc()).limit(limit))
    if agent:
        q = q.where(Agent.slug == agent)
    if user:
        q = q.where(User.erp_user == user)
    if status:
        q = q.where(Run.status == status)
    if from_:
        q = q.where(Run.created_at >= _start(from_))
    if to:
        q = q.where(Run.created_at < _start(to + timedelta(days=1)))
    rows = (await db.execute(q)).all()
    ids = [r.id for r, _, _ in rows]
    zdr = {rid: ok for rid, ok in (await db.execute(select(LlmCall.run_id, func.bool_and(LlmCall.zdr_enforced)).where(LlmCall.run_id.in_(ids)).group_by(LlmCall.run_id))).all()}
    verdicts: dict = {}
    for rid, v in (await db.execute(select(Feedback.run_id, Feedback.verdict).where(Feedback.run_id.in_(ids)))).all():
        verdicts.setdefault(rid, []).append(v)
    return [{"id": str(r.id), "agent": slug, "user": u, "status": r.status, "error_type": r.error_type, "model_id": r.model_id, "cost_usd": float(r.cost_usd),
             "latency_ms": r.latency_ms, "created_at": run_events.iso(r.created_at), "zdr_enforced": zdr.get(r.id), "feedback": verdicts.get(r.id, [])}
            for r, slug, u in rows]


@router.get("/audit/runs/{run_id}/calls")
async def audit_calls(run_id: str, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    """The AI-call viewer: exactly what was sent to and received from the model. Bodies are empty once purged."""
    try:
        rid = uuid.UUID(run_id)
    except ValueError:
        raise err(404, "NotFound", "Run not found") from None
    if await db.get(Run, rid) is None:
        raise err(404, "NotFound", "Run not found")
    calls = (await db.execute(select(LlmCall).where(LlmCall.run_id == rid).order_by(LlmCall.seq))).scalars().all()
    return [{"seq": c.seq, "model_id": c.model_id, "provider": c.provider, "input_tokens": c.input_tokens, "output_tokens": c.output_tokens,
             "cost_usd": float(c.cost_usd), "latency_ms": c.latency_ms, "http_status": c.http_status, "finish_reason": c.finish_reason,
             "zdr_enforced": c.zdr_enforced, "purged": c.request_body is None and c.response_body is None,
             "request": c.request_body, "response": c.response_body} for c in calls]


@router.get("/audit/events")
async def audit_events(event: str | None = None, from_: date | None = Query(None, alias="from"), to: date | None = None,
                       limit: int = Query(100, ge=1, le=500), admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    q = select(AuditEvent, User.erp_user).outerjoin(User, User.id == AuditEvent.actor_user_id).order_by(AuditEvent.at.desc()).limit(limit)
    if event:
        q = q.where(AuditEvent.event == event)
    if from_:
        q = q.where(AuditEvent.at >= _start(from_))
    if to:
        q = q.where(AuditEvent.at < _start(to + timedelta(days=1)))
    return [{"id": str(e.id), "at": run_events.iso(e.at), "event": e.event, "actor": actor, "object_type": e.object_type, "object_id": e.object_id,
             "before": e.before, "after": e.after} for e, actor in (await db.execute(q)).all()]


@router.get("/quality")
async def quality(from_: date | None = Query(None, alias="from"), to: date | None = None, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    """Per agent and model: how often users flagged an answer as wrong, and how often they rejected its proposals."""
    to = to or date.today()
    from_ = from_ or (to - timedelta(days=29))
    lo, hi = _start(from_), _start(to + timedelta(days=1))
    flagged = func.count(func.distinct(case((Feedback.verdict.in_(("incorrect", "hallucination")), Run.id))))
    runs_q = (select(Agent.slug, Run.model_id, func.count(func.distinct(Run.id)), flagged)
              .select_from(Run).join(Agent, Agent.id == Run.agent_id).outerjoin(Feedback, Feedback.run_id == Run.id)
              .where(Run.created_at >= lo, Run.created_at < hi, Run.status.in_(("completed", "awaiting_approval"))).group_by(Agent.slug, Run.model_id))
    props_q = (select(Agent.slug, Run.model_id, func.count().filter(ProposedAction.status == "rejected"), func.count().filter(ProposedAction.status.in_(("rejected", "executed", "failed"))))
               .select_from(ProposedAction).join(Run, Run.id == ProposedAction.run_id).join(Agent, Agent.id == ProposedAction.agent_id)
               .where(ProposedAction.created_at >= lo, ProposedAction.created_at < hi).group_by(Agent.slug, Run.model_id))
    out: dict = {}
    for slug, model, runs, flags in (await db.execute(runs_q)).all():
        out[(slug, model)] = {"agent": slug, "model_id": model, "runs": runs, "flagged": flags, "flag_rate": round(flags / runs, 4) if runs else None,
                              "proposals_decided": 0, "rejected": 0, "rejection_rate": None}
    for slug, model, rejected, decided in (await db.execute(props_q)).all():
        row = out.setdefault((slug, model), {"agent": slug, "model_id": model, "runs": 0, "flagged": 0, "flag_rate": None})
        row.update(proposals_decided=decided, rejected=rejected, rejection_rate=round(rejected / decided, 4) if decided else None)
    return {"from": from_.isoformat(), "to": to.isoformat(), "rows": sorted(out.values(), key=lambda r: (r["agent"], str(r["model_id"])))}
