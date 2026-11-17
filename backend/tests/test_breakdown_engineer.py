"""T2 matching through the engine: no model, a question when two templates fit, lines with no template listed for T3."""

import uuid

import httpx
import pytest
import respx
from sqlalchemy import select

from app.models import Agent, AgentGrant
from app.services import runs
from tests.helpers import ERP
from tests.test_pause_resume import LLM
from tests.test_runs import _setup

SLUG = "tender.breakdown_engineer"
TEMPLATES = f"{ERP}/api/method/contracting.contracting.api.external.v1.list_work_item_templates"
ROWS = [{"name": n, "template_name": n, "uom": "Cubic Meter", "category": None, "description": n}
        for n in ("حفر للأساسات في جميع أنواع التربة", "خرسانة عادية للأساسات", "خرسانة عادية للأرضيات", "ردم برمال نظيفة")]


@pytest.fixture
async def t2(client, dbs, monkeypatch):
    with respx.mock:
        s = await _setup(client, dbs, monkeypatch)
        agent = (await dbs.execute(select(Agent).where(Agent.slug == SLUG))).scalar_one()
        agent.is_enabled, agent.connection_id, agent.model_id = True, s["agent"].connection_id, "a/vision"
        dbs.add(AgentGrant(user_id=s["user"].id, agent_id=agent.id, can_run=True, can_approve=False))
        await dbs.commit()
        s["llm"] = respx.post(LLM).mock(return_value=httpx.Response(500))
        respx.get(TEMPLATES).mock(return_value=httpx.Response(200, json={"message": {"data": ROWS}}))
        yield s


async def test_matches_asks_when_two_fit_and_lists_lines_without_a_template(client, dbs, t2):
    lines = "حفر للاساسات في جميع انواع التربه\nخرسانة عادية\nدهان واجهات بالبوية البلاستيك"
    r = await client.post(f"/api/v1/agents/{SLUG}/runs", headers=t2["csrf"], data={"lines": lines})
    (_, (rid, token)), = t2["jobs"]
    t2["jobs"].clear()
    await runs.execute(uuid.UUID(rid), token)
    snap = (await client.get(f"/api/v1/runs/{rid}")).json()
    assert snap["status"] == "awaiting_input" and "more than one template fits" in snap["question"]["question"]
    assert {o["label"] for o in snap["question"]["options"]} >= {"خرسانة عادية للأساسات", "خرسانة عادية للأرضيات", "None of these"}
    await client.post(f"/api/v1/runs/{rid}/answer", headers=t2["csrf"], json={"option": "خرسانة عادية للأرضيات"})
    (_, (_, token2)), = t2["jobs"]
    await runs.resume(uuid.UUID(rid), token2)
    done = (await client.get(f"/api/v1/runs/{rid}")).json()
    assert done["status"] == "completed" and done["cost_usd"] == 0 and t2["llm"].call_count == 0
    by = {x["boq_item_no"]: x for x in done["output"]["lines"]}
    assert by["1"]["status"] == "match" and by["1"]["template"].startswith("حفر")
    assert by["2"]["status"] == "chosen" and by["2"]["template"] == "خرسانة عادية للأرضيات"
    assert by["3"]["template"] is None and done["output"]["no_template"] == ["3"]
