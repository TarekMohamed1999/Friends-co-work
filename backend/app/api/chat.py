"""The department chat (FR-ORC-01, doc 03 C12, M-64): a message starts one run of the department's orchestrator agent, which routes to the agents the user may run.
The reply is read from that run's output, so nothing is stored twice; the runs the chat started are shown as links under the reply."""

import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.departments.tender.chat import MAX_HISTORY, _runnable_agents, agents_overview, runs_overview
from app.api.deps import current_user, department_or_404, err
from app.core import queue
from app.core.config import get_config
from app.core.db import get_db
from app.core.security import encrypt
from app.models import Agent, Conversation, Message, Run, User
from app.services import audit, authz, intake, run_events, runs

router = APIRouter(prefix="/api/v1")
MAX_TEXT = 4000


async def _orchestrator(db: AsyncSession, dept_id) -> Agent | None:
    return (await db.execute(select(Agent).where(Agent.department_id == dept_id, Agent.kind == "orchestrator"))).scalars().first()


async def _thread(db: AsyncSession, conv: Conversation) -> list[dict]:
    """The conversation in order: each user message, the reply taken from its chat run, and the agent runs the chat started during that turn."""
    msgs = (await db.execute(select(Message).where(Message.conversation_id == conv.id).order_by(Message.created_at))).scalars().all()
    started = (await db.execute(select(Run, Agent.slug, Agent.name_en, Agent.name_ar).join(Agent, Agent.id == Run.agent_id)
                                .where(Run.conversation_id == conv.id, Agent.kind == "agent").order_by(Run.created_at))).all()
    out = []
    for i, m in enumerate(msgs):
        end = msgs[i + 1].created_at if i + 1 < len(msgs) else None
        chat_run = await db.get(Run, m.run_id) if m.run_id else None
        reply = (chat_run.output or {}).get("answer") if chat_run else None
        out.append({"id": str(m.id), "role": "user", "content": m.content, "at": run_events.iso(m.created_at)})
        links = [{"run_id": str(r.id), "agent": slug, "name_en": ne, "name_ar": na, "status": r.status} for r, slug, ne, na in started
                 if r.created_at >= m.created_at and (end is None or r.created_at < end)]
        status = chat_run.status if chat_run else "completed"
        out.append({"id": f"{m.id}:reply", "role": "assistant", "content": reply, "run_id": str(m.run_id) if m.run_id else None, "status": status,
                    "error": chat_run.error_message if chat_run and status in ("failed", "blocked") else None, "runs": links})
    return out


@router.post("/departments/{slug}/chat", status_code=202)
async def send(slug: str, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    dept = await department_or_404(db, slug)
    if not await authz.is_member(db, user, dept):
        raise err(403, "PermissionError", "You do not have access to this department")
    form = await request.form()
    text = str(form.get("message") or "").strip()
    if not text:
        raise err(422, "ValidationError", "Write a message")
    if len(text) > MAX_TEXT:
        raise err(422, "ValidationError", "The message is too long")
    if not await _runnable_agents(db, user, dept.id):  # nothing to route to: no model call, no cost (doc 03 C12)
        raise err(409, "NoAgents", "There are no agents you can run in this department yet")
    orch = await _orchestrator(db, dept.id)
    if orch is None or not orch.is_enabled or orch.connection_id is None or not orch.model_id:
        raise err(409, "ChatNotReady", "The chat is not switched on yet. Ask the administrator")
    conv = None
    cid = str(form.get("conversation_id") or "").strip()
    if cid:
        try:
            conv = await db.get(Conversation, uuid.UUID(cid))
        except ValueError:
            conv = None
        if conv is None or conv.user_id != user.id or conv.department_id != dept.id:
            raise err(404, "NotFound", "Conversation not found")
    else:
        conv = Conversation(user_id=user.id, department_id=dept.id, title=text[:60])
        db.add(conv)
        await db.flush()
    history = [{"role": t["role"], "content": t["content"]} for t in await _thread(db, conv) if t.get("content")][-MAX_HISTORY:]
    upload = form.get("file")
    uploads = {"file": upload} if upload is not None and hasattr(upload, "read") and getattr(upload, "filename", "") else {}
    try:
        context = {"agents": await agents_overview(db, user, dept.id, user.language), "runs": await runs_overview(db, user.id, dept.id)}  # gathered by code, so routing never depends on the model choosing to call a tool
        run = await runs.create(db, user, orch, {"message": text, "history": history, "context": context}, uploads)
    except intake.IntakeError as e:
        raise err(e.status, e.type, e.message) from None
    run.conversation_id = conv.id
    db.add(Message(conversation_id=conv.id, role="user", content=text, run_id=run.id))
    audit.record(db, "chat_message", user.id, "conversation", conv.id, after={"department": slug, "with_file": bool(uploads)})
    token = request.cookies.get(get_config().session_cookie, "")
    await db.commit()
    await queue.enqueue("execute_run", str(run.id), encrypt(token))
    return {"conversation_id": str(conv.id), "run_id": str(run.id)}


@router.get("/conversations")
async def conversations(dept: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    d = await department_or_404(db, dept)
    rows = (await db.execute(select(Conversation).where(Conversation.user_id == user.id, Conversation.department_id == d.id)
                             .order_by(Conversation.created_at.desc()).limit(30))).scalars().all()
    return [{"id": str(c.id), "title": c.title, "at": run_events.iso(c.created_at)} for c in rows]


@router.get("/conversations/{conversation_id}")
async def conversation(conversation_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    try:
        conv = await db.get(Conversation, uuid.UUID(conversation_id))
    except ValueError:
        conv = None
    if conv is None or conv.user_id != user.id:
        raise err(404, "NotFound", "Conversation not found")
    return {"id": str(conv.id), "title": conv.title, "messages": await _thread(db, conv)}
