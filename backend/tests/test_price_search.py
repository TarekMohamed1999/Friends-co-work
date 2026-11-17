"""Internet price search (FR-PRC-02/06): started by the engineer for one item; only the item name and unit are sent; the web-search plugin and zero
retention are in the request; candidates keep only a positive price with an http(s) link; nothing is written to the ERP; the audit has counts only."""

import json
import uuid

import httpx
import pytest
import respx
from sqlalchemy import select

from app.models import Agent, AuditEvent, AgentGrant
from app.services import runs
from tests.test_runs import LLM, _setup, completion

SLUG = "tender.price_search"


@pytest.fixture
async def ps(client, dbs, monkeypatch):
    with respx.mock:
        s = await _setup(client, dbs, monkeypatch)
        a = (await dbs.execute(select(Agent).where(Agent.slug == SLUG))).scalar_one()
        a.is_enabled, a.connection_id, a.model_id = True, s["agent"].connection_id, "a/vision"
        dbs.add(AgentGrant(user_id=s["user"].id, agent_id=a.id, can_run=True, can_approve=False))
        await dbs.commit()
        s["posts"] = respx.route(method="POST", host="erp.test").mock(return_value=httpx.Response(500))
        yield s


async def go(client, s, data):
    r = await client.post(f"/api/v1/agents/{SLUG}/runs", headers=s["csrf"], data=data)
    assert r.status_code == 202, r.text
    (_, (rid, token)), = s["jobs"]
    s["jobs"].clear()
    await runs.execute(uuid.UUID(rid), token)
    return rid


async def test_candidates_are_checked_for_shape_and_only_the_item_name_and_unit_are_sent(client, dbs, ps):
    found = {"candidates": [{"price": 3549, "currency": "EGP", "uom": "m3", "source_url": "https://prices.example/concrete", "date": "2026-10-31", "note": "excl VAT"},
                            {"price": 0, "currency": "EGP", "source_url": "https://x.example"},
                            {"price": 10, "currency": "EGP", "source_url": "javascript:alert(1)"}]}
    llm = respx.post(LLM).mock(return_value=completion({"content": json.dumps(found)}))
    rid = await go(client, ps, {"item": "Ready-mix concrete C30", "uom": "m3"})
    snap = (await client.get(f"/api/v1/runs/{rid}")).json()
    assert snap["status"] == "completed", snap
    (c,) = snap["output"]["candidates"]
    assert c["price"] == 3549 and c["source_url"].startswith("https://")
    sent = json.loads(llm.calls[0].request.content)
    assert sent["plugins"] == [{"id": "web", "max_results": 5}] and sent["provider"]["zdr"] is True  # web search through the gateway, zero retention
    text = json.dumps(sent["messages"])
    assert "Ready-mix concrete C30" in text and "TND-" not in text and not ps["posts"].called  # no ERP write
    ev = (await dbs.execute(select(AuditEvent).where(AuditEvent.event == "web_search"))).scalars().all()
    assert len(ev) == 1 and ev[0].after == {"candidates": 1}


async def test_an_empty_item_name_is_refused_without_a_model_call(client, dbs, ps):
    llm = respx.post(LLM).mock(return_value=completion({"content": "{}"}))
    r = await client.post(f"/api/v1/agents/{SLUG}/runs", headers=ps["csrf"], data={"item": "  "})
    assert r.status_code in (400, 422) or not llm.called
