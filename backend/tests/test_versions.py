"""FR-AGT-12/13: a correction in the chat gives a new output version; the old one stays readable and its proposals are withdrawn."""

import json
import uuid
from decimal import Decimal

import httpx
import pytest
import respx
from sqlalchemy import select

from app.models import Feedback, ProposedAction, Run, RunMessage, RunOutput
from app.services import runs
from tests.test_runs import ERP, FINAL, LLM, _setup, completion, script, start, tool_call


@pytest.fixture
async def setup(client, dbs, monkeypatch):
    with respx.mock:
        yield await _setup(client, dbs, monkeypatch)


async def first_run(client, dbs, s):
    respx.get(f"{ERP}/api/resource/Project").mock(return_value=httpx.Response(200, json={"data": [{"name": "PROJ-1", "project_name": "Tower"}]}))
    llm = respx.post(LLM).mock(side_effect=script())
    run_id = (await start(client, s)).json()["id"]
    (_, (_, token)), = s["jobs"]
    s["jobs"].clear()
    await runs.execute(uuid.UUID(run_id), token)
    return run_id, token, llm


FIXED = {**FINAL, "answer": "Concrete is 14."}


async def test_correction_makes_version_two_and_withdraws_the_old_proposals(client, dbs, setup):
    run_id, token, llm = await first_run(client, dbs, setup)
    run = (await dbs.execute(select(Run))).scalar_one()
    await dbs.refresh(run)
    assert run.status == "awaiting_approval" and isinstance(run.state, list)
    assert [(v.version, v.reason) for v in (await dbs.execute(select(RunOutput))).scalars()] == [(1, "first")]

    llm.side_effect = [completion({"content": json.dumps(FIXED)})]
    r = await client.post(f"/api/v1/runs/{run_id}/messages", headers=setup["csrf"], json={"content": "It is 14, not 12"})
    assert r.status_code == 202, r.text
    (fn, (jid, tok, text)), = setup["jobs"]
    assert fn == "continue_run" and jid == run_id and text == "It is 14, not 12"
    await runs.continue_(uuid.UUID(run_id), tok, text)

    await dbs.refresh(run)
    assert run.status == "completed" and run.output["answer"] == "Concrete is 14."
    assert [(v.version, v.reason) for v in (await dbs.execute(select(RunOutput).order_by(RunOutput.version))).scalars()] == [(1, "first"), (2, "correction")]
    prop = (await dbs.execute(select(ProposedAction))).scalar_one()
    assert prop.status == "superseded" and prop.payload is None
    fb = (await dbs.execute(select(Feedback))).scalar_one()
    assert fb.verdict == "incorrect" and fb.note == "It is 14, not 12"
    msg = (await dbs.execute(select(RunMessage).where(RunMessage.kind == "correction"))).scalar_one()
    assert msg.output_version == 2
    sent = json.dumps(json.loads(llm.calls[-1].request.content)["messages"])
    assert "It is 14, not 12" in sent and "Correction from the user" in sent
    assert run.cost_usd == Decimal("0.012500")  # the first run (4 calls) plus one call for the correction

    v1 = (await client.get(f"/api/v1/runs/{run_id}/outputs/1")).json()
    assert v1["output"]["answer"] == "Concrete is 12."
    assert [v["version"] for v in (await client.get(f"/api/v1/runs/{run_id}/versions")).json()] == [1, 2]
    snap = (await client.get(f"/api/v1/runs/{run_id}")).json()
    assert snap["version"] == 2 and snap["messages"][-1]["content"] == "It is 14, not 12"

    # a superseded proposal cannot be approved
    assert (await client.post(f"/api/v1/proposals/{prop.id}/approve", headers=setup["csrf"])).status_code == 409


async def test_only_a_finished_run_of_the_owner_takes_a_correction(client, dbs, setup):
    run_id, _, _ = await first_run(client, dbs, setup)
    other = uuid.uuid4()
    assert (await client.post(f"/api/v1/runs/{other}/messages", headers=setup["csrf"], json={"content": "x"})).status_code == 404
    run = (await dbs.execute(select(Run))).scalar_one()
    run.status = "running"
    await dbs.commit()
    assert (await client.post(f"/api/v1/runs/{run_id}/messages", headers=setup["csrf"], json={"content": "x"})).status_code == 409
    run.status = "completed"
    await dbs.commit()
    assert (await client.post(f"/api/v1/runs/{run_id}/messages", headers=setup["csrf"], json={"content": "  "})).status_code == 422


async def test_owner_edit_makes_a_new_version_and_must_match_the_format(client, dbs, setup):
    run_id, _, _ = await first_run(client, dbs, setup)
    bad = await client.patch(f"/api/v1/runs/{run_id}/output", headers=setup["csrf"], json={"output": {"answer": 5}})
    assert bad.status_code == 422
    snap = (await client.get(f"/api/v1/runs/{run_id}")).json()
    edited = {**snap["output"], "answer": "Concrete is 13."}
    ok = await client.patch(f"/api/v1/runs/{run_id}/output", headers=setup["csrf"], json={"output": edited})
    assert ok.status_code == 200 and ok.json() == {"version": 2}
    run = (await dbs.execute(select(Run))).scalar_one()
    await dbs.refresh(run)
    assert run.output["answer"] == "Concrete is 13."
    assert (await dbs.execute(select(ProposedAction))).scalar_one().status == "superseded"
