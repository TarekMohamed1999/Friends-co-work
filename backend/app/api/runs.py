import asyncio
import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import registry
from app.api.deps import current_session, current_user, err, require_grant
from app.core import db as cwdb
from app.core import queue
from app.core.config import get_config
from app.core.db import get_db
from app.core.redis import redis
from app.core.security import encrypt
from app.erp.errors import ErpError
from app.models import Agent, Department, Feedback, LlmCall, Run, RunFile, RunMessage, RunQuestion, ToolCall, User
from app.services import audit, intake, learning, run_events, runs, versions

router = APIRouter(prefix="/api/v1")
MAX_TEXT = 4000


async def _run_for(db: AsyncSession, user: User, run_id: str) -> Run:
    """The owner or an admin (read only) may see a run; anyone else gets the same 404 as a missing run."""
    try:
        r = await db.get(Run, uuid.UUID(run_id))
    except ValueError:
        r = None
    if r is None or (r.user_id != user.id and not user.is_admin):
        raise err(404, "NotFound", "Run not found")
    return r


@router.post("/agents/{slug}/runs", status_code=202)
async def start_run(slug: str, request: Request, agent: Agent = Depends(require_grant("run")), user: User = Depends(current_user),
                    db: AsyncSession = Depends(get_db)):
    defn = registry.get(slug)
    if agent.kind != "agent" or defn is None or defn.hidden:
        raise err(404, "NotFound", "Agent not found")
    if not agent.is_enabled or agent.connection_id is None or not agent.model_id:
        raise err(409, "AgentDisabled", "This agent is not switched on yet")
    form = await request.form()
    fields, uploads = {}, {}
    for f in defn.input_fields:
        v = form.get(f["key"])
        if f["type"] == "file":
            if v is None or not hasattr(v, "read"):
                if f.get("required"):
                    raise err(422, "ValidationError", f"Missing file: {f['label_en']}")
                continue
            uploads[f["key"]] = v
        else:
            v = (str(v).strip() if v is not None else "")
            if not v and f.get("required"):
                raise err(422, "ValidationError", f"Missing value: {f['label_en']}")
            if len(v) > MAX_TEXT:
                raise err(422, "ValidationError", f"{f['label_en']} is too long")
            fields[f["key"]] = v
    try:
        run = await runs.create(db, user, agent, fields, uploads)
    except intake.IntakeError as e:
        raise err(e.status, e.type, e.message) from None
    token = request.cookies.get(get_config().session_cookie, "")
    await db.commit()
    await queue.enqueue("execute_run", str(run.id), encrypt(token))
    return {"id": str(run.id), "status": run.status}


@router.get("/runs")
async def list_runs(agent: str | None = None, status: str | None = None, department: str | None = None,
                    user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    q = (select(Run, Agent).join(Agent, Agent.id == Run.agent_id).where(Run.parent_run_id.is_(None)).order_by(Run.created_at.desc()).limit(50))
    if department:
        q = q.join(Department, Department.id == Agent.department_id).where(Department.slug == department)
    if not user.is_admin:
        q = q.where(Run.user_id == user.id)
    if agent:
        q = q.where(Agent.slug == agent)
    if status:
        q = q.where(Run.status == status)
    return [{"id": str(r.id), "agent": a.slug, "agent_name_en": a.name_en, "agent_name_ar": a.name_ar, "status": r.status, "summary": r.summary,
             "created_at": run_events.iso(r.created_at), "cost_usd": float(r.cost_usd)} for r, a in (await db.execute(q)).all()]


@router.get("/runs/{run_id}")
async def get_run(run_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    run = await _run_for(db, user, run_id)
    snap = await run_events.snapshot(db, run)
    files = (await db.execute(select(RunFile).where(RunFile.run_id == run.id))).scalars().all()
    snap["files"] = [{"id": str(f.id), "filename": f.filename, "mime": f.mime, "size_bytes": f.size_bytes, "pages": f.pages,
                      "sha256": f.sha256, "purged": f.purged_at is not None} for f in files]
    snap["input_fields"] = run.input_fields
    snap["ai_calls"] = [{"seq": c.seq, "model_id": c.model_id, "input_tokens": c.input_tokens, "output_tokens": c.output_tokens,
                         "cost_usd": float(c.cost_usd), "latency_ms": c.latency_ms, "finish_reason": c.finish_reason, "zdr_enforced": c.zdr_enforced}
                        for c in (await db.execute(select(LlmCall).where(LlmCall.run_id == run.id).order_by(LlmCall.seq))).scalars()]
    snap["tool_calls"] = [{"tool": t.tool_name, "kind": t.kind, "status": t.status, "duration_ms": t.duration_ms, "args": t.args, "result": t.result}
                          for t in (await db.execute(select(ToolCall).where(ToolCall.run_id == run.id).order_by(ToolCall.created_at))).scalars()]
    snap["created_at"] = run_events.iso(run.created_at)
    return snap


@router.get("/runs/{run_id}/events")
async def events(run_id: str, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Server-sent events: the current state first, then the state again after every change, until the run ends."""
    run = await _run_for(db, user, run_id)
    rid = run.id
    await db.close()  # do not hold a database connection while streaming

    async def state():
        async with cwdb.session_maker()() as s:
            return await run_events.snapshot(s, await s.get(Run, rid))

    async def stream():
        pubsub = redis().pubsub()
        await pubsub.subscribe(run_events.channel(rid))  # subscribe before reading, so no change is missed
        last = None
        try:
            while True:
                snap = await state()
                if snap != last:  # an event that changed nothing visible is not sent again
                    last = snap
                    yield f"event: state\ndata: {json.dumps(snap)}\n\n"
                if snap["status"] in run_events.TERMINAL:
                    return
                while True:
                    if await request.is_disconnected():
                        return
                    msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=10)
                    if msg is not None:
                        await asyncio.sleep(0.15)  # merge bursts of events into one update
                        break
                    yield ": keepalive\n\n"
        finally:
            await pubsub.unsubscribe()
            await pubsub.aclose()

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class AnswerBody(BaseModel):
    option: str | None = Field(None, max_length=200)  # the `value` of one of the question's options
    text: str | None = Field(None, max_length=2000)  # free text, when the question allows it


@router.post("/runs/{run_id}/answer", status_code=202)
async def answer(run_id: str, body: AnswerBody, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Answer the open question of a run that is waiting (FR-AGT-11). Only the run's owner; the run then continues."""
    run = await _run_for(db, user, run_id)
    if run.user_id != user.id:
        raise err(404, "NotFound", "Run not found")  # an administrator may read a run but not answer for its owner
    q = (await db.execute(select(RunQuestion).where(RunQuestion.run_id == run.id, RunQuestion.status == "open")
                          .order_by(RunQuestion.seq.desc()).limit(1))).scalar_one_or_none()
    if run.status != "awaiting_input" or q is None:
        raise err(409, "NoOpenQuestion", "This run is not waiting for an answer")
    if q.expires_at <= datetime.now(timezone.utc):
        raise err(409, "QuestionExpired", "This question expired. Run the agent again")
    chosen = None
    if body.option is not None:
        chosen = next((o for o in (q.options or []) if o["value"] == body.option), None)
        if chosen is None:
            raise err(422, "ValidationError", "That is not one of the options")
        text = chosen["label"] if chosen["label"] == chosen["value"] else f'{chosen["label"]} ({chosen["value"]})'
    elif body.text and body.text.strip() and q.allow_free_text:
        text = body.text.strip()
    else:
        raise err(422, "ValidationError", "Choose an option" + (" or write an answer" if q.allow_free_text else ""))
    claimed = (await db.execute(update(RunQuestion).where(RunQuestion.id == q.id, RunQuestion.status == "open")  # two clicks: one wins
                                .values(status="answered", answer=text, answer_value=chosen["value"] if chosen else text,
                                        answered_at=datetime.now(timezone.utc)).returning(RunQuestion.id))).first()
    if claimed is None:
        raise err(409, "NoOpenQuestion", "This question was already answered")
    run.status = "queued"
    db.add(RunMessage(run_id=run.id, role="user", kind="answer", content=text))
    audit.record(db, "question_answered", user.id, "run", run.id, after={"seq": q.seq})
    token = request.cookies.get(get_config().session_cookie, "")
    await db.commit()
    await queue.enqueue("resume_run", str(run.id), encrypt(token))
    await run_events.publish(run.id, "question.answered")
    return {"id": str(run.id), "status": "queued"}


@router.post("/runs/{run_id}/cancel")
async def cancel(run_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    run = await _run_for(db, user, run_id)
    if run.user_id != user.id:
        raise err(403, "PermissionError", "Only the person who started the run can cancel it")
    if run.status in ("queued", "running"):
        if run.status == "queued":
            run.status = "cancelled"
            run.error_type, run.error_message = "cancelled", "The run was cancelled"
            await db.commit()
            await run_events.publish(run.id, "run.finished")
        else:
            await runs.request_cancel(run.id)
    return {"status": run.status}


@router.get("/runs/{run_id}/files/{file_id}")
async def download(run_id: str, file_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    run = await _run_for(db, user, run_id)
    try:
        f = await db.get(RunFile, uuid.UUID(file_id))
    except ValueError:
        f = None
    if f is None or f.run_id != run.id or f.purged_at is not None or not f.storage_path:
        raise err(404, "NotFound", "File not found")
    return FileResponse(f.storage_path, media_type=f.mime, filename=f.filename or "file", content_disposition_type="attachment")


class FeedbackBody(BaseModel):
    verdict: str = Field(pattern="^(correct|partly|incorrect|hallucination)$")
    note: str | None = Field(default=None, max_length=2000)
    call_seq: int | None = Field(default=None, ge=1)  # the AI call the verdict is about, if it is about one


@router.post("/runs/{run_id}/feedback", status_code=201)
async def give_feedback(run_id: str, body: FeedbackBody, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Tell us whether the answer was right. Feeds the quality report; the note is never shown to the model."""
    run = await _run_for(db, user, run_id)
    call_id = None
    if body.call_seq is not None:
        call = (await db.execute(select(LlmCall).where(LlmCall.run_id == run.id, LlmCall.seq == body.call_seq))).scalar_one_or_none()
        if call is None:
            raise err(404, "NotFound", "AI call not found")
        call_id = call.id
    f = Feedback(run_id=run.id, llm_call_id=call_id, user_id=user.id, verdict=body.verdict, note=(body.note or "").strip() or None)
    db.add(f)
    await db.commit()
    return {"id": str(f.id), "verdict": f.verdict}


CORRECTABLE = ("completed", "awaiting_approval")


class MessageBody(BaseModel):
    content: str = Field(min_length=1, max_length=2000)


async def _owned_finished(db: AsyncSession, user: User, run_id: str) -> Run:
    run = await _run_for(db, user, run_id)
    if run.user_id != user.id:
        raise err(404, "NotFound", "Run not found")  # an administrator may read a run but not change it
    if run.status not in CORRECTABLE:
        raise err(409, "NotFinished", "This run has no finished result to change")
    return run


@router.post("/runs/{run_id}/messages", status_code=202)
async def correct(run_id: str, body: MessageBody, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Tell the agent what is wrong (FR-AGT-12). It answers again as a new output version; the correction is also kept as feedback (FR-AGT-13)."""
    run = await _owned_finished(db, user, run_id)
    agent = await db.get(Agent, run.agent_id)
    defn = registry.get(agent.slug)
    if defn is None or not getattr(defn, "can_correct", False) or not run.state:
        raise err(409, "NotCorrectable", "This agent does not take corrections in the chat. Edit the result instead")
    if not agent.is_enabled:
        raise err(409, "AgentDisabled", "This agent is not switched on")
    text = body.content.strip()
    if not text:
        raise err(422, "ValidationError", "Write what is wrong")
    claimed = (await db.execute(update(Run).where(Run.id == run.id, Run.status.in_(CORRECTABLE)).values(status="queued").returning(Run.id))).first()
    if claimed is None:  # two sends at once: one wins
        raise err(409, "NotFinished", "This run has no finished result to change")
    db.add(RunMessage(run_id=run.id, role="user", kind="correction", content=text))
    db.add(Feedback(run_id=run.id, user_id=user.id, verdict="incorrect", note=text[:2000]))
    audit.record(db, "correction_sent", user.id, "run", run.id, after={"version": await versions.latest(db, run.id)})
    token = request.cookies.get(get_config().session_cookie, "")
    await db.commit()
    await queue.enqueue("continue_run", str(run.id), encrypt(token), text)
    await run_events.publish(run.id, "message.created")
    return {"id": str(run.id), "status": "queued"}


@router.get("/runs/{run_id}/versions")
async def list_versions(run_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    run = await _run_for(db, user, run_id)
    return await versions.listing(db, run.id)


@router.get("/runs/{run_id}/outputs/{version}")
async def get_output(run_id: str, version: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    run = await _run_for(db, user, run_id)
    row = await versions.get(db, run.id, version)
    if row is None:
        raise err(404, "NotFound", "Version not found")
    return {"version": row.version, "reason": row.reason, "output": row.output, "created_at": run_events.iso(row.created_at)}


class OutputBody(BaseModel):
    output: dict


@router.patch("/runs/{run_id}/output")
async def edit_output(run_id: str, body: OutputBody, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """The owner edits the result (AGT-08). It must still match the agent's output format; it becomes a new version."""
    run = await _owned_finished(db, user, run_id)
    agent = await db.get(Agent, run.agent_id)
    defn = registry.get(agent.slug)
    if defn is None:
        raise err(404, "NotFound", "Agent not found")
    try:
        clean = await defn.after_edit_run(db, run, defn.output_schema.model_validate(body.output).model_dump())
    except ValidationError:
        raise err(422, "ValidationError", "The edited result does not match the agent's format") from None
    before = run.output
    version = await versions.edit(db, run, clean)
    audit.record(db, "output_version", user.id, "run", run.id, after={"version": version, "reason": "edit"})
    await learning.record_output_edit(db, run, user.id, before, clean)  # M-77: the engineer's edit as a diff, approvals, chosen ERP items (write-only)
    await db.commit()
    await run_events.publish(run.id, "output.version")
    return {"version": version}


@router.post("/runs/{run_id}/package/approve")
async def approve_package(run_id: str, request: Request, user: User = Depends(current_user), s=Depends(current_session), db: AsyncSession = Depends(get_db)):
    """Approve all of a run's package proposals in order; stops at the first failure and reports what ran (flow 4.3)."""
    from app.services import proposals
    try:
        result = await proposals.approve_package(db, user, s.sid, uuid.UUID(run_id))
        await _learn_from_push(request, db, user, run_id)
        return result
    except ValueError:
        raise err(404, "NotFound", "Package not found") from None
    except proposals.ProposalError as e:
        raise err(e.status, e.type, e.message) from None


async def _learn_from_push(request: Request, db: AsyncSession, user: User, run_id: str) -> None:
    """After approved templates were created in the ERP, store them in the Inventory as precedents (M-70). Never breaks the push."""
    from app.services import inventory as inv
    try:
        await learning.record_pushed(db, user, uuid.UUID(run_id))  # M-77: the approved, executed templates with their final breakdown
        await db.commit()
    except Exception:  # noqa: BLE001 - recording is a convenience
        await db.rollback()
    try:
        queued = await inv.record_precedents(db, user, uuid.UUID(run_id))
        await db.commit()
        token = request.cookies.get(get_config().session_cookie, "")
        for r in queued:
            await queue.enqueue("execute_run", str(r.id), encrypt(token))
    except Exception:  # a precedent is a convenience: the push itself already succeeded
        await db.rollback()


class PushBody(BaseModel):
    numbers: list[str] = Field(default_factory=list, max_length=500)  # BOQ item numbers of the templates to push (the row button)
    approved: bool = False  # "Push approved": every line the engineer ticked
    confirmed: bool = False


async def _item_gateway(db: AsyncSession, s, run_id: str):
    """The user's own ERP gateway with the run's agent read methods, to check the Items of a push before anything is written."""
    from app.erp import gateway as erp_gw
    from app.erp.policy import Caller
    run = await db.get(Run, uuid.UUID(run_id))
    defn = registry.get((await db.get(Agent, run.agent_id)).slug) if run else None
    return erp_gw.ErpGateway(s.sid, Caller.AGENT_TOOL, await erp_gw.current_target(db), read_methods=defn.erp_read_methods if defn else frozenset())


@router.post("/runs/{run_id}/push/preview")
async def push_preview(run_id: str, body: PushBody, user: User = Depends(current_user), s=Depends(current_session), db: AsyncSession = Depends(get_db)):
    """The exact list a push would create, for the confirmation dialog (M-36). Writes nothing."""
    from app.services import proposals, push
    try:
        planned = await push.plan(db, user, uuid.UUID(run_id), body.numbers, body.approved)
        return push.public(await push.check_groups(planned, await _item_gateway(db, s, run_id)))
    except ValueError:
        raise err(404, "NotFound", "Run not found") from None
    except proposals.ProposalError as e:
        raise err(e.status, e.type, e.message) from None


@router.post("/runs/{run_id}/push")
async def push_templates(run_id: str, body: PushBody, request: Request, user: User = Depends(current_user), s=Depends(current_session), db: AsyncSession = Depends(get_db)):
    """Create the chosen templates in the ERP after the engineer's confirmation. A blocked template stops the whole push (nothing is written)."""
    from app.services import proposals, push
    if not body.confirmed:
        raise err(422, "ConfirmationRequired", "Confirm the list before anything is created")
    try:
        planned = await push.check_groups(await push.plan(db, user, uuid.UUID(run_id), body.numbers, body.approved), await _item_gateway(db, s, run_id))
        if planned["blocked"]:
            raise err(422, "Blocked", "Fix the flagged templates first: " + "; ".join(f'{b["key"]}: {b["reasons"][0]}' for b in planned["blocked"][:5]))
        await push.create_proposals(db, user, uuid.UUID(run_id), planned)
        await db.commit()
        result = await proposals.approve_package(db, user, s.sid, uuid.UUID(run_id)) if planned["create"] else {"executed": [], "failed": None, "remaining": 0}
    except ValueError:
        raise err(404, "NotFound", "Run not found") from None
    except proposals.ProposalError as e:
        raise err(e.status, e.type, e.message) from None
    await run_events.publish(uuid.UUID(run_id), "proposal.decided")
    await _learn_from_push(request, db, user, run_id)
    return {**result, "plan": push.public(planned)}


class AddBody(BaseModel):
    tender: str = Field(min_length=1, max_length=140)
    numbers: list[str] = Field(default_factory=list, max_length=1000)
    approved: bool = True
    confirmed: bool = False


@router.post("/runs/{run_id}/tender/add/preview")
async def add_preview(run_id: str, body: AddBody, user: User = Depends(current_user), s=Depends(current_session), db: AsyncSession = Depends(get_db)):
    """What Add all to Tender would send, and what it leaves out (M-36). Reads the Tender as the user; writes nothing."""
    from app.erp import gateway as erp_gw
    from app.erp.policy import Caller
    from app.services import proposals, push
    try:
        rid = uuid.UUID(run_id)
        run = await db.get(Run, rid)
        defn = registry.get((await db.get(Agent, run.agent_id)).slug) if run else None
        gw = erp_gw.ErpGateway(s.sid, Caller.AGENT_TOOL, await erp_gw.current_target(db), read_methods=defn.erp_read_methods if defn else frozenset())
        return await push.plan_add(db, user, rid, body.tender, body.numbers, body.approved, gw)
    except ValueError:
        raise err(404, "NotFound", "Run not found") from None
    except proposals.ProposalError as e:
        raise err(e.status, e.type, e.message) from None
    except ErpError as e:
        raise err(422, e.type, e.message) from None


@router.post("/runs/{run_id}/tender/add")
async def add_to_tender(run_id: str, body: AddBody, user: User = Depends(current_user), s=Depends(current_session), db: AsyncSession = Depends(get_db)):
    """Add the ticked lines to the Tender in one call, after the engineer's confirmation (M-36). Lines with no template are reported, not added."""
    from app.erp import gateway as erp_gw
    from app.erp.policy import Caller
    from app.services import proposals, push
    if not body.confirmed:
        raise err(422, "ConfirmationRequired", "Confirm the list before anything is added")
    try:
        rid = uuid.UUID(run_id)
        run = await db.get(Run, rid)
        defn = registry.get((await db.get(Agent, run.agent_id)).slug) if run else None
        gw = erp_gw.ErpGateway(s.sid, Caller.AGENT_TOOL, await erp_gw.current_target(db), read_methods=defn.erp_read_methods if defn else frozenset())
        planned = await push.plan_add(db, user, rid, body.tender, body.numbers, body.approved, gw)
        if not planned["add"]:
            raise err(422, "NothingToAdd", "No ticked line has a template and a quantity yet")
        p = await push.create_add(db, user, rid, planned)
        await db.commit()
        p, _link = await proposals.approve(db, user, s.sid, p.id)
    except ValueError:
        raise err(404, "NotFound", "Run not found") from None
    except proposals.ProposalError as e:
        raise err(e.status, e.type, e.message) from None
    except ErpError as e:
        raise err(422, e.type, e.message) from None
    await run_events.publish(rid, "proposal.decided")
    return {"added": (p.preview or {}).get("result", {}), "left_out": planned["left_out"], "tender": planned["tender"]}
