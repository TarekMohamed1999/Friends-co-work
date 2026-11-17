"""Push approved templates (M-33, M-36): confirmation is the approval; blockers stop the push; no ERP write before confirmation."""

import json
import uuid

import httpx
import pytest
import respx
from sqlalchemy import select

from app.models import Agent, AgentGrant, ProposedAction, Run
from tests.helpers import ERP
from tests.test_item_summariser import SLUG
from tests.test_runs import _setup

CREATE = f"{ERP}/api/method/contracting.contracting.api.external.v1.create_work_item_template"
DRAFT = CREATE + "_draft"


def line(no, title, uom="Cubic Meter", approved=True, decision="new", breakdown=None, source=None):
    return {"boq_item_no": no, "source_text": source or title, "template_name": title, "description": title, "uom": uom, "category": None, "numbers": [],
            "problems": [], "hints": [], "blocked": False, "duplicates": [], "decision": decision, "existing_template": None, "approved": approved,
            "breakdown": breakdown or []}


@pytest.fixture
async def pushrun(client, dbs, monkeypatch):
    with respx.mock:
        s = await _setup(client, dbs, monkeypatch)
        agent = (await dbs.execute(select(Agent).where(Agent.slug == SLUG))).scalar_one()
        agent.is_enabled = True
        dbs.add(AgentGrant(user_id=s["user"].id, agent_id=agent.id, can_run=True, can_approve=True))
        run = Run(agent_id=agent.id, department_id=agent.department_id, user_id=s["user"].id, status="completed",
                  output={"answer": "x", "warnings": [], "lines": [
                      line("1", "حفر للاساسات", breakdown=[{"table": "material_items", "item": "ITEM-1", "item_label": "Sand", "qty_per_unit": 2.5, "source": "model"}]),
                      line("2", "ردم بالرمال"),
                      line("3", "خرسانة 999", source="خرسانة"),
                      line("4", "طوب", approved=False),
                      line("5", "باب", decision="reuse"),
                      line("6", "دهان", breakdown=[{"table": "labor_items", "item": None, "item_label": "Painter", "qty_per_unit": 1, "source": "model"}]),
                      line("7", "حفر عمالة", approved=False, breakdown=[{"table": "labor_items", "item": "DIG-1", "item_label": "اعمال حفر", "qty_per_unit": 1, "source": "model"}]),
                  ]})
        dbs.add(run)
        await dbs.commit()
        s["run"] = run.id
        respx.get(f"{ERP}/api/resource/Item").mock(return_value=httpx.Response(200, json={"data": [
            {"name": "ITEM-1", "item_name": "Sand", "item_group": "Raw Material", "is_stock_item": 1},
            {"name": "DIG-1", "item_name": "اعمال حفر", "item_group": "ردم واحلال", "is_stock_item": 0}]}))
        yield s


async def test_preview_lists_what_would_be_created_and_writes_nothing(client, pushrun):
    create = respx.post(CREATE).mock(return_value=httpx.Response(200, json={"message": {"name": "X"}}))
    r = await client.post(f"/api/v1/runs/{pushrun['run']}/push/preview", headers=pushrun["csrf"], json={"approved": True, "numbers": ["6"]})
    assert r.status_code == 200, r.text
    p = r.json()
    assert [i["key"] for i in p["create"]] == ["1", "2"] and p["create"][0]["lines"] == 1
    assert {b["key"] for b in p["blocked"]} == {"3", "6"} and any("no ERP item code" in x for b in p["blocked"] for x in b["reasons"])
    assert [i["key"] for i in p["skipped"]] == ["5"] and create.call_count == 0


async def test_push_needs_confirmation_and_a_blocker_stops_everything(client, dbs, pushrun):
    create = respx.post(CREATE).mock(return_value=httpx.Response(200, json={"message": {"name": "X"}}))
    draft = respx.post(DRAFT).mock(return_value=httpx.Response(200, json={"message": {"name": "X"}}))
    url = f"/api/v1/runs/{pushrun['run']}/push"
    assert (await client.post(url, headers=pushrun["csrf"], json={"approved": True})).status_code == 422
    r = await client.post(url, headers=pushrun["csrf"], json={"approved": True, "numbers": ["6"], "confirmed": True})
    assert r.status_code == 422 and "Blocked" in r.text and "ERP item code" in r.text
    assert create.call_count == 0 and draft.call_count == 0
    assert (await dbs.execute(select(ProposedAction))).first() is None


async def test_confirmed_push_creates_templates_at_rate_zero_and_is_idempotent(client, dbs, pushrun):
    create = respx.post(CREATE).mock(return_value=httpx.Response(200, json={"message": {"name": "حفر للاساسات", "reused": False}}))
    draft = respx.post(DRAFT).mock(return_value=httpx.Response(200, json={"message": {"name": "ردم بالرمال", "reused": False}}))
    url = f"/api/v1/runs/{pushrun['run']}/push"
    r = await client.post(url, headers=pushrun["csrf"], json={"numbers": ["1", "2"], "confirmed": True})
    assert r.status_code == 200, r.text
    body = r.json()
    assert [e["result_name"] for e in body["executed"]] == ["حفر للاساسات", "ردم بالرمال"] and body["failed"] is None and body["remaining"] == 0
    sent = json.loads(create.calls[0].request.content)
    assert sent["lines"] == [{"table": "material_items", "item": "ITEM-1", "qty_per_unit": 2.5, "rate": 0}] and sent["template_name"] == "حفر للاساسات"
    assert "lines" not in json.loads(draft.calls[0].request.content)  # no breakdown: a name-only draft
    assert create.calls[0].request.headers["cookie"] == "sid=SID-worker@friends.test"  # the user's own session

    again = await client.post(url, headers=pushrun["csrf"], json={"numbers": ["1", "2"], "confirmed": True})
    assert again.status_code == 200 and again.json()["executed"] == [] and [i["key"] for i in again.json()["plan"]["done"]] == ["1", "2"]
    assert create.call_count == 1 and draft.call_count == 1  # nothing was created twice
    dbs.expire_all()
    assert (await dbs.get(Run, pushrun["run"])).status == "completed"


async def test_a_failing_template_stops_the_rest_and_can_be_retried(client, dbs, pushrun):
    respx.post(CREATE).mock(return_value=httpx.Response(417, json={"exc_type": "ValidationError", "_server_messages": '["[\\"Item ITEM-1 not found.\\"]"]'}))
    draft = respx.post(DRAFT).mock(return_value=httpx.Response(200, json={"message": {"name": "ردم بالرمال"}}))
    url = f"/api/v1/runs/{pushrun['run']}/push"
    r = await client.post(url, headers=pushrun["csrf"], json={"numbers": ["1", "2"], "confirmed": True})
    body = r.json()
    assert r.status_code == 200 and body["executed"] == [] and "ITEM-1" in body["failed"]["message"] and body["remaining"] == 2 and draft.call_count == 0
    respx.post(CREATE).mock(return_value=httpx.Response(200, json={"message": {"name": "حفر للاساسات"}}))
    r = await client.post(url, headers=pushrun["csrf"], json={"numbers": ["1", "2"], "confirmed": True})
    assert [e["result_name"] for e in r.json()["executed"]] == ["حفر للاساسات", "ردم بالرمال"] and r.json()["remaining"] == 0


async def test_an_item_that_does_not_fit_its_part_blocks_the_push_before_the_erp_is_called(client, pushrun):
    """Real case (run 01a1ea98, item 3.2): an excavation Item in the labour part. The ERP refuses it on save, so the push says so first."""
    create = respx.post(CREATE).mock(return_value=httpx.Response(200, json={"message": {"name": "X"}}))
    r = await client.post(f"/api/v1/runs/{pushrun['run']}/push/preview", headers=pushrun["csrf"], json={"approved": False, "numbers": ["7"]})
    assert r.status_code == 200, r.text
    blocked, = r.json()["blocked"]
    assert blocked["key"] == "7" and "ردم واحلال" in blocked["reasons"][0] and "'Labor' Item Group" in blocked["reasons"][0]
    assert r.json()["create"] == [] and create.call_count == 0
    r = await client.post(f"/api/v1/runs/{pushrun['run']}/push", headers=pushrun["csrf"], json={"approved": False, "numbers": ["7"], "confirmed": True})
    assert r.status_code == 422 and create.call_count == 0
