"""Approving and rejecting proposals, and the executor that writes to the ERP (doc 03 C13, flow 5.3).

Only this module builds an ErpGateway with Caller.EXECUTOR. The user's own ERP session does the write, so
the ERP's permissions and its audit trail ("owner") are the user's."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import and_, func, or_, select, update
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
                                   .where(ProposedAction.run_id == run_id, or_(ProposedAction.status.in_(OPEN),
                                                                and_(ProposedAction.status == "failed", ProposedAction.package_run_id.is_not(None)))))).scalar_one()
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


async def _claim(db: AsyncSession, proposal_id, user_id, new_status: str, from_status: tuple = ("pending",)) -> ProposedAction:
    """Atomic pending -> new_status. Two clicks (or two tabs) race here and exactly one wins."""
    row = (await db.execute(
        update(ProposedAction).where(ProposedAction.id == proposal_id, ProposedAction.status.in_(from_status), ProposedAction.user_id == user_id)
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
    return await _perform(db, user, sid, p, agent, defn)


def resolve_refs(value, results: dict[str, str]):
    """Replace `"$ref:<proposal id>"` by that proposal's result name (flow 4.3). An unknown reference is an error, never passed on."""
    if isinstance(value, str) and value.startswith("$ref:"):
        rid = value[5:]
        if rid not in results:
            raise ProposalError(409, "DependencyNotExecuted", "A step this one depends on has not been executed")
        return results[rid]
    if isinstance(value, dict):
        return {k: resolve_refs(v, results) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve_refs(v, results) for v in value]
    return value


async def _perform(db: AsyncSession, user: User, sid: str, p: ProposedAction, agent: Agent, defn, results: dict[str, str] | None = None,
                   keep_payload: bool = False) -> tuple[ProposedAction, str | None]:
    """Run one claimed (`executing`) proposal against the ERP as the user. `keep_payload` leaves the payload after a failure so a package can be retried."""
    proposal_id = p.id
    run_id, action, doctype, name, payload, base = p.run_id, p.action, p.target_doctype, p.target_name, dict(p.payload or {}), p.base_modified
    if results is not None:
        try:
            payload = resolve_refs(payload, results)
        except ProposalError:
            p.status = "pending" if keep_payload else "failed"
            await db.commit()
            raise
    target = await erp.current_target(db)
    gw = erp.ErpGateway(sid, Caller.EXECUTOR, target, read_methods=defn.erp_read_methods if defn else frozenset(),
                        write_methods=defn.erp_write_methods if defn else frozenset())
    extra = None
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
            result = await gw.call_method(name or "", **payload)
            res_doctype, res_name = doctype, (result.get("name") if isinstance(result, dict) else None)
            if isinstance(result, dict) and "added" in result:  # add_boq_lines: what was added, skipped and missing stays visible on the proposal
                extra = {"added": sorted(result.get("added") or []), "skipped": result.get("skipped") or [], "missing": result.get("missing") or {}}
    except ErpError as e:
        p = await db.get(ProposedAction, proposal_id, populate_existing=True)
        p.status, p.erp_error = "failed", e.message[:1000]
        if not keep_payload:
            p.payload = None
        audit.record(db, "proposal_failed", user.id, "proposal", p.id, after={"error": e.type})
        await _settle_run(db, run_id)
        await db.commit()
        await run_events.publish(run_id, "proposal.decided")
        status = 409 if e.type in ("ChangedSinceProposal", "TimestampMismatchError") else 422
        raise ProposalError(status, e.type, e.message) from None
    p = await db.get(ProposedAction, proposal_id, populate_existing=True)
    p.status, p.result_doctype, p.result_name, p.payload = "executed", res_doctype, res_name, None
    if extra is not None:
        p.preview = {**(p.preview or {}), "result": extra}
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


MAX_EDIT = 1000


async def edit(db: AsyncSession, user: User, proposal_id, fields: dict) -> ProposedAction:
    """The runner edits fields of a pending proposal before approving it (FR-AGT-08, D23). Only fields the proposal declares in `preview.editable`;
    each value must stay a non-empty string. Everything else in the payload is untouched, so an edit can never add a field or change the target."""
    p = await _load(db, user, proposal_id)
    if p.user_id != user.id:
        raise ProposalError(403, "PermissionError", "Only the person who started the run can edit its proposals")
    editable = set((p.preview or {}).get("editable") or [])
    if p.status != "pending" or p.payload is None:
        raise ProposalError(409, "AlreadyHandled", "This proposal can no longer be edited")
    if not fields or not set(fields) <= editable:
        raise ProposalError(422, "ValidationError", "Only these fields can be edited: " + (", ".join(sorted(editable)) or "none"))
    clean = {}
    for k, v in fields.items():
        if not isinstance(v, str) or not v.strip() or len(v) > MAX_EDIT:
            raise ProposalError(422, "ValidationError", f"{k} must be a non-empty text of at most {MAX_EDIT} characters")
        clean[k] = v.strip()
    p.payload = {**p.payload, **clean}
    shown = [{**f, "value": clean[f["key"]]} if f.get("key") in clean else f for f in (p.preview or {}).get("fields", [])]
    p.preview = {**(p.preview or {}), "fields": shown, "edited": True}
    audit.record(db, "proposal_edited", user.id, "proposal", p.id, after={"fields": sorted(clean)})
    await db.commit()
    await run_events.publish(p.run_id, "proposal.decided")
    return p


def view(p: ProposedAction, agent_slug: str | None = None, link: str | None = None) -> dict:
    return {"id": str(p.id), "run_id": str(p.run_id), "agent": agent_slug, "action": p.action, "doctype": p.target_doctype,
            "target_name": p.target_name, "preview": p.preview, "status": p.status, "result_name": p.result_name,
            "result_doctype": p.result_doctype, "erp_error": p.erp_error, "decision_note": p.decision_note,
            "expires_at": run_events.iso(p.expires_at), "created_at": run_events.iso(p.created_at), "decided_at": run_events.iso(p.decided_at),
            "erp_link": link}


async def approve_package(db: AsyncSession, user: User, sid: str, run_id) -> dict:
    """Approve every open proposal of a package in order (flow 4.3). Stops at the first failure and says what ran and what did not;
    running it again skips what already executed and tries the failed one again."""
    run = await db.get(Run, run_id)
    if run is None or run.user_id != user.id:
        raise ProposalError(404, "NotFound", "Package not found")
    props = list((await db.execute(select(ProposedAction).where(ProposedAction.package_run_id == run.id)
                                   .order_by(ProposedAction.position, ProposedAction.created_at))).scalars())
    if not props:
        raise ProposalError(404, "NotFound", "Package not found")
    results = {str(p.id): p.result_name for p in props if p.status == "executed" and p.result_name}
    done, failed = [], None
    rights: dict = {}
    for p in props:
        if p.status in ("executed", "rejected", "superseded", "expired"):
            continue
        agent = await db.get(Agent, p.agent_id)
        if p.agent_id not in rights:
            rights[p.agent_id] = await authz.can(db, user, agent, "approve")
        if not rights[p.agent_id]:
            raise ProposalError(403, "PermissionError", "You do not have the Approve right on this agent")
        if p.status == "pending" and p.expires_at <= _now():
            await expire_due(db)
            raise ProposalError(409, "Expired", "This proposal has expired. Run the agent again")
        if p.depends_on is not None and str(p.depends_on) not in results:
            failed = {"id": str(p.id), "type": "DependencyNotExecuted", "message": "A step this one depends on has not been executed"}
            break
        claimed = await _claim(db, p.id, user.id, "executing", ("pending", "failed"))
        try:
            claimed, _link = await _perform(db, user, sid, claimed, agent, registry.get(agent.slug), results, keep_payload=True)
        except ProposalError as e:
            failed = {"id": str(p.id), "type": e.type, "message": e.message}
            break
        results[str(p.id)] = claimed.result_name or ""
        done.append({"id": str(p.id), "result_doctype": claimed.result_doctype, "result_name": claimed.result_name})
    remaining = (await db.execute(select(func.count()).select_from(ProposedAction)
                                  .where(ProposedAction.package_run_id == run.id, ProposedAction.status.in_(("pending", "failed", "executing"))))).scalar_one()
    audit.record(db, "package_stopped" if failed else "package_approved", user.id, "run", run.id, after={"executed": len(done), "remaining": remaining})
    await db.commit()
    return {"executed": done, "failed": failed, "remaining": remaining}
