import base64
import os

# Tests use their own database and Redis db, never the dev data.
os.environ["CW_SECRET_KEY"] = base64.b64encode(b"k" * 32).decode()
os.environ["CW_DATABASE_URL"] = "postgresql+asyncpg://cw@127.0.0.1:5440/cw_test"
os.environ["CW_REDIS_URL"] = "redis://127.0.0.1:6390/1"
os.environ["CW_BOOTSTRAP_ERP_URL"] = "http://erp.test"
os.environ["CW_BOOTSTRAP_ERP_HOST"] = "site1.local"
os.environ["CW_OPENROUTER_API_KEY"] = ""  # never read the dev key in tests

import asyncpg  # noqa: E402
import httpx  # noqa: E402
import pytest_asyncio  # noqa: E402

from app.core import db as cwdb  # noqa: E402
from app.core import redis as cwredis  # noqa: E402
from app.erp import gateway  # noqa: E402
from app.models import Base  # noqa: E402


@pytest_asyncio.fixture
async def env():
    """Fresh schema + empty Redis for every test that asks for it."""
    conn = await asyncpg.connect("postgresql://cw@127.0.0.1:5440/postgres")
    if not await conn.fetchval("select 1 from pg_database where datname='cw_test'"):
        await conn.execute("create database cw_test")
    await conn.close()
    tc = await asyncpg.connect("postgresql://cw@127.0.0.1:5440/cw_test")
    await tc.execute("create extension if not exists vector")  # the Inventory's embeddings (pgvector)
    await tc.close()
    async with cwdb.engine().begin() as c:
        await c.run_sync(Base.metadata.drop_all)
        await c.run_sync(Base.metadata.create_all)
    await cwredis.redis().flushdb()
    gateway.set_target(None)
    yield
    await gateway.close()
    await cwredis.close()
    await cwdb.dispose()


@pytest_asyncio.fixture
async def client(env):
    from app.main import app
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://cw.test") as c:
        yield c


@pytest_asyncio.fixture
async def dbs(env):
    async with cwdb.session_maker()() as s:
        yield s
