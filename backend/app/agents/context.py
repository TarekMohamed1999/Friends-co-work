"""What an agent's tools and the run engine share while one run is in progress."""

import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select

from app.core import db as cwdb
from app.erp.gateway import ErpGateway
from app.models import ProposedAction, RunPlanItem, RunStep, ToolCall
from app.services import run_events
from app.services import settings as settings_svc


def _now():
    return datetime.now(timezone.utc)


@dataclass
class AgentContext:
    run_id: uuid.UUID
    agent_id: uuid.UUID
    user_id: uuid.UUID
    department_id: uuid.UUID
    language: str
    can_approve: bool
    erp: ErpGateway | None
    seq: int = 0
    prepared: list = field(default_factory=list)  # PreparedInput list, kept for the evidence check

    # ---- named steps ------------------------------------------------------
    async def start_step(self, kind: str, label: str) -> int:
        self.seq += 1
        async with cwdb.session_maker()() as db:
            db.add(RunStep(run_id=self.run_id, seq=self.seq, kind=kind, label=label, state="running", started_at=_now()))
            await db.commit()
        await run_events.publish(self.run_id, "step.started")
        return self.seq

    async def finish_step(self, seq: int, ok: bool = True) -> None:
        async with cwdb.session_maker()() as db:
            s = (await db.execute(select(RunStep).where(RunStep.run_id == self.run_id, RunStep.seq == seq))).scalar_one()
            s.state, s.finished_at = ("done" if ok else "failed"), _now()
            await db.commit()
        await run_events.publish(self.run_id, "step.finished")

    @asynccontextmanager
    async def step(self, kind: str, label: str):
        seq = await self.start_step(kind, label)
        try:
            yield
        except BaseException:
            await self.finish_step(seq, ok=False)
            raise
        await self.finish_step(seq)

    # ---- tools ------------------------------------------------------------
    @asynccontextmanager
    async def tool_scope(self, name: str, kind: str, args: dict, label: str):
        """Wraps one tool call: a visible step plus a tool_calls row (args and result are payload)."""
        rec = {"result": None}
        t0, status = time.monotonic(), "ok"
        seq = await self.start_step("tool_call", label)
        try:
            yield rec
        except BaseException:
            status = "error"
            raise
        finally:
            async with cwdb.session_maker()() as db:
                db.add(ToolCall(run_id=self.run_id, tool_name=name, kind=kind, args=args, result=rec["result"], status=status,
                                duration_ms=int((time.monotonic() - t0) * 1000)))
                await db.commit()
            await self.finish_step(seq, ok=status == "ok")

    async def propose(self, action: str, doctype: str, payload: dict, preview: dict, target_name: str | None = None) -> str:
        """Store a pending proposal. Nothing reaches the ERP until the user approves (flow 5.3)."""
        async with cwdb.session_maker()() as db:
            days = int(await settings_svc.get(db, "proposal.expiry_days"))
            p = ProposedAction(run_id=self.run_id, user_id=self.user_id, agent_id=self.agent_id, action=action, target_doctype=doctype,
                               target_name=target_name, payload=payload, preview=preview, status="pending",
                               expires_at=_now() + timedelta(days=days))
            db.add(p)
            await db.commit()
            pid = str(p.id)
        await run_events.publish(self.run_id, "proposal.created")
        return pid

    async def replace_plan(self, items: list[dict]) -> None:
        async with cwdb.session_maker()() as db:
            await db.execute(delete(RunPlanItem).where(RunPlanItem.run_id == self.run_id))
            db.add_all(RunPlanItem(run_id=self.run_id, seq=i, title=it["title"][:500], state=it["state"], note=(it.get("note") or None))
                       for i, it in enumerate(items, start=1))
            await db.commit()
        await run_events.publish(self.run_id, "plan.updated")
