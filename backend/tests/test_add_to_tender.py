"""Add all to Tender (M-36): one add_boq_lines call for the ticked lines that have a template; the rest are reported."""

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import respx
from sqlalchemy import select

from app.models import Agent, AgentGrant, ProposedAction, Run
from app.services import push
from tests.helpers import ERP
from tests.test_runs import _setup

SLUG = "tender.breakdown_engineer"
V1 = f"{ERP}/api/method/contracting.contracting.api.external.v1."


def ml(no, template=None, qty=10.0, approved=True, section="أولا", part="main"):
    return {"boq_item_no": no, "description": f"بند {no}", "unit": "Cubic Meter", "status": "match" if template else "none", "template": template, "template_name": template,
            "reason": None, "candidates": [], "ambiguous": False, "problems": [], "needs_template": template is None, "quantity": qty, "section": section, "part": part,
            "approved": approved}


@pytest.fixture
async def addrun(client, dbs, monkeypatch):
    with respx.mock:
        s = await _setup(client, dbs, monkeypatch)
        agent = (await dbs.execute(select(Agent).where(Agent.slug == SLUG))).scalar_one()
        agent.is_enabled = True
        dbs.add(AgentGrant(user_id=s["user"].id, agent_id=agent.id, can_run=True, can_approve=True))
        run = Run(agent_id=agent.id, department_id=agent.department_id, user_id=s["user"].id, status="completed", output={
            "answer": "x", "warnings": [], "material_gaps": [], "no_template": ["2", "3"], "templates": [{"boq_item_no": "2", "approved": True}],
            "lines": [ml("1", "TPL-1"), ml("2"), ml("3", approved=False), ml("4", "TPL-4", qty=None), ml("5", "TPL-5", approved=False)]})
        dbs.add(run)
        await dbs.flush()
        # line 2 got its template from an earlier Push
        dbs.add(ProposedAction(run_id=run.id, package_run_id=run.id, position=1, user_id=s["user"].id, agent_id=agent.id, action="call_method", target_doctype="X",
                               target_name=push.DRAFT, preview={"key": "2"}, status="executed", result_name="TPL-NEW", expires_at=datetime.now(timezone.utc) + timedelta(days=1)))
        await dbs.commit()
        s["run"] = run.id
        respx.get(V1 + "get_tender_view").mock(return_value=httpx.Response(200, json={"message": {"data": {"status": "Draft"}, "meta": {"modified": "2026-11-17 10:00:00", "can": {"add_boq": True}}}}))
        yield s


async def test_preview_lists_what_is_added_and_what_is_left_out(client, addrun):
    r = await client.post(f"/api/v1/runs/{addrun['run']}/tender/add/preview", headers=addrun["csrf"], json={"tender": "TND-1", "approved": True})
    assert r.status_code == 200, r.text
    p = r.json()
    assert [(i["key"], i["template"], i["quantity"]) for i in p["add"]] == [("1", "TPL-1", 10.0), ("2", "TPL-NEW", 10.0)]
    assert p["left_out"] == [{"key": "4", "reason": "no quantity"}] and p["groups"] == [{"key": "main:أولا", "title": "أولا"}] and p["modified"] == "2026-11-17 10:00:00"


async def test_confirmed_add_makes_one_call_with_the_modified_guard_and_reports_the_result(client, dbs, addrun):
    add = respx.post(V1 + "add_boq_lines").mock(return_value=httpx.Response(200, json={"message": {"added": {"1": "row1", "2": "row2"}, "skipped": [], "missing": {}, "view": {}}}))
    url = f"/api/v1/runs/{addrun['run']}/tender/add"
    assert (await client.post(url, headers=addrun["csrf"], json={"tender": "TND-1"})).status_code == 422  # confirmation required
    assert add.call_count == 0
    r = await client.post(url, headers=addrun["csrf"], json={"tender": "TND-1", "confirmed": True})
    assert r.status_code == 200, r.text
    assert r.json()["added"]["added"] == ["1", "2"] and r.json()["left_out"][0]["key"] == "4"
    sent = json.loads(add.calls[0].request.content)
    assert add.call_count == 1 and sent["tender"] == "TND-1" and sent["modified"] == "2026-11-17 10:00:00"
    assert [x["boq_item_no"] for x in sent["lines"]] == ["1", "2"] and sent["lines"][1]["template"] == "TPL-NEW" and sent["groups"] == [{"key": "main:أولا", "title": "أولا"}]
    assert add.calls[0].request.headers["cookie"] == "sid=SID-worker@friends.test"


async def test_a_closed_tender_is_refused_clearly(client, dbs, addrun):
    respx.get(V1 + "get_tender_view").mock(return_value=httpx.Response(200, json={"message": {"data": {"status": "Complete"}, "meta": {"modified": "x", "can": {"add_boq": False}}}}))
    r = await client.post(f"/api/v1/runs/{addrun['run']}/tender/add/preview", headers=addrun["csrf"], json={"tender": "TND-1"})
    assert r.status_code == 409 and "Complete" in r.text
