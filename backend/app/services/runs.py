"""Creating and executing runs (doc 03 C11). `execute` is what the arq worker calls."""

import asyncio
from contextlib import nullcontext
import logging
import shutil
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import structlog
from agents import Agent as SdkAgent
from agents import ModelSettings, RunContextWrapper, RunHooks, Runner
from agents.exceptions import MaxTurnsExceeded, ModelBehaviorError
from openai import APIConnectionError, APIStatusError
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import registry
from app.agents.context import AgentContext, RunPaused
from app.agents.tools import ask_user, update_plan
from app.core import db as cwdb
from app.core.config import get_config
from app.core.redis import redis
from app.core.security import decrypt
from app.erp.errors import ErpError
from app.erp.gateway import ErpGateway
from app.erp.policy import Caller
from app.llm import context as llm_context
from app.llm.client import build_model
from app.llm.context import BudgetExceeded, CallContext, NoCallContext
from app.llm.transport import ZdrNotAttested
from app.models import Agent, ModelConnection, ProposedAction, Run, RunFile, RunQuestion, RunStep, User
from app.services import audit, authz, intake, run_events, sessions, versions
from app.services import settings as settings_svc

log = logging.getLogger("cw.runs")
CANCEL_KEY = "cancel:{}"


class RunCancelled(Exception):
    pass


def files_dir(run_id) -> Path:
    return get_config().files_dir / "runs" / str(run_id)


async def request_cancel(run_id) -> None:
    await redis().set(CANCEL_KEY.format(run_id), "1", ex=3600)


async def _check_cancel(run_id) -> None:
    if await redis().get(CANCEL_KEY.format(run_id)):
        raise RunCancelled()


class Hooks(RunHooks):
    """Named model-call steps and the cancel check, between the SDK's turns."""

    async def on_llm_start(self, context: RunContextWrapper[AgentContext], agent, system_prompt, input_items):
        ctx = context.context
        await _check_cancel(ctx.run_id)
        ctx.model_step = await ctx.start_step("model_call", "Asking the model")

    async def on_llm_end(self, context: RunContextWrapper[AgentContext], agent, response):
        ctx = context.context
        if getattr(ctx, "model_step", None):
            await ctx.finish_step(ctx.model_step)
            ctx.model_step = None

    async def on_tool_start(self, context, agent, tool):
        await _check_cancel(context.context.run_id)


def _cause(e: BaseException, types: tuple) -> BaseException | None:
    """The OpenAI client wraps any transport error; look through the chain for ours."""
    seen = set()
    while e is not None and id(e) not in seen:
        if isinstance(e, types):
            return e
        seen.add(id(e))
        e = e.__cause__ or e.__context__
    return None


def explain(e: BaseException) -> tuple[str, str, str]:
    """(final status, error type, plain message). Never includes document content."""
    if _cause(e, (RunCancelled,)):
        return "cancelled", "cancelled", "The run was cancelled"
    if b := _cause(e, (BudgetExceeded,)):
        return "blocked", "budget", b.message
    if _cause(e, (ZdrNotAttested,)):
        return "failed", "zdr", "The model connection has no zero-retention attestation"
    if _cause(e, (NoCallContext,)):
        return "failed", "internal", "Internal error: the model call had no run context"
    if _cause(e, (asyncio.TimeoutError, TimeoutError)) and isinstance(e, APIConnectionError):
        return "failed", "provider_timeout", "The model provider did not answer in time. Try again"
    if isinstance(e, asyncio.TimeoutError):
        return "failed", "timeout", "The agent took too long and was stopped"
    if isinstance(e, MaxTurnsExceeded):
        return "failed", "too_many_steps", "The agent used too many steps and was stopped"
    if isinstance(e, (ModelBehaviorError, ValidationError)):
        return "failed", "bad_output", "The model did not return a valid answer"
    if isinstance(e, intake.IntakeError):
        return "failed", "file", e.message
    if isinstance(e, ChildError):
        return "failed", "child", e.message
    if isinstance(e, ErpError):
        if e.type in ("SessionExpired", "AuthenticationError"):
            return "failed", "erp_session", "Your ERP session expired. Sign in again and run the agent again"
        return "failed", "erp", e.message
    if isinstance(e, APIStatusError):
        return "failed", "provider", f"The model provider refused the request (HTTP {e.status_code})"
    if isinstance(e, APIConnectionError):
        return "failed", "provider", "The model provider could not be reached"
    return "failed", "internal", "Something went wrong. The administrator can see the details"


async def create(db: AsyncSession, user: User, agent: Agent, fields: dict, uploads: dict) -> Run:
    """Store the run and its files, and return it queued. The caller enqueues the job after commit."""
    values = await settings_svc.get_all(db)
    run = Run(agent_id=agent.id, department_id=agent.department_id, user_id=user.id, status="queued", input_fields=fields,
              fx_usd_egp=Decimal(str(values["fx.usd_egp"]["rate"])))
    db.add(run)
    await db.flush()
    folder = files_dir(run.id)
    try:
        for key, up in uploads.items():
            stored = await intake.save_upload(up, folder, int(values["upload.max_mb"]), list(values["upload.types"]))
            db.add(RunFile(run_id=run.id, filename=stored.filename, mime=stored.mime, size_bytes=stored.size, sha256=stored.sha256,
                           storage_path=str(stored.path)))
            run.input_fields = {**run.input_fields, key: stored.filename}
    except BaseException:
        await db.rollback()
        for p in folder.glob("*"):
            p.unlink(missing_ok=True)
        raise
    return run


class ChildError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class ChildUnavailable(ChildError):
    """The agent is not switched on, or the user may not run it: the pipeline leaves that step out instead of failing."""


async def create_child(parent_run_id: uuid.UUID, slug: str, fields: dict, share_files: bool = False) -> uuid.UUID:
    """A run of another agent for the same user, started by a code-driven agent or the Tender pipeline (doc 05 C25). It has its own cost,
    audit and proposals. The user must be allowed to run that agent; the check is made here, not trusted from the caller."""
    async with cwdb.session_maker()() as db:
        parent = await db.get(Run, parent_run_id)
        user = await db.get(User, parent.user_id)
        agent = (await db.execute(select(Agent).where(Agent.slug == slug))).scalar_one_or_none()
        if agent is None or not agent.is_enabled or agent.connection_id is None or not agent.model_id:
            raise ChildUnavailable(f"The agent {slug} is not switched on")
        if not await authz.can(db, user, agent, "run"):
            raise ChildUnavailable(f"You are not allowed to run the agent {slug}")
        child = Run(agent_id=agent.id, department_id=agent.department_id, user_id=user.id, parent_run_id=parent.id, status="queued",
                    input_fields=fields, fx_usd_egp=parent.fx_usd_egp)
        db.add(child)
        await db.flush()
        if share_files:
            await copy_files(db, parent.id, child.id)
        await db.commit()
        return child.id


async def copy_files(db: AsyncSession, src_run_id: uuid.UUID, dst_run_id: uuid.UUID) -> int:
    """Copy a run's uploaded files to another run (the bytes are copied, so a purge of one run never removes the other's file). Returns how many."""
    folder = files_dir(dst_run_id)
    n = 0
    for f in (await db.execute(select(RunFile).where(RunFile.run_id == src_run_id))).scalars().all():
        if not f.storage_path or not Path(f.storage_path).exists():
            continue
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / Path(f.storage_path).name
        shutil.copy2(f.storage_path, target)
        db.add(RunFile(run_id=dst_run_id, filename=f.filename, mime=f.mime, size_bytes=f.size_bytes, sha256=f.sha256, pages=f.pages, storage_path=str(target)))
        n += 1
    return n


async def drive_child(actx: AgentContext, child_id: uuid.UUID) -> dict | None:
    """Run (or continue) a child inline until it ends or needs the user. A question of the child pauses the parent through `ask_keyed`."""
    while True:
        await _check_cancel(actx.run_id)  # a cancelled pipeline stops between its steps
        async with cwdb.session_maker()() as db:
            child = await db.get(Run, child_id)
            status = child.status
            q_open = (await db.execute(select(RunQuestion).where(RunQuestion.run_id == child_id, RunQuestion.status == "open")
                                       .order_by(RunQuestion.seq.desc()).limit(1))).scalar_one_or_none()
        if status == "queued":
            await _drive(child_id, actx.enc_token, resume=False if not await _was_started(child_id) else True)
            continue
        if status == "awaiting_input" and q_open is not None:
            # show the question on the parent; once it is answered, hand the answer to the child and go on
            answer = await actx.ask_keyed(f"child:{child_id}:{q_open.seq}", q_open.question, q_open.options or [], q_open.allow_free_text)
            async with cwdb.session_maker()() as db:
                q = await db.get(RunQuestion, q_open.id)
                q.status, q.answer, q.answer_value, q.answered_at = "answered", answer, answer, datetime.now(timezone.utc)
                (await db.get(Run, child_id)).status = "queued"
                await db.commit()
            continue
        if status in ("completed", "awaiting_approval"):
            async with cwdb.session_maker()() as db:
                return (await db.get(Run, child_id)).output
        async with cwdb.session_maker()() as db:
            child = await db.get(Run, child_id)
            raise ChildError(child.error_message or f"The step {child.status}")


async def _was_started(run_id: uuid.UUID) -> bool:
    async with cwdb.session_maker()() as db:
        return (await db.get(Run, run_id)).started_at is not None


async def execute(run_id: uuid.UUID, enc_token: bytes) -> None:
    """Run a queued run from the start."""
    await _drive(run_id, enc_token, resume=False)


async def resume(run_id: uuid.UUID, enc_token: bytes) -> None:
    """Continue a run that waited for the user's answer (D18): the saved input list plus the answer."""
    await _drive(run_id, enc_token, resume=True)


async def continue_(run_id: uuid.UUID, enc_token: bytes, message: str) -> None:
    """The user corrected a finished run in the chat (FR-AGT-12): the saved input list plus the correction gives a new output version."""
    await _drive(run_id, enc_token, resume=True, correction=message)


async def _prepare(run_id: uuid.UUID, resume: bool, correction: str | None = None) -> dict | None:
    """Load the run, mark it running and take a snapshot of everything the loop needs. None when the run is not ours to start."""
    async with cwdb.session_maker()() as db:
        run = await db.get(Run, run_id)
        if run is None or run.status != "queued":
            return None
        agent, user = await db.get(Agent, run.agent_id), await db.get(User, run.user_id)
        defn = registry.get(agent.slug)
        if resume and not run.state and not (defn is not None and defn.code_driven):  # a model run needs its saved input list
            return None
        conn = await db.get(ModelConnection, agent.connection_id) if agent.connection_id else None
        files = list((await db.execute(select(RunFile).where(RunFile.run_id == run.id))).scalars())
        fields = dict(run.input_fields or {})
        can_approve = await authz.can(db, user, agent, "approve")
        values = await settings_svc.get_all(db)
        answer = None
        if resume:
            q = (await db.execute(select(RunQuestion).where(RunQuestion.run_id == run.id, RunQuestion.status == "answered")
                                  .order_by(RunQuestion.seq.desc()).limit(1))).scalar_one_or_none()
            answer = {"question": q.question, "answer": q.answer} if q else None
        state = run.state if resume else None
        old_proposals = [pid for pid in (await db.execute(select(ProposedAction.id).where(ProposedAction.run_id == run.id, ProposedAction.status == "pending"))).scalars()] if correction else []
        step_seq = (await db.execute(select(func.max(RunStep.seq)).where(RunStep.run_id == run.id))).scalar_one() or 0  # a resumed run goes on counting
        run.status = "running"
        run.started_at = run.started_at or datetime.now(timezone.utc)
        run.prompt_version, run.code_version, run.connection_id, run.model_id = agent.prompt_version, agent.code_version, agent.connection_id, agent.model_id
        await db.commit()
        return dict(correction=correction, old_proposals=old_proposals, step_seq=step_seq, defn=defn, conn=conn, files=files, fields=fields, can_approve=can_approve, values=values, state=state, answer=answer,
                    agent_id=agent.id, department_id=agent.department_id, user_id=user.id, language=user.language, cap=agent.run_cost_cap_usd,
                    timeout=defn.budget_s(agent.timeout_s, agent.max_turns) if defn is not None else agent.timeout_s * agent.max_turns, max_turns=agent.max_turns, model_id=agent.model_id,
                    temperature=agent.temperature, max_tokens=agent.max_output_tokens, agent_timeout=agent.timeout_s)


async def _run_model_loop(run_id: uuid.UUID, enc_token: bytes, p: dict, actx: AgentContext):
    """Everything from the ERP session to the validated output. Returns the SDK result (a paused run has a pending question on `actx`)."""
    defn, conn = p["defn"], p["conn"]
    if defn is None or conn is None or not p["model_id"]:
        raise RuntimeError("agent is not configured")
    values = p["values"]
    session = await sessions.get(decrypt(enc_token), int(values["session.idle_hours"]) * 3600)
    if session is None:
        raise ErpError("SessionExpired", "Your ERP session expired", 401)
    actx.erp = ErpGateway(session.sid, Caller.AGENT_TOOL, read_methods=defn.erp_read_methods, write_methods=defn.erp_write_methods)
    actx.enc_token = enc_token

    parts: list[dict] = []
    actx.fields = dict(p["fields"])
    actx.files = [(Path(f.storage_path), Path(f.storage_path).suffix[1:], f.filename or "document") for f in p["files"]]
    if not defn.code_driven and defn.reads_files:  # a code-driven agent reads the file itself, so nothing is flattened for a model
        async with actx.step("file_read", "Reading the uploaded file"):
            for f in p["files"]:
                prepared = await asyncio.to_thread(intake.prepare, Path(f.storage_path), Path(f.storage_path).suffix[1:], int(values["upload.max_pages"]))
                actx.prepared.append(prepared)
                parts.extend(intake.to_content(prepared, f.filename or "document"))
                f.pages = prepared.pages
        maker = cwdb.session_maker()
        async with maker() as db:
            for f in p["files"]:
                await db.merge(f)
            await db.commit()

    if defn.code_driven:  # no model loop: the agent's own code reads the file and may ask questions (a question replays the run)
        token = None
        if getattr(defn, "uses_model", False):  # some steps call the model: same context, caps and gateway as a model run
            actx.conn = conn
            actx.model = build_model(conn, p["model_id"], p["agent_timeout"])
            actx.model_settings = ModelSettings(temperature=float(p["temperature"]) if p["temperature"] is not None else None, max_tokens=p["max_tokens"])
            token = llm_context.set_context(CallContext(run_id=run_id, agent_id=p["agent_id"], user_id=p["user_id"], department_id=p["department_id"],
                                                        connection_id=conn.id, run_cost_cap_usd=p["cap"]))
        if isinstance(p["state"], dict):
            actx.memo = dict(p["state"])
        try:
            plan = defn.plan_steps(actx)
            await actx.plan_start(plan)  # the to-do list is shown before any work starts (FR-AGT-10); each item is also the running step
            try:
                async with (nullcontext() if plan else actx.step("other", defn.step_label(actx) if hasattr(defn, "step_label") else "Reading the BOQ")):
                    try:
                        actx.output = await asyncio.wait_for(defn.run_code(actx), p["timeout"])
                    except RunPaused:  # waiting for the user is not a failure: the step ends normally and the run resumes later
                        await actx.stage_close()
            except BaseException:
                await actx.stage_close(ok=False)
                raise
        finally:
            if token is not None:
                llm_context.reset_context(token)
        if actx.output is not None:  # a paused or failed run keeps its list as it stands
            await actx.plan_finish()
        return None
    model = build_model(conn, p["model_id"], p["agent_timeout"])
    can_ask = bool(getattr(defn, "can_ask", False))
    sdk_agent = SdkAgent(
        name=defn.slug, instructions=defn.full_instructions(actx), model=model, output_type=defn.output_schema,
        tools=[update_plan, *([ask_user] if can_ask else []), *defn.read_tools, *(defn.write_tools if p["can_approve"] else [])],
        model_settings=ModelSettings(temperature=float(p["temperature"]) if p["temperature"] is not None else None, max_tokens=p["max_tokens"]),
        **({"tool_use_behavior": {"stop_at_tool_names": ["ask_user"]}} if can_ask else {}),
    )
    call_ctx = CallContext(run_id=run_id, agent_id=p["agent_id"], user_id=p["user_id"], department_id=p["department_id"],
                           connection_id=conn.id, run_cost_cap_usd=p["cap"])
    token = llm_context.set_context(call_ctx)
    try:
        if p["state"] is not None:  # resuming: the saved input list (it already holds the files) plus the user's answer
            a = p["answer"] or {"question": "", "answer": ""}
            turn = (f'Correction from the user. Fix your last answer and answer again in the required format: {p["correction"]}' if p["correction"]
                    else f'My answer to your question "{a["question"]}": {a["answer"]}')
            messages = list(p["state"]) + [{"role": "user", "content": turn}]
        else:
            messages = defn.user_message(p["fields"], parts)
        try:
            result = await asyncio.wait_for(Runner.run(sdk_agent, messages, context=actx, max_turns=p["max_turns"], hooks=Hooks()), p["timeout"])
        except (ModelBehaviorError, ValidationError):  # one repair retry (doc 03 C11)
            messages = messages + [{"role": "user", "content": "Your last answer did not match the required format. Answer again in exactly that format."}]
            result = await asyncio.wait_for(Runner.run(sdk_agent, messages, context=actx, max_turns=p["max_turns"], hooks=Hooks()), p["timeout"])
    finally:
        llm_context.reset_context(token)
    if actx.pending_question is not None:  # stopped at ask_user: the output is not an answer yet
        return result
    async with actx.step("evidence_check", "Checking the evidence"):
        actx.output = defn.postprocess(result.final_output.model_dump(), actx.prepared)
    await actx.plan_fallback()
    return result


async def _finish(run_id: uuid.UUID, actx: AgentContext, result, status: str, err_type, err_msg, t0: float, p: dict | None = None) -> None:
    maker = cwdb.session_maker()
    async with maker() as db:
        run = await db.get(Run, run_id)
        elapsed = int((time.monotonic() - t0) * 1000)
        if status == "completed" and actx.pending_question is not None:
            # waiting for the user: a model run saves its input list so it can continue; a code-driven run replays from the answers
            run.status, run.state = "awaiting_input", (result.to_input_list() if result is not None else (actx.memo or None))
            run.latency_ms = (run.latency_ms or 0) + elapsed
            await db.commit()
            await run_events.publish(run_id, "run.waiting")
            return
        if status == "completed":
            version = await versions.add(db, run, actx.output, "correction" if p and p["correction"] else "first")
            if p and p["old_proposals"]:  # the new output replaces the old one: its open proposals are withdrawn (D19)
                await versions.supersede(db, p["old_proposals"])
            await versions.mark_message(db, run.id, version)
            await db.flush()
            pending = (await db.execute(select(func.count()).select_from(ProposedAction)
                                        .where(ProposedAction.run_id == run_id, ProposedAction.status == "pending"))).scalar_one()
            status = "awaiting_approval" if pending else "completed"
            run.output = actx.output
            run.summary = (actx.output or {}).get("answer", "")[:300]
            keep = result is not None and p is not None and getattr(p["defn"], "can_correct", False)
            run.state = result.to_input_list() if keep else None  # kept (payload, purged later) so a correction can continue the run
        run.status, run.error_type, run.error_message = status, err_type, err_msg
        run.finished_at, run.latency_ms = datetime.now(timezone.utc), (run.latency_ms or 0) + elapsed
        if status == "blocked":
            audit.record(db, "budget_block", run.user_id, "run", run_id, after={"reason": err_msg})
        await db.commit()
    await run_events.publish(run_id, "run.finished")


async def _drive(run_id: uuid.UUID, enc_token: bytes, resume: bool, correction: str | None = None) -> None:
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(run_id=str(run_id))
    p = await _prepare(run_id, resume, correction)
    if p is None:
        return
    await run_events.publish(run_id, "run.started")
    actx = AgentContext(run_id=run_id, agent_id=p["agent_id"], user_id=p["user_id"], department_id=p["department_id"],
                        language=p["language"], can_approve=p["can_approve"], erp=None, seq=p["step_seq"])
    t0, status, err_type, err_msg, result = time.monotonic(), "completed", None, None, None
    try:
        result = await _run_model_loop(run_id, enc_token, p, actx)
    except BaseException as e:  # noqa: BLE001 - every failure ends in a plain message
        if isinstance(e, (KeyboardInterrupt, SystemExit)):
            raise
        status, err_type, err_msg = explain(e)
        if err_type == "internal":
            log.exception("run %s failed", run_id)
        else:
            log.info("run %s ended: %s", run_id, err_type)
    await _finish(run_id, actx, result, status, err_type, err_msg, t0, p)
