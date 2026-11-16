"""Creating and executing runs (doc 03 C11). `execute` is what the arq worker calls."""

import asyncio
import logging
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
from app.agents.context import AgentContext
from app.agents.tools import update_plan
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
from app.models import Agent, ModelConnection, ProposedAction, Run, RunFile, User
from app.services import audit, authz, intake, run_events, sessions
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


async def execute(run_id: uuid.UUID, enc_token: bytes) -> None:
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(run_id=str(run_id))
    maker = cwdb.session_maker()
    async with maker() as db:
        run = await db.get(Run, run_id)
        if run is None or run.status != "queued":
            return
        agent, user = await db.get(Agent, run.agent_id), await db.get(User, run.user_id)
        defn = registry.get(agent.slug)
        conn = await db.get(ModelConnection, agent.connection_id) if agent.connection_id else None
        files = list((await db.execute(select(RunFile).where(RunFile.run_id == run.id))).scalars())
        fields = dict(run.input_fields or {})
        can_approve = await authz.can(db, user, agent, "approve")
        values = await settings_svc.get_all(db)
        run.status, run.started_at = "running", datetime.now(timezone.utc)
        run.prompt_version, run.code_version, run.connection_id, run.model_id = agent.prompt_version, agent.code_version, agent.connection_id, agent.model_id
        await db.commit()
        snap = dict(agent_id=agent.id, department_id=agent.department_id, user_id=user.id, language=user.language, cap=agent.run_cost_cap_usd,
                    timeout=agent.timeout_s * agent.max_turns, max_turns=agent.max_turns, model_id=agent.model_id,
                    temperature=agent.temperature, max_tokens=agent.max_output_tokens, agent_timeout=agent.timeout_s)
    await run_events.publish(run_id, "run.started")

    actx = AgentContext(run_id=run_id, agent_id=snap["agent_id"], user_id=snap["user_id"], department_id=snap["department_id"],
                        language=snap["language"], can_approve=can_approve, erp=None)
    t0, status, err_type, err_msg = time.monotonic(), "completed", None, None
    output: dict | None = None
    try:
        if defn is None or conn is None or not snap["model_id"]:
            raise RuntimeError("agent is not configured")
        session = await sessions.get(decrypt(enc_token), int(values["session.idle_hours"]) * 3600)
        if session is None:
            raise ErpError("SessionExpired", "Your ERP session expired", 401)
        actx.erp = ErpGateway(session.sid, Caller.AGENT_TOOL, read_methods=defn.erp_read_methods, write_methods=defn.erp_write_methods)

        parts: list[dict] = []
        async with actx.step("file_read", "Reading the uploaded file"):
            for f in files:
                prepared = await asyncio.to_thread(intake.prepare, Path(f.storage_path), Path(f.storage_path).suffix[1:], int(values["upload.max_pages"]))
                actx.prepared.append(prepared)
                parts.extend(intake.to_content(prepared, f.filename or "document"))
                f.pages = prepared.pages
        async with maker() as db:
            for f in files:
                await db.merge(f)
            await db.commit()

        model = build_model(conn, snap["model_id"], snap["agent_timeout"])
        sdk_agent = SdkAgent(
            name=defn.slug, instructions=defn.full_instructions(actx), model=model, output_type=defn.output_schema,
            tools=[update_plan, *defn.read_tools, *(defn.write_tools if can_approve else [])],
            model_settings=ModelSettings(temperature=float(snap["temperature"]) if snap["temperature"] is not None else None,
                                         max_tokens=snap["max_tokens"]),
        )
        call_ctx = CallContext(run_id=run_id, agent_id=snap["agent_id"], user_id=snap["user_id"], department_id=snap["department_id"],
                               connection_id=conn.id, run_cost_cap_usd=snap["cap"])
        token = llm_context.set_context(call_ctx)
        try:
            messages = defn.user_message(fields, parts)
            try:
                result = await asyncio.wait_for(Runner.run(sdk_agent, messages, context=actx, max_turns=snap["max_turns"], hooks=Hooks()), snap["timeout"])
            except (ModelBehaviorError, ValidationError):  # one repair retry (doc 03 C11)
                messages = messages + [{"role": "user", "content": "Your last answer did not match the required format. Answer again in exactly that format."}]
                result = await asyncio.wait_for(Runner.run(sdk_agent, messages, context=actx, max_turns=snap["max_turns"], hooks=Hooks()), snap["timeout"])
        finally:
            llm_context.reset_context(token)
        async with actx.step("evidence_check", "Checking the evidence"):
            output = defn.postprocess(result.final_output.model_dump(), actx.prepared)
    except BaseException as e:  # noqa: BLE001 - every failure ends in a plain message
        if isinstance(e, (KeyboardInterrupt, SystemExit)):
            raise
        status, err_type, err_msg = explain(e)
        if err_type == "internal":
            log.exception("run %s failed", run_id)
        else:
            log.info("run %s ended: %s", run_id, err_type)

    async with maker() as db:
        run = await db.get(Run, run_id)
        if status == "completed":
            pending = (await db.execute(select(func.count()).select_from(ProposedAction)
                                        .where(ProposedAction.run_id == run_id, ProposedAction.status == "pending"))).scalar_one()
            status = "awaiting_approval" if pending else "completed"
            run.output = output
            run.summary = (output or {}).get("answer", "")[:300]
        run.status, run.error_type, run.error_message = status, err_type, err_msg
        run.finished_at, run.latency_ms = datetime.now(timezone.utc), int((time.monotonic() - t0) * 1000)
        if status == "blocked":
            audit.record(db, "budget_block", run.user_id, "run", run_id, after={"reason": err_msg})
        await db.commit()
    await run_events.publish(run_id, "run.finished")
