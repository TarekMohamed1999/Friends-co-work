import json
import pathlib
import re
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

from app.llm import context as llm_context
from app.llm.client import build_client
from app.llm.context import BudgetExceeded, NoCallContext
from app.llm.transport import ZdrNotAttested
from app.models import LlmCall, UsageDaily

from .helpers import make_run_fixture

REPLY = {"id": "gen-1", "provider": "Acme", "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "hi"}}],
         "usage": {"prompt_tokens": 10, "completion_tokens": 5, "cost": 0.0025}}


def mock_inner(seen: list, reply=REPLY):
    def handler(request: httpx.Request):
        seen.append(request)
        return httpx.Response(200, json=reply)
    return httpx.MockTransport(handler)


async def call(client, **extra):
    return await client.chat.completions.create(model="m/x", messages=[{"role": "user", "content": "hello"}], **extra)


async def test_zdr_flags_forced_and_call_recorded(dbs):
    _, _, _, conn, run, ctx = await make_run_fixture(dbs)
    seen = []
    client = build_client(conn, inner=mock_inner(seen))
    tok = llm_context.set_context(ctx)
    try:
        # the caller tries to switch zero retention off; the gateway overrides it
        await call(client, extra_body={"provider": {"zdr": False, "data_collection": "allow"}})
    finally:
        llm_context.reset_context(tok)
    sent = json.loads(seen[0].content)
    assert sent["provider"]["zdr"] is True and sent["provider"]["data_collection"] == "deny" and sent["usage"] == {"include": True}
    assert "authorization" in {k.lower() for k in seen[0].headers}
    row = (await dbs.execute(select(LlmCall))).scalar_one()
    assert row.zdr_enforced and row.cost_usd == Decimal("0.002500") and row.cost_source == "provider" and row.input_tokens == 10
    assert "sk-test" not in json.dumps(row.request_body)
    await dbs.refresh(run)
    assert run.cost_usd == Decimal("0.002500") and run.output_tokens == 5
    assert (await dbs.execute(select(UsageDaily))).scalar_one().calls == 1


async def test_call_without_context_is_refused(dbs):
    _, _, _, conn, _, _ = await make_run_fixture(dbs)
    client = build_client(conn, inner=mock_inner([]))
    with pytest.raises(NoCallContext):
        await call(client)


async def test_unattested_compatible_connection_refused(dbs):
    _, _, _, conn, _, ctx = await make_run_fixture(dbs, kind="openai_compatible", attested=False)
    client = build_client(conn, inner=mock_inner([]))
    tok = llm_context.set_context(ctx)
    try:
        with pytest.raises(ZdrNotAttested):
            await call(client)
    finally:
        llm_context.reset_context(tok)


async def test_run_cap_blocks_next_call(dbs):
    _, _, _, conn, _, ctx = await make_run_fixture(dbs)
    ctx.run_cost_cap_usd = Decimal("0.002")
    seen = []
    client = build_client(conn, inner=mock_inner(seen))
    tok = llm_context.set_context(ctx)
    try:
        await call(client)  # costs 0.0025, over the cap
        with pytest.raises(BudgetExceeded):
            await call(client)
    finally:
        llm_context.reset_context(tok)
    assert len(seen) == 1


async def test_cost_from_catalog_when_provider_gives_none(dbs):
    from app.models import ModelCatalog
    _, _, _, conn, _, ctx = await make_run_fixture(dbs)
    dbs.add(ModelCatalog(connection_id=conn.id, model_id="m/x", price_in_per_mtok=Decimal("1"), price_out_per_mtok=Decimal("2")))
    await dbs.commit()
    reply = {**REPLY, "usage": {"prompt_tokens": 1_000_000, "completion_tokens": 500_000}}
    client = build_client(conn, inner=mock_inner([], reply))
    tok = llm_context.set_context(ctx)
    try:
        await call(client)
    finally:
        llm_context.reset_context(tok)
    row = (await dbs.execute(select(LlmCall))).scalar_one()
    assert row.cost_source == "catalog" and row.cost_usd == Decimal("2.000000")


def test_only_the_gateway_builds_clients():
    root = pathlib.Path(__file__).resolve().parents[1] / "app"
    offenders = [str(p.relative_to(root)) for p in root.rglob("*.py")
                 if p.name != "client.py" and re.search(r"\b(Async)?OpenAI\(", p.read_text())]
    assert offenders == []


async def test_stalled_call_hits_the_deadline(dbs):
    import asyncio

    async def stall(request):
        await asyncio.sleep(5)
        return httpx.Response(200, json=REPLY)
    _, _, _, conn, _, ctx = await make_run_fixture(dbs)
    client = build_client(conn, timeout_s=0.3, inner=httpx.MockTransport(stall))
    tok = llm_context.set_context(ctx)
    try:
        with pytest.raises(Exception) as e:
            await call(client)
    finally:
        llm_context.reset_context(tok)
    assert isinstance(e.value.__cause__ or e.value, (asyncio.TimeoutError, TimeoutError)) or "imeout" in type(e.value).__name__
