import json
import logging
import time
from decimal import Decimal

import httpx
import pytest
import respx
import structlog
from sqlalchemy import select

from app.core import logging as cwlog
from app.core import redis as cwredis
from app.models import LlmCall
from app.services import health, seed
from tests.helpers import ERP, login, make_run_fixture

PROVIDER = "https://openrouter.ai/api/v1/models"


@pytest.fixture(autouse=True)
def fresh_cache():
    health.reset_provider_cache()


def mock_up(erp=200, provider=200):
    respx.get(f"{ERP}/api/method/frappe.ping").mock(return_value=httpx.Response(erp, json={"message": "pong"}))
    respx.get(PROVIDER).mock(return_value=httpx.Response(provider, json={"data": []}))


@respx.mock
async def test_readyz_reports_every_part_and_only_db_and_redis_decide_readiness(client, dbs):
    await seed.run(dbs)
    await login(client, dbs, "a@friends.test")  # sets the ERP target used by the ping
    mock_up(erp=500, provider=503)
    r = await client.get("/readyz")
    assert r.status_code == 200 and r.json()["ready"] is True
    assert r.json()["checks"] == {"database": "ok", "redis": "ok", "worker": "no heartbeat", "erp": "down", "provider": "down"}


@respx.mock
async def test_provider_status_is_cached_for_a_minute(client, dbs):
    mock_up()
    assert await health.provider_status() == "ok"
    assert await health.provider_status() == "ok"
    assert respx.calls.call_count == 1


@respx.mock
async def test_admin_health_alerts_and_numbers(client, dbs):
    await seed.run(dbs)
    csrf = await login(client, dbs, "admin@friends.test", admin=True)  # noqa: F841
    mock_up(erp=500)
    h = (await client.get("/api/v1/admin/health")).json()
    assert set(h["alerts"]) == {"worker_missing", "erp_down"}
    assert h["queue_depth"] == 0 and h["disk"]["free_bytes"] > 0

    await cwredis.redis().set("worker:heartbeat", str(time.time()))
    mock_up()
    health.reset_provider_cache()
    h = (await client.get("/api/v1/admin/health")).json()
    assert h["alerts"] == [] and h["worker_heartbeat_age_s"] < 5


@respx.mock
async def test_provider_error_rate_alert_needs_enough_calls(client, dbs):
    await login(client, dbs, "admin@friends.test", admin=True)
    await cwredis.redis().set("worker:heartbeat", str(time.time()))
    mock_up()
    _, _, _, conn, run, _ = await make_run_fixture(dbs)

    seq = iter(range(1, 100))

    def add(n, status):
        for _ in range(n):
            dbs.add(LlmCall(run_id=run.id, seq=next(seq), connection_id=conn.id, model_id="m", http_status=status, cost_usd=Decimal(0)))

    add(2, 500)  # 100% failed but only two calls: no banner
    await dbs.commit()
    assert "provider_errors" not in (await client.get("/api/v1/admin/health")).json()["alerts"]
    add(3, 502)
    add(1, 200)
    await dbs.commit()
    h = (await client.get("/api/v1/admin/health")).json()
    assert "provider_errors" in h["alerts"] and h["provider_errors_last_hour"]["failed"] == 5


async def test_every_response_carries_a_request_id(client):
    a, b = await client.get("/healthz"), await client.get("/healthz")
    assert len(a.headers["x-request-id"]) == 16 and a.headers["x-request-id"] != b.headers["x-request-id"]


def test_logs_are_json_with_ids_and_never_hold_secrets(capsys):
    cwlog.setup()
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id="r1", run_id="run1", user_id="u1")
    cwlog.get_logger().info("structlog line", note="Cookie: sid=abcdef1234567890 and key sk-or-v1-abcdef123456")
    logging.getLogger("cw.runs").error("stdlib line Authorization: Bearer abcdef1234567890xyz api_key=abcdef1234567890")
    try:
        raise ValueError("boom")
    except ValueError:
        logging.getLogger("cw.runs").exception("with traceback")
    structlog.contextvars.clear_contextvars()
    out = capsys.readouterr().out
    lines = [json.loads(x) for x in out.splitlines() if x.strip()]
    assert len(lines) == 3
    for line in lines:
        assert line["request_id"] == "r1" and line["run_id"] == "run1" and line["user_id"] == "u1"
    for secret in ("abcdef1234567890", "abcdef123456"):
        assert secret not in out
    assert "ValueError" in lines[2]["exception"]


def test_sentry_event_is_stripped_of_bodies_and_variables():
    ev = {"request": {"url": "http://x", "data": {"prompt": "secret"}, "cookies": {"cw_session": "t"}, "headers": {"Cookie": "t"}},
          "exception": {"values": [{"stacktrace": {"frames": [{"function": "f", "vars": {"pwd": "x"}}]}}]}}
    out = cwlog._strip_event(ev, {})
    assert out["request"] == {"url": "http://x"} and "vars" not in out["exception"]["values"][0]["stacktrace"]["frames"][0]


@respx.mock
async def test_the_pricing_reader_is_checked_only_when_the_pricing_agent_is_on(client, dbs, monkeypatch):
    from app.core.config import get_config
    from app.models import Agent
    await seed.run(dbs)
    await login(client, dbs, "admin@friends.test", admin=True)
    mock_up()
    await cwredis.redis().set("worker:heartbeat", str(time.time()))
    assert "pricing_reader" not in (await client.get("/api/v1/admin/health")).json()["checks"]  # agent off: no check, no alert
    a = (await dbs.execute(select(Agent).where(Agent.slug == "tender.pricing"))).scalar_one()
    a.is_enabled = True
    await dbs.commit()
    cfg = get_config()
    monkeypatch.setattr(cfg, "pricing_erp_user", "")
    monkeypatch.setattr(cfg, "pricing_erp_password", "")
    h = (await client.get("/api/v1/admin/health")).json()
    assert h["checks"]["pricing_reader"] == "not configured" and "pricing_reader" in h["alerts"]
    monkeypatch.setattr(cfg, "pricing_erp_user", "svc@x")
    monkeypatch.setattr(cfg, "pricing_erp_password", "pw")

    async def ok(usr, pwd, target=None):
        return "SID", "Svc"
    monkeypatch.setattr("app.erp.gateway.login", ok)
    assert (await client.get("/api/v1/admin/health")).json()["checks"]["pricing_reader"] == "ok"

    async def bad(usr, pwd, target=None):
        raise RuntimeError("no")
    monkeypatch.setattr("app.erp.gateway.login", bad)
    assert (await client.get("/api/v1/admin/health")).json()["checks"]["pricing_reader"] == "login failed"
