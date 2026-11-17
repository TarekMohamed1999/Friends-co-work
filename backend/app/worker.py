"""arq worker. Run engine and crons are added in later components; the heartbeat is here now."""

import time
import uuid

from arq import cron
from arq.connections import RedisSettings

from app.core.config import get_config
from app.core.db import dispose
from app.core.redis import redis


async def execute_run(ctx, run_id: str, enc_token: bytes):
    from app.services import runs
    await runs.execute(uuid.UUID(run_id), enc_token)


async def startup(ctx):
    from app.core import logging as cwlog
    cwlog.setup()


async def resume_run(ctx, run_id: str, enc_token: bytes):
    from app.services import runs
    await runs.resume(uuid.UUID(run_id), enc_token)


async def continue_run(ctx, run_id: str, enc_token: bytes, message: str):
    from app.services import runs
    await runs.continue_(uuid.UUID(run_id), enc_token, message)


async def shutdown(ctx):
    await dispose()


async def heartbeat(ctx):
    await redis().set("worker:heartbeat", str(time.time()), ex=60)


async def reap_runs(ctx):
    from app.services import maintenance
    await maintenance.reap_stuck_runs()
    await maintenance.expire_open_questions()


async def expire_proposals(ctx):
    from app.core import db as cwdb
    from app.services import proposals
    async with cwdb.session_maker()() as db:
        await proposals.expire_due(db)


async def purge_old_data(ctx):
    from app.core import db as cwdb
    from app.services import retention
    async with cwdb.session_maker()() as db:
        await retention.purge(db)


class WorkerSettings:
    functions = [execute_run, resume_run, continue_run]
    on_startup = startup
    on_shutdown = shutdown
    job_timeout = 3600
    max_tries = 1  # a failed run is shown to the user; it is not silently run again
    cron_jobs = [cron(heartbeat, second={0, 15, 30, 45}, run_at_startup=True),
                 cron(reap_runs, minute=set(range(0, 60, 5)), second=10, run_at_startup=True),
                 cron(expire_proposals, minute={7}, run_at_startup=True),
                 cron(purge_old_data, hour={2}, minute={0})]
    redis_settings = RedisSettings.from_dsn(get_config().redis_url)
