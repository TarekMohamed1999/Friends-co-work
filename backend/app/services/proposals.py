"""Approving and rejecting proposals, and the executor that writes to the ERP (doc 03 C13, flow 5.3).

Only this module builds an ErpGateway with Caller.EXECUTOR. The user's own ERP session does the write, so
the ERP's permissions and its audit trail ("owner") are the user's."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import registry
from app.erp import gateway as erp
from app.erp.errors import ErpError
from app.erp.policy import Caller
from app.models import Agent, ProposedAction, Run, User
from app.services import audit, authz, run_events

OPEN = ("pending", "executing")


class ProposalError(Exception):
    def __init__(self, status: int, type_: str, message: str):
        super().__init__(message)
        self.status, self.type, self.message = status, type_, message


def _now() -> datetime:
    return datetime.now(timezone.utc)


def erp_link(base_url: str, doctype: str, name: str) -> str:
    return f"{base_url.rstrip('/')}/app/{doctype.lower().replace(' ', '-')}/{name}"


async def _settle_run(db: AsyncSession, run_id) -> None:
    """A run waits for approval while any of its proposals is open; when none is, it is completed."""
    open_count = (await db.execute(select(func.count()).select_from(ProposedAction)
                                   .where(ProposedAction.run_id == run_id, ProposedAction.status.in_(OPEN)))).scalar_one()
    run = await db.get(Run, run_id)
    if run is not None and run.status == "awaiting_approval" and not open_count:
        run.status = "completed"


async def _load(db: AsyncSession, user: User, proposal_id) -> ProposedAction:
    try:
        p = await db.get(ProposedAction, uuid.UUID(str(proposal_id)))
    except ValueError:  # a malformed id is the same as a missing one
        p = None
    if p is None or (p.user_id != user.id and not user.is_admin):
        raise ProposalError(404, "NotFound", "Proposal not found")
    return p


async def _claim(db: AsyncSession, proposal_id, user_id, new_status: str) -> ProposedAction:
    """Atomic pending -> new_status. Two clicks (or two tabs) race here and exactly one wins."""
    row = (await db.execute(
        update(ProposedAction).where(ProposedAction.id == proposal_id, ProposedAction.status == "pending", ProposedAction.user_id == user_id)
        .values(status=new_status, decided_at=_now()).returning(ProposedAction.id))).first()
    if row is None:
        await db.rollback()
        raise ProposalError(409, "AlreadyHandled", "This proposal was already handled")
    await db.commit()
    return await db.get(ProposedAction, proposal_id, populate_existing=True)


async def approve(db: AsyncSession, user: User, sid: str, proposal_id) -> tuple[ProposedAction, str | None]:
    p = await _load(db, user, proposal_id)
    if p.user_id != user.id:
        raise ProposalError(403, "PermissionError", "Only the person who started the run can approve its proposals")
    agent = await db.get(Agent, p.agent_id)
    if not await authz.can(db, user, agent, "approve"):
        raise ProposalError(403, "PermissionError", "You do not have the Approve right on this agent")
    if p.status == "pending" and p.expires_at <= _now():
        await expire_due(db)
        raise ProposalError(409, "Expired", "This proposal has expired. Run the agent again")
    defn = registry.get(agent.slug)
    p = await _claim(db, p.id, user.id, "executing")
    run_id, action, doctype, name, payload, base = p.run_id, p.action, p.target_doctype, p.target_name, dict(p.payload or {}), p.base_modified
    target = await erp.current_target(db)
    gw = erp.ErpGateway(sid, Caller.EXECUTOR, target, read_methods=defn.erp_read_methods if defn else frozenset(),
                        write_methods=defn.erp_write_methods if defn else frozenset())
    try:
        if action == "insert_draft":
            if doctype == "ToDo" and not payload.get("allocated_to"):
                payload["allocated_to"] = user.erp_user
            result = await gw.insert_draft(payload)
            res_doctype, res_name = doctype, (result or {}).get("name")
        elif action == "update_draft":
            result = await gw.update_draft(doctype, name or "", payload, str(base) if base else None)
            res_doctype, res_name = doctype, name
        else:
            await gw.call_method(name or "", **payload)
            res_doctype, res_name = doctype, None
    except ErpError as e:
        p = await db.get(ProposedAction, proposal_id, populate_existing=True)
        p.status, p.erp_error, p.payload = "failed", e.message[:1000], None
        audit.record(db, "proposal_failed", user.id, "proposal", p.id, after={"error": e.type})
        await _settle_run(db, run_id)
        await db.commit()
        await run_events.publish(run_id, "proposal.decided")
        status = 409 if e.type in ("ChangedSinceProposal", "TimestampMismatchError") else 422
        raise ProposalError(status, e.type, e.message) from None
    p = await db.get(ProposedAction, proposal_id, populate_existing=True)
    p.status, p.result_doctype, p.result_name, p.payload = "executed", res_doctype, res_name, None
    audit.record(db, "proposal_approved", user.id, "proposal", p.id, after={"doctype": res_doctype, "name": res_name})
    await _settle_run(db, run_id)
    await db.commit()
    await run_events.publish(run_id, "proposal.decided")
    link = erp_link(target.base_url, res_doctype, res_name) if res_name else None
    return p, link


async def reject(db: AsyncSession, user: User, proposal_id, note: str | None) -> ProposedAction:
    p = await _load(db, user, proposal_id)
    if p.user_id != user.id and not user.is_admin:
        raise ProposalError(404, "NotFound", "Proposal not found")
    # The runner may reject their own; an administrator may reject anyone's (never approve).
    if p.user_id == user.id:
        p = await _claim(db, p.id, user.id, "rejected")
    else:
        row = (await db.execute(update(ProposedAction).where(ProposedAction.id == p.id, ProposedAction.status == "pending")
                                .values(status="rejected", decided_at=_now()).returning(ProposedAction.id))).first()
        if row is None:
            await db.rollback()
            raise ProposalError(409, "AlreadyHandled", "This proposal was already handled")
        await db.commit()
        p = await db.get(ProposedAction, p.id, populate_existing=True)
    p.decision_note, p.payload = (note or "").strip()[:1000] or None, None
    audit.record(db, "proposal_rejected", user.id, "proposal", p.id, after={"note": p.decision_note})
    await _settle_run(db, p.run_id)
    await db.commit()
    await run_events.publish(p.run_id, "proposal.decided")
    return p


async def expire_due(db: AsyncSession) -> int:
    """Pending proposals past their expiry become `expired` and lose their payload."""
    rows = (await db.execute(select(ProposedAction).where(ProposedAction.status == "pending", ProposedAction.expires_at <= _now()))).scalars().all()
    run_ids = set()
    for p in rows:
        p.status, p.payload, p.decided_at = "expired", None, _now()
        run_ids.add(p.run_id)
    await db.flush()
    for rid in run_ids:
        await _settle_run(db, rid)
    if rows:
        audit.record(db, "proposals_expired", None, "proposal", None, after={"count": len(rows)})
    await db.commit()
    return len(rows)


async def pending_count(db: AsyncSession, user: User) -> int:
    return (await db.execute(select(func.count()).select_from(ProposedAction)
                             .where(ProposedAction.user_id == user.id, ProposedAction.status == "pending",
                                    ProposedAction.expires_at > _now()))).scalar_one()


def view(p: ProposedAction, agent_slug: str | None = None, link: str | None = None) -> dict:
    return {"id": str(p.id), "run_id": str(p.run_id), "agent": agent_slug, "action": p.action, "doctype": p.target_doctype,
            "target_name": p.target_name, "preview": p.preview, "status": p.status, "result_name": p.result_name,
            "result_doctype": p.result_doctype, "erp_error": p.erp_error, "decision_note": p.decision_note,
            "expires_at": run_events.iso(p.expires_at), "created_at": run_events.iso(p.created_at), "decided_at": run_events.iso(p.decided_at),
            "erp_link": link}
