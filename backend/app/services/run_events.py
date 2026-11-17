"""Run progress for the agent page. Every event carries the full current snapshot of the run,
so a page that reloads or misses an event is always brought up to date (doc 03 C11)."""

import json

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis import redis
from app.models import ProposedAction, Run, RunMessage, RunOutput, RunPlanItem, RunQuestion, RunStep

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
    questions = (await db.execute(select(RunQuestion).where(RunQuestion.run_id == run.id).order_by(RunQuestion.seq))).scalars().all()
    qs = [{"id": str(q.id), "seq": q.seq, "question": q.question, "options": q.options or [], "allow_free_text": q.allow_free_text,
           "status": q.status, "answer": q.answer, "expires_at": iso(q.expires_at)} for q in questions]
    outs = (await db.execute(select(RunOutput.version, RunOutput.reason).where(RunOutput.run_id == run.id).order_by(RunOutput.version))).all()
    msgs = (await db.execute(select(RunMessage).where(RunMessage.run_id == run.id).order_by(RunMessage.created_at))).scalars().all()
    package = [p for p in props if p.package_run_id == run.id]
    return {
        "package": {"total": len(package), "pending": sum(1 for p in package if p.status in ("pending", "executing")), "executed": sum(1 for p in package if p.status == "executed"),
                    "failed": sum(1 for p in package if p.status == "failed"), "superseded": sum(1 for p in package if p.status == "superseded")} if package else None,
        "version": outs[-1][0] if outs else None, "versions": [{"version": v, "reason": r} for v, r in outs],
        "messages": [{"role": m.role, "kind": m.kind, "content": m.content, "output_version": m.output_version, "created_at": iso(m.created_at)} for m in msgs],
        "question": next((q for q in qs if q["status"] == "open"), None), "questions": qs,
        "id": str(run.id), "status": run.status, "summary": run.summary, "output": run.output,
        "error": {"type": run.error_type, "message": run.error_message} if run.error_type else None,
        "cost_usd": float(run.cost_usd), "model_id": run.model_id, "started_at": iso(run.started_at), "finished_at": iso(run.finished_at),
        "steps": [{"seq": s.seq, "kind": s.kind, "label": s.label, "state": s.state} for s in steps],
        "plan": [{"seq": p.seq, "title": p.title, "state": p.state, "note": p.note} for p in plan],
        "proposals": [{"id": str(p.id), "action": p.action, "doctype": p.target_doctype, "target_name": p.target_name, "preview": p.preview,
                       "status": p.status, "result_name": p.result_name, "erp_error": p.erp_error} for p in props],
    }
