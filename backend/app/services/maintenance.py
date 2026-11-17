"""Housekeeping jobs run by the worker's cron: stuck runs (day 4). Proposal expiry and the retention purge are added with C13/C15."""

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.agents import registry
from app.core import db as cwdb
from app.models import Agent, Run, RunQuestion
from app.services import audit, run_events
from app.services import settings as settings_svc

log = logging.getLogger("cw.maintenance")
REAP_MARGIN_S = 600  # a run may use its whole time budget (timeout x turns) plus this, then it is considered orphaned


async def reap_stuck_runs(now: datetime | None = None) -> list:
    """A worker restart leaves its run `running` forever. Fail any run that has outlived its time budget."""
    now = now or datetime.now(timezone.utc)
    reaped = []
    async with cwdb.session_maker()() as db:
        rows = (await db.execute(select(Run, Agent).join(Agent, Agent.id == Run.agent_id).where(Run.status == "running"))).all()
        for run, agent in rows:
            defn = registry.get(agent.slug)
            limit = timedelta(seconds=(defn.budget_s(agent.timeout_s, agent.max_turns) if defn is not None else agent.timeout_s * agent.max_turns) + REAP_MARGIN_S)
            if run.started_at is None or now - run.started_at <= limit:
                continue
            run.status, run.error_type = "failed", "orphaned"
            run.error_message = "The run was interrupted (the system restarted or the worker stopped). Run the agent again"
            run.finished_at = now
            audit.record(db, "run_reaped", None, "run", run.id, after={"agent": agent.slug})
            reaped.append(run.id)
        await db.commit()
    for run_id in reaped:
        await run_events.publish(run_id, "run.finished")
    if reaped:
        log.warning("reaped %d orphaned runs", len(reaped))
    return reaped


async def expire_open_questions(now: datetime | None = None) -> list:
    """A run waiting for an answer past its question's expiry fails with a plain message (M-16, `question.expiry_hours`)."""
    now = now or datetime.now(timezone.utc)
    expired = []
    async with cwdb.session_maker()() as db:
        hours = int(await settings_svc.get(db, "question.expiry_hours"))
        rows = (await db.execute(select(RunQuestion, Run).join(Run, Run.id == RunQuestion.run_id)
                                 .where(RunQuestion.status == "open", RunQuestion.expires_at <= now))).all()
        for q, run in rows:
            q.status = "expired"
            if run.status == "awaiting_input":
                run.status, run.error_type = "failed", "question_expired"
                run.error_message = f"No answer within {hours} hours. Run the agent again"
                run.finished_at, run.state = now, None
                audit.record(db, "question_expired", None, "run", run.id, after={"seq": q.seq})
                expired.append(run.id)
        await db.commit()
    for run_id in expired:
        await run_events.publish(run_id, "run.finished")
    if expired:
        log.info("expired %d unanswered questions", len(expired))
    return expired
