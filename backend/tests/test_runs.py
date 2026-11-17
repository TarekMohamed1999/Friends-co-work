import json
from decimal import Decimal

import httpx
import pytest
import respx
from sqlalchemy import select

from app.core import queue
from app.core import redis as cwredis
from app.core.security import encrypt
from app.models import Agent, AgentGrant, AuditEvent, Department, LlmCall, ModelConnection, ProposedAction, Run, RunPlanItem, RunStep, ToolCall, User
from app.services import runs, seed
from tests.helpers import ERP, login

LLM = "https://openrouter.test/api/v1/chat/completions"
CSV = b"Item,Qty\nConcrete,12\nSteel,40\n"
USAGE = {"prompt_tokens": 100, "completion_tokens": 20, "cost": 0.0025}


def completion(message: dict, finish="stop") -> httpx.Response:
    return httpx.Response(200, json={"id": "gen-1", "object": "chat.completion", "created": 1, "model": "a/vision", "provider": "Acme",
                                     "choices": [{"index": 0, "finish_reason": finish, "message": {"role": "assistant", **message}}], "usage": USAGE})


def tool_call(name: str, args: dict, cid: str) -> httpx.Response:
    call = {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
    return completion({"content": None, "tool_calls": [call]}, "tool_calls")


FINAL = {"answer": "Concrete is 12.", "facts": [{"label": "Concrete qty", "value": "12", "confidence": 0.9,
                                                    "evidence": {"source": "sheet csv cell B2", "page": None, "cell": "B2", "quote": "12"}}],
         "not_found": []}


def script():
    return [
        tool_call("update_plan", {"items": [{"title": "Read file", "state": "doing", "note": None}, {"title": "Answer", "state": "todo", "note": None}]}, "c1"),
        tool_call("erp_find_project", {"name": "Tower"}, "c2"),
        tool_call("propose_todo", {"description": "Order concrete", "project": "PROJ-1"}, "c3"),
        completion({"content": json.dumps(FINAL)}),
    ]


@pytest.fixture
async def setup(client, dbs, monkeypatch):
    """A signed-in user with Run+Approve on an enabled, configured test agent; the job queue captured instead of run."""
    with respx.mock:
        yield await _setup(client, dbs, monkeypatch)


async def _setup(client, dbs, monkeypatch):
    await seed.run(dbs)
    jobs = []

    async def fake_enqueue(fn, *args):
        jobs.append((fn, args))
    monkeypatch.setattr(queue, "enqueue", fake_enqueue)
    csrf = await login(client, dbs, "worker@friends.test")
    user = (await dbs.execute(select(User).where(User.erp_user == "worker@friends.test"))).scalar_one()
    conn = ModelConnection(name="or", kind="openrouter", base_url="https://openrouter.test/api/v1", api_key_enc=encrypt("sk-test-1234"), key_last4="1234")
    dbs.add(conn); await dbs.flush()
    agent = (await dbs.execute(select(Agent).where(Agent.slug == "platform.document_check"))).scalar_one()
    agent.connection_id, agent.model_id, agent.is_enabled = conn.id, "a/vision", True
    dbs.add(AgentGrant(user_id=user.id, agent_id=agent.id, can_run=True, can_approve=True))
    await dbs.commit()
    return {"csrf": csrf, "user": user, "agent": agent, "jobs": jobs}


async def start(client, s, data=CSV, name="boq.csv", question="Quantity of concrete in Tower?"):
    r = await client.post("/api/v1/agents/platform.document_check/runs", headers=s["csrf"], data={"question": question},
                          files={"file": (name, data, "application/octet-stream")})
    return r


async def test_full_run_happy_path(client, dbs, setup):
    respx.get(f"{ERP}/api/resource/Project").mock(return_value=httpx.Response(200, json={"data": [{"name": "PROJ-1", "project_name": "Tower"}]}))
    llm = respx.post(LLM).mock(side_effect=script())
    r = await start(client, setup)
    assert r.status_code == 202, r.text
    run_id = r.json()["id"]
    (fn, (job_run_id, enc_token)), = setup["jobs"]
    assert fn == "execute_run" and job_run_id == run_id
    await runs.execute(__import__("uuid").UUID(run_id), enc_token)

    run = (await dbs.execute(select(Run))).scalar_one()
    await dbs.refresh(run)
    assert run.status == "awaiting_approval" and run.error_type is None
    assert run.output["answer"] == "Concrete is 12." and run.output["facts"][0]["evidence_verified"] is True
    assert run.cost_usd == Decimal("0.010000") and run.model_id == "a/vision"
    steps = (await dbs.execute(select(RunStep).order_by(RunStep.seq))).scalars().all()
    assert {s.kind for s in steps} == {"file_read", "model_call", "tool_call", "evidence_check"}
    assert all(s.state == "done" for s in steps)
    plan = (await dbs.execute(select(RunPlanItem).order_by(RunPlanItem.seq))).scalars()
    assert [(p.title, p.state) for p in plan] == [("Read file", "done"), ("Answer", "done")]  # the model left two open items; the engine closes them
    assert {t.tool_name for t in (await dbs.execute(select(ToolCall))).scalars()} == {"erp_find_project", "propose_todo"}
    prop = (await dbs.execute(select(ProposedAction))).scalar_one()
    assert prop.status == "pending" and prop.target_doctype == "ToDo" and prop.payload["reference_name"] == "PROJ-1"
    calls = (await dbs.execute(select(LlmCall).order_by(LlmCall.seq))).scalars().all()
    assert len(calls) == 4 and all(c.zdr_enforced for c in calls)
    first = json.loads(llm.calls[0].request.content)
    assert first["provider"]["zdr"] is True and {t["function"]["name"] for t in first["tools"]} == {"update_plan", "erp_find_project", "propose_todo"}
    assert "<untrusted_document>" in json.dumps(first["messages"]) and "B2: 12" in json.dumps(first["messages"])

    # who may see the run
    detail = await client.get(f"/api/v1/runs/{run_id}")
    assert detail.status_code == 200 and detail.json()["status"] == "awaiting_approval" and len(detail.json()["ai_calls"]) == 4
    file_id = detail.json()["files"][0]["id"]
    dl = await client.get(f"/api/v1/runs/{run_id}/files/{file_id}")
    assert dl.status_code == 200 and dl.content == CSV
    # the event stream starts with the current state and ends, because the run has stopped
    async with client.stream("GET", f"/api/v1/runs/{run_id}/events") as ev:
        body = (await ev.aread()).decode()
    assert body.startswith("event: state") and '"status": "awaiting_approval"' in body


async def test_other_users_cannot_see_run_but_admins_can(client, dbs, setup):
    respx.post(LLM).mock(side_effect=script())
    run_id = (await start(client, setup)).json()["id"]
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=client._transport.app), base_url="http://cw.test") as other:
        await login(other, dbs, "other@friends.test")
        assert (await other.get(f"/api/v1/runs/{run_id}")).status_code == 404
        assert (await other.get(f"/api/v1/runs/{run_id}/events")).status_code == 404
        assert (await other.post(f"/api/v1/runs/{run_id}/cancel", headers={"X-CW-CSRF": "x"})).status_code in (403, 404)
        assert (await other.get("/api/v1/runs")).json() == []
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=client._transport.app), base_url="http://cw.test") as adm:
        await login(adm, dbs, "boss@friends.test", admin=True)
        assert (await adm.get(f"/api/v1/runs/{run_id}")).status_code == 200


async def test_write_tool_missing_without_approve_right(client, dbs, setup):
    g = (await dbs.execute(select(AgentGrant))).scalar_one()
    g.can_approve = False
    await dbs.commit()
    llm = respx.post(LLM).mock(side_effect=[completion({"content": json.dumps(FINAL)})])
    await start(client, setup)
    (_, (rid, tok)), = setup["jobs"]
    await runs.execute(__import__("uuid").UUID(rid), tok)
    names = {t["function"]["name"] for t in json.loads(llm.calls[0].request.content)["tools"]}
    assert "propose_todo" not in names and "update_plan" in names
    run = (await dbs.execute(select(Run))).scalar_one()
    await dbs.refresh(run)
    assert run.status == "completed"


async def test_cost_cap_blocks_run_and_is_audited(client, dbs, setup):
    setup["agent"].run_cost_cap_usd = Decimal("0.002")
    await dbs.commit()
    respx.post(LLM).mock(side_effect=script())
    await start(client, setup)
    (_, (rid, tok)), = setup["jobs"]
    await runs.execute(__import__("uuid").UUID(rid), tok)
    run = (await dbs.execute(select(Run))).scalar_one()
    await dbs.refresh(run)
    assert run.status == "blocked" and run.error_type == "budget"
    assert (await dbs.execute(select(AuditEvent).where(AuditEvent.event == "budget_block"))).scalar_one()


async def test_cancel_stops_a_run(client, dbs, setup):
    respx.post(LLM).mock(side_effect=script())
    await start(client, setup)
    (_, (rid, tok)), = setup["jobs"]
    await runs.request_cancel(__import__("uuid").UUID(rid))
    await runs.execute(__import__("uuid").UUID(rid), tok)
    run = (await dbs.execute(select(Run))).scalar_one()
    await dbs.refresh(run)
    assert run.status == "cancelled"


async def test_cancel_a_queued_run_directly(client, dbs, setup):
    rid = (await start(client, setup)).json()["id"]
    r = await client.post(f"/api/v1/runs/{rid}/cancel", headers=setup["csrf"])
    assert r.json()["status"] == "cancelled"


async def test_expired_erp_session_gives_plain_message(client, dbs, setup):
    respx.post(LLM).mock(side_effect=script())
    await start(client, setup)
    (_, (rid, tok)), = setup["jobs"]
    await cwredis.redis().flushdb()  # the user's session is gone
    await runs.execute(__import__("uuid").UUID(rid), tok)
    run = (await dbs.execute(select(Run))).scalar_one()
    await dbs.refresh(run)
    assert run.status == "failed" and run.error_type == "erp_session"


async def test_bad_start_requests(client, dbs, setup):
    bad = await start(client, setup, data=b"MZ" + b"\x00" * 600, name="virus.pdf")
    assert bad.status_code == 422 and bad.json()["detail"]["type"] == "UnsupportedFileType"
    assert (await dbs.execute(select(Run))).scalars().all() == []
    no_q = await client.post("/api/v1/agents/platform.document_check/runs", headers=setup["csrf"], data={"question": ""}, files={"file": ("a.csv", CSV)})
    assert no_q.status_code == 422
    setup["agent"].is_enabled = False
    await dbs.commit()
    assert (await start(client, setup)).status_code == 409
    g = (await dbs.execute(select(AgentGrant))).scalar_one()
    await dbs.delete(g); await dbs.commit()
    assert (await start(client, setup)).status_code == 403


async def test_a_model_run_that_never_wrote_a_plan_gets_one_from_its_steps(client, dbs, setup):
    """FR-AGT-10: the page is never left without a to-do list, even if the model skips update_plan."""
    respx.post(LLM).mock(side_effect=[completion({"content": json.dumps(FINAL)})])
    r = await start(client, setup)
    (fn, (rid, token)), = setup["jobs"]
    await runs.execute(__import__("uuid").UUID(rid), token)
    plan = (await dbs.execute(select(RunPlanItem).order_by(RunPlanItem.seq))).scalars().all()
    assert plan and {p.state for p in plan} == {"done"}


async def test_the_department_runs_list_filters_by_department_and_names_the_agent(client, dbs, setup):
    respx.post(LLM).mock(side_effect=[completion({"content": json.dumps(FINAL)})])
    await start(client, setup)
    (fn, (rid, token)), = setup["jobs"]
    await runs.execute(__import__("uuid").UUID(rid), token)
    dept = (await dbs.execute(select(Department).where(Department.id == setup["agent"].department_id))).scalar_one()
    mine = (await client.get(f"/api/v1/runs?department={dept.slug}")).json()
    assert [r["id"] for r in mine] == [rid] and mine[0]["agent_name_en"] and mine[0]["agent_name_ar"]
    assert (await client.get("/api/v1/runs?department=no-such-department")).json() == []
