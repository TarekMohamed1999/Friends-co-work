"""Housekeeping jobs run by the worker's cron: stuck runs (day 4). Proposal expiry and the retention purge are added with C13/C15."""

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core import db as cwdb
from app.models import Agent, Run
from app.services import audit, run_events

log = logging.getLogger("cw.maintenance")
REAP_MARGIN_S = 600  # a run may use its whole time budget (timeout x turns) plus this, then it is considered orphaned


async def reap_stuck_runs(now: datetime | None = None) -> list:
    """A worker restart leaves its run `running` forever. Fail any run that has outlived its time budget."""
    now = now or datetime.now(timezone.utc)
    reaped = []
    async with cwdb.session_maker()() as db:
        rows = (await db.execute(select(Run, Agent).join(Agent, Agent.id == Run.agent_id).where(Run.status == "running"))).all()
        for run, agent in rows:
            limit = timedelta(seconds=agent.timeout_s * agent.max_turns + REAP_MARGIN_S)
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
