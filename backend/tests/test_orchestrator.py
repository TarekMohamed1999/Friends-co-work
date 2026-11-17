"""T6, the BOQ-to-Tender pipeline: runs T1, T2 and T5 as child runs with the right inputs, shares the uploaded file, leaves out a step the user may
not run, stops at a failed step, and makes no ERP call of its own. The three child agents are replaced by small fakes: they are tested on their own."""

import uuid

import pytest
import respx
from pydantic import BaseModel
from sqlalchemy import select

from app.agents import registry
from app.agents.base import AgentDefinition
from app.agents.departments.tender.orchestrator import TenderPipeline
from app.models import Agent, AgentGrant, Run, RunFile
from app.services import runs
from tests.test_runs import _setup

SLUG = "tender.boq_to_tender"
SEEN: dict = {}


class AnyOut(BaseModel):
    answer: str = "ok"
    lines: list[dict] = []
    templates: list[dict] = []
    items: list[dict] = []


class FakeT1(AgentDefinition):
    slug = "tender.boq_parser"
    department = "tender"
    code_driven = True
    names = {"en": "T1", "ar": "T1"}
    output_schema = AnyOut
    input_fields = []

    async def run_code(self, ctx):
        SEEN["t1_files"] = [(f[2], f[0].read_bytes()) for f in ctx.files]
        SEEN["t1_fields"] = dict(ctx.fields)
        return {"answer": "read", "lines": [{"boq_item_no": "1", "description": "a"}, {"boq_item_no": "2", "description": "b"}]}


class FakeT2(FakeT1):
    slug = "tender.breakdown_engineer"

    async def run_code(self, ctx):
        SEEN["t2_fields"] = dict(ctx.fields)
        return {"answer": "matched", "lines": [{"boq_item_no": "1", "template": "T"}, {"boq_item_no": "2", "template": None}], "templates": [{"boq_item_no": "2"}]}


class FakeT5(FakeT1):
    slug = "tender.pricing"

    async def run_code(self, ctx):
        SEEN["t5_fields"] = dict(ctx.fields)
        if SEEN.get("t5_fails"):
            raise runs.ChildError("The pricing reader account is not set up on the server")
        return {"answer": "priced", "items": [{"rate": 10.0}, {"rate": None}]}


@pytest.fixture
async def pipe(client, dbs, monkeypatch):
    SEEN.clear()
    registry.load_all()
    keep = {k: registry._REGISTRY.get(k) for k in ("tender.boq_parser", "tender.breakdown_engineer", "tender.pricing")}
    try:
        with respx.mock:
            s = await _setup(client, dbs, monkeypatch)
            for d in (FakeT1(), FakeT2(), FakeT5()):
                registry._REGISTRY[d.slug] = d
            conn = s["agent"].connection_id
            s["conn"] = conn
            for slug in (SLUG, "tender.boq_parser", "tender.breakdown_engineer", "tender.pricing"):
                a = (await dbs.execute(select(Agent).where(Agent.slug == slug))).scalar_one()
                a.is_enabled, a.connection_id, a.model_id = True, conn, "a/vision"
                dbs.add(AgentGrant(user_id=s["user"].id, agent_id=a.id, can_run=True, can_approve=False))
            await dbs.commit()
            yield s
    finally:
        registry._REGISTRY.update({k: v for k, v in keep.items() if v is not None})


async def go(client, s, tender="TND-1", style=None):
    r = await client.post(f"/api/v1/agents/{SLUG}/runs", headers=s["csrf"], data={"tender": tender, **({"style": style} if style else {})}, files={"file": ("boq.csv", b"a,b\n1,2\n", "application/octet-stream")})
    assert r.status_code == 202, r.text
    (_, (rid, token)), = s["jobs"]
    s["jobs"].clear()
    await runs.execute(uuid.UUID(rid), token)
    return rid


async def revoke(dbs, s, slug):
    a = (await dbs.execute(select(Agent).where(Agent.slug == slug))).scalar_one()
    g = (await dbs.execute(select(AgentGrant).where(AgentGrant.agent_id == a.id, AgentGrant.user_id == s["user"].id))).scalar_one()
    await dbs.delete(g)
    await dbs.commit()


async def test_the_chain_runs_three_child_runs_with_the_previous_run_as_input_and_the_file_shared(client, dbs, pipe):
    rid = await go(client, pipe)
    out = (await client.get(f"/api/v1/runs/{rid}")).json()["output"]
    assert [(s["agent"], s["status"]) for s in out["steps"]] == [("tender.boq_parser", "done"), ("tender.breakdown_engineer", "done"), ("tender.pricing", "done")]
    ids = [s["run_id"] for s in out["steps"]]
    assert SEEN["t2_fields"]["boq_run"] == ids[0] and SEEN["t5_fields"]["breakdown_run"] == ids[1]
    assert SEEN["t1_fields"]["tender"] == "TND-1" and SEEN["t1_files"] == [("boq.csv", b"a,b\n1,2\n")]
    assert out["counts"] == {"lines": 2, "matched": 1, "to_propose": 1, "priced": 1, "no_price": 1}
    children = (await dbs.execute(select(Run).where(Run.parent_run_id == uuid.UUID(rid)))).scalars().all()
    assert len(children) == 3 and all(c.status == "completed" or c.status == "awaiting_approval" for c in children)
    files = (await dbs.execute(select(RunFile).where(RunFile.run_id == uuid.UUID(ids[0])))).scalars().all()
    parent_files = (await dbs.execute(select(RunFile).where(RunFile.run_id == uuid.UUID(rid)))).scalars().all()
    assert len(files) == 1 and files[0].storage_path != parent_files[0].storage_path  # a copy, so a purge of one never removes the other's file


async def test_a_step_the_user_may_not_run_is_left_out_and_named(client, dbs, pipe):
    await revoke(dbs, pipe, "tender.pricing")
    out = (await client.get(f"/api/v1/runs/{await go(client, pipe)}")).json()["output"]
    assert [s["status"] for s in out["steps"]] == ["done", "done", "left_out"]
    assert "not allowed" in out["steps"][2]["message"] and out["warnings"][0]["type"] == "left_out"
    assert out["counts"]["matched"] == 1


async def test_without_the_parser_nothing_else_runs(client, dbs, pipe):
    await revoke(dbs, pipe, "tender.boq_parser")
    out = (await client.get(f"/api/v1/runs/{await go(client, pipe)}")).json()["output"]
    assert [s["status"] for s in out["steps"]] == ["left_out", "skipped", "skipped"]
    assert "t2_fields" not in SEEN


async def test_a_failed_step_stops_the_chain_and_keeps_the_earlier_steps(client, dbs, pipe):
    SEEN["t5_fails"] = True
    snap = (await client.get(f"/api/v1/runs/{await go(client, pipe)}")).json()
    assert snap["status"] != "failed"
    steps = snap["output"]["steps"]
    assert [s["status"] for s in steps] == ["done", "done", "failed"] and "pricing reader" in steps[2]["message"]
    assert steps[0]["run_id"] and steps[1]["run_id"]  # the earlier results stay reachable


def test_the_orchestrator_has_no_erp_methods_of_its_own():
    d = TenderPipeline()
    assert not d.erp_read_methods and not d.erp_write_methods and not d.read_tools and not d.write_tools


def test_the_pipeline_gets_a_longer_budget_than_timeout_times_turns():
    d = TenderPipeline()
    assert d.budget_s(120, 8) == 3600 and d.budget_s(600, 10) == 6000  # the agent's own setting wins when it is longer
    assert registry.get("tender.pricing").budget_s(120, 8) == 960  # other agents keep timeout x turns


async def test_the_breakdown_style_is_passed_to_t2_only_when_given(client, dbs, pipe):
    await go(client, pipe)
    assert "style" not in SEEN["t2_fields"]  # not given: T2 asks the engineer after the titles
    SEEN.clear()
    await go(client, pipe, style="subcontract")
    assert SEEN["t2_fields"]["style"] == "subcontract"


async def test_the_package_is_shown_while_a_step_is_still_running(client, dbs, pipe):
    seen = []
    orig = FakeT2.run_code

    async def watch(self, ctx):
        snap = (await client.get(f"/api/v1/runs/{SEEN['parent']}")).json()
        seen.append(snap["output"])
        return await orig(self, ctx)
    FakeT2.run_code = watch
    try:
        r = await client.post(f"/api/v1/agents/{SLUG}/runs", headers=pipe["csrf"], data={"tender": "TND-1"}, files={"file": ("boq.csv", b"a,b\n1,2\n", "application/octet-stream")})
        (_, (rid, token)), = pipe["jobs"]
        pipe["jobs"].clear()
        SEEN["parent"] = rid
        await runs.execute(uuid.UUID(rid), token)
    finally:
        FakeT2.run_code = orig
    live = seen[0]  # what the page shows while T2 is running
    assert [(s["agent"], s["status"]) for s in live["steps"]] == [("tender.boq_parser", "done"), ("tender.breakdown_engineer", "running")]
    assert live["steps"][1]["run_id"]  # the page can already open the matching run and show its items as they appear
