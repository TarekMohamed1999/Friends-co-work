"""What an agent's tools and the run engine share while one run is in progress."""

import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select, update

from app.core import db as cwdb
from app.erp.gateway import ErpGateway
from app.models import ProposedAction, Run, RunMessage, RunPlanItem, RunQuestion, RunStep, ToolCall
from app.services import audit, run_events
from app.services import settings as settings_svc


def _now():
    return datetime.now(timezone.utc)


class RunPaused(Exception):
    """A code-driven agent asked a question; the engine saves the pause and the run continues (replays) after the answer."""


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
    stage_seq: int | None = None  # the running step that shows the to-do item being worked on
    prepared: list = field(default_factory=list)  # PreparedInput list, kept for the evidence check
    pending_question: int | None = None  # seq of the question this turn stopped at (D18)
    fields: dict = field(default_factory=dict)  # the form values of the run
    files: list = field(default_factory=list)  # (path, kind, filename) of the uploaded files, for code-driven agents
    output: dict | None = None  # the validated, post-processed output of this turn
    memo: dict = field(default_factory=dict)  # code-driven agents: results kept across a question, so a replay does not pay for them again
    model: object | None = None  # the SDK model of the agent (code-driven agents that call it with run_json)
    model_settings: object | None = None
    conn: object | None = None  # the agent's model connection (for embeddings)
    max_turns: int = 3
    enc_token: bytes | None = None  # the user's encrypted ERP session, passed on to child runs

    # ---- code-driven agents: memo and model ---------------------------------
    def recall(self, key: str):
        return self.memo.get(key)

    def remember(self, key: str, value) -> None:
        self.memo[key] = value

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Embeddings of the texts with the Inventory's embedding model, through the gateway, in batches (cost and audit belong to this run)."""
        from app.llm import client
        if self.conn is None:
            raise RuntimeError("this agent has no model connection")
        async with cwdb.session_maker()() as db:
            model = await settings_svc.get(db, "inventory.embedding_model")
        out: list[list[float]] = []
        for i in range(0, len(texts), 64):
            out.extend(await client.embed(self.conn, model, texts[i:i + 64]))
        return out

    async def run_json(self, instructions: str, text: "str | list[dict]", schema, extra_body: dict | None = None, temperature: float | None = None):
        """One model call with a structured answer, for a step of a code-driven agent. Goes through the same gateway, caps and audit as any call.
        `text` is a string, or a list of content parts (text and image_url) for pages read by a vision model."""
        from agents import Agent as SdkAgent
        from agents import Runner
        if self.model is None:
            raise RuntimeError("this agent has no model")
        settings = self.model_settings
        if extra_body:  # e.g. the web-search plugin of the provider; the gateway still adds zero retention to the body
            from agents import ModelSettings
            settings = settings.resolve(ModelSettings(extra_body=extra_body)) if settings else ModelSettings(extra_body=extra_body)
        if temperature is not None:  # e.g. 0 for a step whose answer must be the same on every run (T2's breakdown)
            from agents import ModelSettings
            settings = settings.resolve(ModelSettings(temperature=temperature)) if settings else ModelSettings(temperature=temperature)
        sdk = SdkAgent(name="step", instructions=instructions, model=self.model, output_type=schema, model_settings=settings)
        res = await Runner.run(sdk, [{"role": "user", "content": text}], context=self, max_turns=self.max_turns)
        return res.final_output

    async def run_child(self, slug: str, fields: dict, key: str | None = None, share_files: bool = False) -> dict | None:
        """Run another agent as a child run of this one and return its output (None when it ended without one). The child has its own cost,
        audit and proposals. If it asks the user a question the question is shown on this run too; the answer goes back to the child when this
        run replays. The child's id is kept in the memo, so a replay never starts it twice."""
        from app.services import runs  # runs imports this module
        key = key or f"child:{slug}"
        children = self.memo.setdefault("children", {})
        child_id = children.get(key)
        if child_id is None:
            child_id = str(await runs.create_child(self.run_id, slug, fields, share_files))
            children[key] = child_id
        return await runs.drive_child(self, uuid.UUID(child_id))
    async def ensure_child(self, slug: str, fields: dict, key: str, share_files: bool = False) -> str:
        """Create the child run if it is not there yet and return its id (so the page can show it while it works); `run_child` with the same key then drives it."""
        from app.services import runs
        children = self.memo.setdefault("children", {})
        if key not in children:
            children[key] = str(await runs.create_child(self.run_id, slug, fields, share_files))
        return children[key]

    async def publish_partial(self, output: dict) -> None:
        """Show what is done so far while the run is still going (live progress, one item after another). The result is replaced by the final output when the run ends;
        until then the page shows it read-only, and the server refuses edits of an unfinished run."""
        async with cwdb.session_maker()() as db:
            run = await db.get(Run, self.run_id)
            run.output = output
            await db.commit()
        await run_events.publish(self.run_id, "output.partial")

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

    async def ask(self, question: str, options: list[dict], allow_free_text: bool, key: str | None = None) -> bool:
        """Store a question for the user and mark this turn as waiting (FR-AGT-11). False if a question is already pending this turn."""
        if self.pending_question is not None:
            return False
        async with cwdb.session_maker()() as db:
            hours = int(await settings_svc.get(db, "question.expiry_hours"))
            last = (await db.execute(select(func.max(RunQuestion.seq)).where(RunQuestion.run_id == self.run_id))).scalar_one()
            seq = (last or 0) + 1
            db.add(RunQuestion(run_id=self.run_id, seq=seq, key=key, question=question, options=options, allow_free_text=allow_free_text,
                               status="open", expires_at=_now() + timedelta(hours=hours)))
            db.add(RunMessage(run_id=self.run_id, role="agent", kind="question", content=question))
            audit.record(db, "question_asked", self.user_id, "run", self.run_id, after={"seq": seq})
            await db.commit()
        self.pending_question = seq
        await run_events.publish(self.run_id, "question.asked")
        return True

    async def ask_keyed(self, key: str, question: str, options: list[dict], allow_free_text: bool = True) -> str:
        """For code-driven agents: the user's answer to the question with this key. A new question pauses the run (RunPaused); when the
        run replays after the answer, the same key returns the stored answer. Returns the chosen option's value, or the free text."""
        async with cwdb.session_maker()() as db:
            q = (await db.execute(select(RunQuestion).where(RunQuestion.run_id == self.run_id, RunQuestion.key == key)
                                  .order_by(RunQuestion.seq.desc()).limit(1))).scalar_one_or_none()
            if q is not None and q.status == "answered":
                return q.answer_value or q.answer or ""
        if q is None or q.status != "open":
            if not await self.ask(question.strip()[:500], options, allow_free_text, key=key):
                raise RunPaused()
        else:
            self.pending_question = q.seq
        raise RunPaused()

    async def replace_plan(self, items: list[dict]) -> None:
        async with cwdb.session_maker()() as db:
            await db.execute(delete(RunPlanItem).where(RunPlanItem.run_id == self.run_id))
            db.add_all(RunPlanItem(run_id=self.run_id, seq=i, title=it["title"][:500], state=it["state"], note=(it.get("note") or None))
                       for i, it in enumerate(items, start=1))
            await db.commit()
        await run_events.publish(self.run_id, "plan.updated")

    # ---- the platform-owned to-do list for code-driven agents (FR-AGT-10) ------------
    async def _open_stage(self, title: str) -> None:
        """The to-do item being worked on is also the run's running step, so the progress strip names the stage, not just "working"."""
        await self.stage_close()
        self.stage_seq = await self.start_step("other", title)

    async def stage_close(self, ok: bool = True) -> None:
        if self.stage_seq is not None:
            seq, self.stage_seq = self.stage_seq, None
            await self.finish_step(seq, ok=ok)

    async def plan_start(self, titles: list[str]) -> None:
        """Seed the list (first item doing). A replay after a question finds the list and keeps it, so finished items never go back."""
        if not titles:
            return
        async with cwdb.session_maker()() as db:
            have = (await db.execute(select(RunPlanItem.seq).where(RunPlanItem.run_id == self.run_id).limit(1))).first()
        if have is None:
            await self.replace_plan([{"title": t, "state": "doing" if i == 0 else "todo", "note": None} for i, t in enumerate(titles)])
        async with cwdb.session_maker()() as db:  # a replay after an answer opens the stage the run was at
            rows = (await db.execute(select(RunPlanItem).where(RunPlanItem.run_id == self.run_id).order_by(RunPlanItem.seq))).scalars().all()
        cur = next((r for r in rows if r.state in ("todo", "doing")), None)
        if cur is not None:
            await self._open_stage(cur.title)

    async def plan_to(self, index: int) -> None:
        """Item `index` (0-based) is now being done and every item before it is done. Moves forward only, so a replay is harmless."""
        async with cwdb.session_maker()() as db:
            rows = (await db.execute(select(RunPlanItem).where(RunPlanItem.run_id == self.run_id).order_by(RunPlanItem.seq))).scalars().all()
            current = next((i for i, r in enumerate(rows) if r.state in ("todo", "doing")), len(rows))
            if not rows or index <= current or index >= len(rows):
                return
            for i, r in enumerate(rows):
                if i < index and r.state in ("todo", "doing"):
                    r.state = "done"
                elif i == index:
                    r.state = "doing"
            title = rows[index].title
            await db.commit()
        await run_events.publish(self.run_id, "plan.updated")
        await self._open_stage(title)

    async def plan_fallback(self) -> None:
        """A model run ends: if the model never wrote a to-do list, build one from the steps it took, so the page is never empty; else close it."""
        async with cwdb.session_maker()() as db:
            have = (await db.execute(select(RunPlanItem.seq).where(RunPlanItem.run_id == self.run_id).limit(1))).first()
            steps = (await db.execute(select(RunStep.label).where(RunStep.run_id == self.run_id).order_by(RunStep.seq))).scalars().all()
        if have is None and steps:
            await self.replace_plan([{"title": s, "state": "done", "note": None} for s in steps][:30])
        else:
            await self.plan_finish()

    async def plan_finish(self) -> None:
        """The run produced its output: every open item is done."""
        async with cwdb.session_maker()() as db:
            res = await db.execute(update(RunPlanItem).where(RunPlanItem.run_id == self.run_id, RunPlanItem.state.in_(("todo", "doing"))).values(state="done"))
            await db.commit()
        await self.stage_close()
        if res.rowcount:
            await run_events.publish(self.run_id, "plan.updated")
