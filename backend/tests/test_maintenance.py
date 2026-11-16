from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models import AuditEvent, Run
from app.services import maintenance
from tests.helpers import make_run_fixture


async def test_reaper_fails_only_runs_past_their_time_budget(dbs):
    _, _, a, _, r, _ = await make_run_fixture(dbs)
    budget = a.timeout_s * a.max_turns + maintenance.REAP_MARGIN_S
    now = datetime.now(timezone.utc)
    r.status, r.started_at = "running", now - timedelta(seconds=budget + 60)
    fresh = Run(agent_id=a.id, department_id=a.department_id, user_id=r.user_id, status="running", started_at=now - timedelta(seconds=30))
    dbs.add(fresh)
    await dbs.commit()
    old_id, fresh_id = r.id, fresh.id

    assert await maintenance.reap_stuck_runs(now) == [old_id]

    dbs.expire_all()
    assert (await dbs.get(Run, old_id)).status == "failed"
    assert (await dbs.get(Run, old_id)).error_type == "orphaned"
    assert (await dbs.get(Run, fresh_id)).status == "running"
    events = (await dbs.execute(select(AuditEvent).where(AuditEvent.event == "run_reaped"))).scalars().all()
    assert len(events) == 1
