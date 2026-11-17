from decimal import Decimal

import httpx
import pytest
import respx
from sqlalchemy import select

from app.llm import context as llm_context
from app.llm.client import build_client
from app.llm.context import BudgetExceeded
from app.models import AuditEvent, LlmCall, Run
from app.services import budgets

from .helpers import login, make_run_fixture
from .test_llm_gateway import REPLY, call, mock_inner  # REPLY costs $0.0025 per call


async def calls_made(dbs, conn, ctx, n):
    await dbs.refresh(conn)
    seen = []
    client = build_client(conn, inner=mock_inner(seen))
    tok = llm_context.set_context(ctx)
    sent, blocked = 0, None
    try:
        for _ in range(n):
            try:
                await call(client)
                sent += 1
            except BudgetExceeded as e:
                blocked = e
                break
    finally:
        llm_context.reset_context(tok)
    return len(seen), blocked


async def alerts(dbs):
    dbs.expire_all()
    return (await dbs.execute(select(AuditEvent).where(AuditEvent.event == "budget_alert"))).scalars().all()


async def test_alert_once_at_80_percent_and_block_at_100_before_the_call(dbs):
    _, d, a, conn, _, ctx = await make_run_fixture(dbs)
    a.monthly_budget_usd = Decimal("0.0100")  # 4 calls of $0.0025 use it up
    ctx.run_cost_cap_usd = Decimal("5")
    await dbs.commit()
    ctx.turn_cost_usd = Decimal(0)
    sent, blocked = await calls_made(dbs, conn, ctx, 3)  # 75%: no alert yet
    assert (sent, blocked, len(await alerts(dbs))) == (3, None, 0)
    sent, blocked = await calls_made(dbs, conn, ctx, 1)  # 100%
    assert sent == 1 and blocked is None
    ev = await alerts(dbs)
    assert len(ev) == 1 and ev[0].object_type == "agent"  # one alert, not one per call
    sent, blocked = await calls_made(dbs, conn, ctx, 2)  # used up: refused before anything is sent
    assert sent == 0 and blocked is not None and "agent" in blocked.message
    assert len(await alerts(dbs)) == 1


async def test_department_and_user_limits_apply_too(dbs):
    u, d, a, conn, _, ctx = await make_run_fixture(dbs)
    u.monthly_budget_usd = Decimal("0.0025")
    await dbs.commit()
    assert (await calls_made(dbs, conn, ctx, 1))[0] == 1
    sent, blocked = await calls_made(dbs, conn, ctx, 1)
    assert sent == 0 and "user" in blocked.message


async def test_no_limit_means_no_check(dbs):
    _, _, _, conn, _, ctx = await make_run_fixture(dbs)
    ctx.run_cost_cap_usd = Decimal("5")
    assert (await calls_made(dbs, conn, ctx, 3)) == (3, None)
    assert await budgets.status_of(dbs) == []


async def test_status_lists_scopes_with_a_limit(dbs):
    _, d, a, conn, _, ctx = await make_run_fixture(dbs)
    d.monthly_budget_usd = Decimal("0.0030")
    await dbs.commit()
    await calls_made(dbs, conn, ctx, 1)  # 83%
    dbs.expire_all()
    (row,) = await budgets.status_of(dbs)
    assert row["scope"] == "department" and row["state"] == "alert" and row["pct"] == pytest.approx(83.3, abs=0.1)


@respx.mock
async def test_usage_totals_equal_sum_of_calls_and_egp_uses_the_run_rate(client, dbs):
    _, d, a, conn, run, ctx = await make_run_fixture(dbs)
    run.fx_usd_egp = Decimal("50")
    await dbs.commit()
    ctx.run_cost_cap_usd = Decimal("5")
    await calls_made(dbs, conn, ctx, 3)
    h = await login(client, dbs, "boss@friends.test", admin=True)
    body = (await client.get("/api/v1/admin/usage?group_by=agent")).json()
    dbs.expire_all()
    total = sum((c.cost_usd for c in (await dbs.execute(select(LlmCall))).scalars()), Decimal(0))
    assert body["total"]["cost_usd"] == float(total) == pytest.approx(0.0075)
    assert body["total"]["cost_egp"] == pytest.approx(0.0075 * 50)  # the run's rate, not today's
    assert body["rows"][0]["key"] == "platform.document_check" and body["rows"][0]["calls"] == 3
    for g in ("day", "department", "user", "model"):
        assert (await client.get(f"/api/v1/admin/usage?group_by={g}")).json()["total"]["calls"] == 3
    assert (await client.get("/api/v1/admin/usage?group_by=nope")).status_code == 422
    assert (await client.get("/api/v1/admin/budgets")).status_code == 200


@respx.mock
async def test_usage_and_budgets_are_admin_only(client, dbs):
    await login(client, dbs, "worker@friends.test")
    assert (await client.get("/api/v1/admin/usage")).status_code == 403
    assert (await client.get("/api/v1/admin/budgets")).status_code == 403


@respx.mock
async def test_usage_per_task_filters_and_totals(client, dbs):
    _, d, a, conn, run, ctx = await make_run_fixture(dbs)
    run.fx_usd_egp = Decimal("50")
    run.summary = "BOQ one"
    run.latency_ms = 4200
    await dbs.commit()
    ctx.run_cost_cap_usd = Decimal("5")
    await calls_made(dbs, conn, ctx, 3)
    await login(client, dbs, "boss@friends.test", admin=True)
    body = (await client.get("/api/v1/admin/usage/tasks")).json()
    assert len(body["rows"]) == 1 and body["total"]["tasks"] == 1
    r = body["rows"][0]
    assert r["id"] == str(run.id) and r["summary"] == "BOQ one" and r["calls"] == 3 and r["agent"] == a.slug and r["parent_run_id"] is None
    assert r["cost_usd"] == pytest.approx(0.0075) and r["cost_egp"] == pytest.approx(0.0075 * 50) and len(r["models"]) == 1
    assert r["duration_ms"] == 4200 and body["total"]["duration_ms"] == 4200  # once per run, not once per call
    assert body["total"]["cost_usd"] == pytest.approx(0.0075)
    # filters narrow both endpoints the same way
    assert (await client.get(f"/api/v1/admin/usage/tasks?agent={a.slug}")).json()["total"]["tasks"] == 1
    assert (await client.get("/api/v1/admin/usage/tasks?agent=nobody")).json()["rows"] == []
    assert (await client.get("/api/v1/admin/usage/tasks?model=other-model")).json()["total"]["tasks"] == 0
    assert (await client.get(f"/api/v1/admin/usage?group_by=model&agent={a.slug}")).json()["total"]["calls"] == 3
    assert (await client.get("/api/v1/admin/usage?group_by=model&agent=nobody")).json()["rows"] == []
    agents = (await client.get("/api/v1/admin/usage?group_by=agent")).json()["rows"]
    assert agents[0]["name_en"] == a.name_en
    # paging and sort validation
    assert (await client.get("/api/v1/admin/usage/tasks?limit=1&offset=1")).json()["rows"] == []
    assert (await client.get("/api/v1/admin/usage/tasks?sort=nope")).status_code == 422


@respx.mock
async def test_usage_tasks_is_admin_only(client, dbs):
    await login(client, dbs, "worker@friends.test")
    assert (await client.get("/api/v1/admin/usage/tasks")).status_code == 403
