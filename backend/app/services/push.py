"""Push: create the approved templates in the ERP (M-33, M-34, M-36). T4 is not an agent, only this action.

The engineer's confirmation is the approval. Each template becomes one proposal of the run's package and the package is executed in order
by `approve_package`. A template with a breakdown is created with every line at rate 0 (M-28, M-29); a template without one is a name-only
draft. Nothing here creates an ERP Item (M-38): a breakdown line with no existing item code blocks the push."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.departments.tender import title_rules
from app.models import Agent, ProposedAction, Run, User
from app.services import audit, authz, run_events
from app.services import settings as settings_svc
from app.services.proposals import ProposalError

V1 = "contracting.contracting.api.external.v1."
FULL, DRAFT = V1 + "create_work_item_template", V1 + "create_work_item_template_draft"
TEMPLATE_DOCTYPE = "Work Item Template V2"
PUSHERS = ("tender.item_summariser", "tender.breakdown_engineer")
TABLES = ("material_items", "labor_items", "subcontract_items", "equipment_items")


def _blockers(line: dict) -> list[str]:
    out = list(title_rules.check(line.get("template_name", ""), line.get("source_text", "")))  # rechecked: the engineer may have edited the title
    if not line.get("uom"):
        out.append("no unit")
    for i, b in enumerate(line.get("breakdown") or [], start=1):
        if b.get("table") not in TABLES:
            out.append(f"breakdown line {i}: unknown part")
        if not (b.get("item") or "").strip():
            out.append(f"breakdown line {i}: no ERP item code (enter an existing item)")  # M-38
        if not b.get("qty_per_unit") or float(b["qty_per_unit"]) <= 0:
            out.append(f"breakdown line {i}: quantity per unit must be more than 0")
    return out


async def plan(db: AsyncSession, user: User, run_id, numbers: list[str] | None, approved: bool) -> dict:
    """What a push would create now: `create` (ready), `blocked` (with the reasons), `done` (already created), `skipped` (reusing an existing template)."""
    run = await db.get(Run, run_id)
    if run is None or run.user_id != user.id:
        raise ProposalError(404, "NotFound", "Run not found")
    agent = await db.get(Agent, run.agent_id)
    if agent.slug not in PUSHERS:
        raise ProposalError(409, "NotPushable", "This agent has no templates to push")
    # T3 lists its proposals under "lines"; T2 lists matches under "lines" and its proposed templates under "templates"
    key = "templates" if agent.slug == "tender.breakdown_engineer" else "lines"
    if run.status not in ("completed", "awaiting_approval") or not isinstance(run.output, dict) or key not in run.output:
        raise ProposalError(409, "NotFinished", "This run has no template list to push")
    if not await authz.can(db, user, agent, "approve"):
        raise ProposalError(403, "PermissionError", "You do not have the Approve right on this agent")
    chosen = [ln for ln in run.output[key] if (ln["boq_item_no"] in (numbers or [])) or (approved and ln.get("approved"))]
    if not chosen:
        raise ProposalError(422, "NothingToPush", "Choose at least one template" if not approved else "No template is approved yet")
    done = {p.preview.get("key") for p in (await db.execute(select(ProposedAction).where(ProposedAction.package_run_id == run.id,
                                                                                        ProposedAction.status == "executed"))).scalars() if p.preview}
    out = {"create": [], "blocked": [], "done": [], "skipped": []}
    for ln in chosen:
        key, item = ln["boq_item_no"], {"key": ln["boq_item_no"], "title": ln["template_name"], "uom": ln.get("uom"), "category": ln.get("category"),
                                        "lines": len(ln.get("breakdown") or [])}
        if key in done:
            out["done"].append(item)
        elif ln.get("decision") == "reuse":
            out["skipped"].append({**item, "reuse": ln.get("existing_template")})
        elif problems := _blockers(ln):
            out["blocked"].append({**item, "reasons": problems})
        else:
            out["create"].append({**item, "_line": ln})
    return out


def public(p: dict) -> dict:
    return {k: [{x: y for x, y in i.items() if x != "_line"} for i in v] for k, v in p.items()}


async def create_proposals(db: AsyncSession, user: User, run_id, planned: dict) -> int:
    """One proposal per template to create, in order; earlier unfinished proposals for the same line are replaced. The caller approves the package."""
    run = await db.get(Run, run_id)
    days = int(await settings_svc.get(db, "proposal.expiry_days"))
    pos = (await db.execute(select(func.max(ProposedAction.position)).where(ProposedAction.package_run_id == run.id))).scalar_one() or 0
    keys = [i["key"] for i in planned["create"]]
    old = [p for p in (await db.execute(select(ProposedAction).where(ProposedAction.package_run_id == run.id,
                                                                     ProposedAction.status.in_(("pending", "failed"))))).scalars()
           if p.preview and p.preview.get("key") in keys]
    for p in old:
        p.status, p.payload = "superseded", None
    for item in planned["create"]:
        ln, pos = item["_line"], pos + 1
        breakdown = ln.get("breakdown") or []
        payload = {"template_name": ln["template_name"], "uom": ln["uom"], "category": ln.get("category"), "description": ln.get("description")}
        if breakdown:
            payload["lines"] = [{"table": b["table"], "item": b["item"].strip(), "qty_per_unit": b["qty_per_unit"], "rate": 0} for b in breakdown]
        method = FULL if breakdown else DRAFT
        db.add(ProposedAction(run_id=run.id, package_run_id=run.id, position=pos, user_id=user.id, agent_id=run.agent_id, action="call_method",
                              target_doctype=TEMPLATE_DOCTYPE, target_name=method, payload=payload, status="pending",
                              preview={"key": item["key"], "title": ln["template_name"], "uom": ln["uom"], "lines": len(breakdown)},
                              expires_at=datetime.now(timezone.utc) + timedelta(days=days)))
    if planned["create"]:
        run.status = "awaiting_approval"
        audit.record(db, "push_confirmed", user.id, "run", run.id, after={"templates": len(planned["create"])})
    await db.flush()
    return len(planned["create"])
