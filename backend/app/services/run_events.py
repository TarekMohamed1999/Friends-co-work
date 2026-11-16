"""Run progress for the agent page. Every event carries the full current snapshot of the run,
so a page that reloads or misses an event is always brought up to date (doc 03 C11)."""

import json

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis import redis
from app.models import ProposedAction, Run, RunPlanItem, RunStep

TERMINAL = {"completed", "failed", "cancelled", "blocked", "awaiting_approval", "superseded"}


def channel(run_id) -> str:
    return f"events:{run_id}"


async def publish(run_id, type_: str) -> None:
    await redis().publish(channel(run_id), json.dumps({"type": type_}))


def iso(d):
    return d.isoformat() if d else None


async def snapshot(db: AsyncSession, run: Run) -> dict:
    steps = (await db.execute(select(RunStep).where(RunStep.run_id == run.id).order_by(RunStep.seq))).scalars().all()
    plan = (await db.execute(select(RunPlanItem).where(RunPlanItem.run_id == run.id).order_by(RunPlanItem.seq))).scalars().all()
    props = (await db.execute(select(ProposedAction).where(ProposedAction.run_id == run.id).order_by(ProposedAction.created_at))).scalars().all()
    return {
        "id": str(run.id), "status": run.status, "summary": run.summary, "output": run.output,
        "error": {"type": run.error_type, "message": run.error_message} if run.error_type else None,
        "cost_usd": float(run.cost_usd), "model_id": run.model_id, "started_at": iso(run.started_at), "finished_at": iso(run.finished_at),
        "steps": [{"seq": s.seq, "kind": s.kind, "label": s.label, "state": s.state} for s in steps],
        "plan": [{"seq": p.seq, "title": p.title, "state": p.state, "note": p.note} for p in plan],
        "proposals": [{"id": str(p.id), "action": p.action, "doctype": p.target_doctype, "target_name": p.target_name, "preview": p.preview,
                       "status": p.status, "result_name": p.result_name, "erp_error": p.erp_error} for p in props],
    }
