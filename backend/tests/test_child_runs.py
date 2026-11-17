"""Child runs (doc 05 C25): own cost and audit, the user's grants, a child's question reaches the parent's page."""

import json
import uuid

import httpx
import pytest
import respx
from pydantic import BaseModel
from sqlalchemy import select

from app.agents import registry
from app.agents.base import AgentDefinition
from app.models import Agent, AgentGrant, LlmCall, Run
from app.services import runs
from tests.helpers import ERP
from tests.test_breakdown_engineer import ROWS, TEMPLATES
from tests.test_item_summariser import L1, T1, draft
from tests.test_pause_resume import LLM
from tests.test_runs import _setup, completion

SLUG = "platform.parent_test"


class Out(BaseModel):
    answer: str
    child_status: str


class Parent(AgentDefinition):
    slug = SLUG
    department = "tender"
    code_driven = True
    names = {"en": "Parent test", "ar": "اختبار"}
    output_schema = Out
    input_fields = []

    async def run_code(self, ctx):
        which = ctx.fields.get("which", "tender.breakdown_engineer")
        out = await ctx.run_child(which, {"lines": ctx.fields["lines"]})
        return {"answer": f"{len(out['lines'])} lines", "child_status": "ok"}


@pytest.fixture
async def parent(client, dbs, monkeypatch):
    registry._REGISTRY[SLUG] = Parent()
    try:
        with respx.mock:
            s = await _setup(client, dbs, monkeypatch)
            conn = s["agent"].connection_id
            for slug, approve in ((SLUG, False), ("tender.breakdown_engineer", False), ("tender.item_summariser", False)):
                a = (await dbs.execute(select(Agent).where(Agent.slug == slug))).scalar_one()
                a.is_enabled, a.connection_id, a.model_id = True, conn, "a/vision"
                if slug != "tender.item_summariser" or True:
                    dbs.add(AgentGrant(user_id=s["user"].id, agent_id=a.id, can_run=True, can_approve=approve))
            await dbs.commit()
            respx.get(TEMPLATES).mock(return_value=httpx.Response(200, json={"message": {"data": ROWS}}))
            yield s
    finally:
        registry._REGISTRY.pop(SLUG, None)


async def start(client, s, lines, which=None):
    data = {"lines": lines}
    r = await client.post(f"/api/v1/agents/{SLUG}/runs", headers=s["csrf"], data=data)
    assert r.status_code == 202, r.text
    (_, (rid, token)), = s["jobs"]
    s["jobs"].clear()
    return rid, token


async def test_a_child_question_reaches_the_parent_and_the_answer_goes_back(client, dbs, parent):
    # the parent form has no inputs, so the lines are put on the run directly
    rid, token = await start(client, parent, "x")
    run = await dbs.get(Run, uuid.UUID(rid))
    run.input_fields = {"lines": "خرسانة عادية"}
    await dbs.commit()
    await runs.execute(uuid.UUID(rid), token)
    snap = (await client.get(f"/api/v1/runs/{rid}")).json()
    assert snap["status"] == "awaiting_input" and "more than one template fits" in snap["question"]["question"]
    children = (await dbs.execute(select(Run).where(Run.parent_run_id == uuid.UUID(rid)))).scalars().all()
    assert len(children) == 1 and children[0].status == "awaiting_input"

    await client.post(f"/api/v1/runs/{rid}/answer", headers=parent["csrf"], json={"option": "خرسانة عادية للأرضيات"})
    (_, (_, token2)), = parent["jobs"]
    await runs.resume(uuid.UUID(rid), token2)
    done = (await client.get(f"/api/v1/runs/{rid}")).json()
    assert done["status"] == "completed" and done["output"]["answer"] == "1 lines", done
    dbs.expire_all()
    child = (await dbs.execute(select(Run).where(Run.parent_run_id == uuid.UUID(rid)))).scalar_one()
    assert child.status == "completed" and child.output["lines"][0]["template"] == "خرسانة عادية للأرضيات"
    assert len((await dbs.execute(select(Run).where(Run.parent_run_id == uuid.UUID(rid)))).scalars().all()) == 1  # the replay did not start a second child


async def test_a_child_has_its_own_cost_and_a_user_without_the_grant_is_refused(client, dbs, parent):
    def model(request):
        return completion({"content": json.dumps({"lines": [draft(1, T1, uom="Cubic Meter")]})})
    respx.post(LLM).mock(side_effect=model)
    rid, token = await start(client, parent, "x")
    run = await dbs.get(Run, uuid.UUID(rid))
    run.input_fields = {"lines": L1, "which": "tender.item_summariser"}
    await dbs.commit()
    # Parent reads "which" only from fields: patch the class for this call
    await runs.execute(uuid.UUID(rid), token)
    dbs.expire_all()
    child = (await dbs.execute(select(Run).where(Run.parent_run_id == uuid.UUID(rid)))).scalar_one()
    assert (await dbs.get(Run, uuid.UUID(rid))).cost_usd == 0 and child.cost_usd > 0 and child.agent_id != run.agent_id
    assert all(c.run_id == child.id for c in (await dbs.execute(select(LlmCall))).scalars())

    grant = (await dbs.execute(select(AgentGrant).join(Agent, Agent.id == AgentGrant.agent_id).where(Agent.slug == "tender.breakdown_engineer"))).scalar_one()
    await dbs.delete(grant)
    await dbs.commit()
    rid2, token2 = await start(client, parent, "x")
    (await dbs.get(Run, uuid.UUID(rid2))).input_fields = {"lines": L1}
    await dbs.commit()
    await runs.execute(uuid.UUID(rid2), token2)
    failed = (await client.get(f"/api/v1/runs/{rid2}")).json()
    assert failed["status"] == "failed" and "not allowed" in failed["error"]["message"]
