"""FR-AGT-11: an agent asks the user a question, the run pauses, the answer resumes it (doc 05 D18)."""

import json
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest
import respx
from sqlalchemy import select

from app.agents import registry
from app.agents.departments.platform.document_check import DocumentCheck
from app.models import Agent, AgentGrant, AuditEvent, Run, RunMessage, RunQuestion
from app.services import maintenance, runs
from tests.helpers import login
from tests.test_runs import CSV, FINAL, LLM, _setup, completion, start, tool_call

SLUG = "platform.ask_test"
OPTIONS = [{"label": "Cubic metre", "value": "m3"}, {"label": "Square metre", "value": "m2"}]


class AskTest(DocumentCheck):
    """The test agent with the question tool switched on."""
    slug = SLUG
    can_ask = True
    names = {"en": "Ask test", "ar": "اختبار السؤال"}


@pytest.fixture
async def asker(client, dbs, monkeypatch):
    inst = AskTest()
    registry._REGISTRY[SLUG] = inst
    try:
        with respx.mock:
            s = await _setup(client, dbs, monkeypatch)
            base = s["agent"]
            agent = (await dbs.execute(select(Agent).where(Agent.slug == SLUG))).scalar_one()  # the seed synced the registered test agent
            agent.is_enabled, agent.connection_id, agent.model_id = True, base.connection_id, "a/vision"
            dbs.add(AgentGrant(user_id=s["user"].id, agent_id=agent.id, can_run=True, can_approve=True))
            await dbs.commit()
            s["ask_agent"] = agent
            yield s
    finally:
        registry._REGISTRY.pop(SLUG, None)


def ask(question="Which unit does 'Item,Qty' use?", options=None, free=True, cid="q1"):
    return tool_call("ask_user", {"question": question, "options": options if options is not None else OPTIONS, "allow_free_text": free}, cid)


async def start_ask(client, s):
    r = await client.post(f"/api/v1/agents/{SLUG}/runs", headers=s["csrf"], data={"question": "Quantity of concrete?"},
                          files={"file": ("boq.csv", CSV, "application/octet-stream")})
    assert r.status_code == 202, r.text
    return r.json()["id"]


async def pause(client, dbs, s, script):
    llm = respx.post(LLM).mock(side_effect=script)
    run_id = await start_ask(client, s)
    (fn, (jid, token)), = s["jobs"]
    s["jobs"].clear()
    assert fn == "execute_run" and jid == run_id
    await runs.execute(uuid.UUID(run_id), token)
    return run_id, token, llm


async def test_run_pauses_at_a_question_and_resumes_with_the_answer(client, dbs, asker):
    run_id, token, llm = await pause(client, dbs, asker, [ask(), completion({"content": json.dumps(FINAL)})])
    run = (await dbs.execute(select(Run))).scalar_one()
    await dbs.refresh(run)
    assert run.status == "awaiting_input" and run.output is None and run.finished_at is None
    assert isinstance(run.state, list) and any(i.get("type") == "function_call_output" for i in run.state)
    q = (await dbs.execute(select(RunQuestion))).scalar_one()
    assert q.status == "open" and q.options == OPTIONS and q.allow_free_text and q.expires_at > datetime.now(timezone.utc) + timedelta(hours=23)
    assert llm.call_count == 1 and "ask_user" in {t["function"]["name"] for t in json.loads(llm.calls[0].request.content)["tools"]}

    snap = (await client.get(f"/api/v1/runs/{run_id}")).json()
    assert snap["status"] == "awaiting_input" and snap["question"]["question"].startswith("Which unit") and snap["question"]["options"] == OPTIONS
    assert [x["status"] for x in snap["questions"]] == ["open"]

    r = await client.post(f"/api/v1/runs/{run_id}/answer", headers=asker["csrf"], json={"option": "m3"})
    assert r.status_code == 202 and r.json()["status"] == "queued"
    (fn, (jid, token2)), = asker["jobs"]
    assert fn == "resume_run" and jid == run_id
    await runs.resume(uuid.UUID(run_id), token2)

    await dbs.refresh(run)
    assert run.status == "completed" and run.state is None and run.output["answer"] == "Concrete is 12."
    assert llm.call_count == 2
    second = json.dumps(json.loads(llm.calls[1].request.content)["messages"])
    assert 'My answer to your question' in second and "Cubic metre (m3)" in second and "Waiting for the user" in second  # the saved turn, then the answer
    await dbs.refresh(q)
    assert q.status == "answered" and q.answer == "Cubic metre (m3)" and q.answered_at is not None
    assert run.cost_usd == Decimal("0.005000")  # both turns counted
    kinds = [(m.role, m.kind) for m in (await dbs.execute(select(RunMessage).order_by(RunMessage.created_at))).scalars()]
    assert kinds == [("agent", "question"), ("user", "answer")]
    events = {e.event for e in (await dbs.execute(select(AuditEvent))).scalars()}
    assert {"question_asked", "question_answered"} <= events


async def test_free_text_answer_and_validation(client, dbs, asker):
    run_id, _, _ = await pause(client, dbs, asker, [ask(options=OPTIONS, free=False)])
    post = lambda body: client.post(f"/api/v1/runs/{run_id}/answer", headers=asker["csrf"], json=body)  # noqa: E731
    assert (await post({})).status_code == 422                      # nothing chosen
    assert (await post({"option": "kg"})).status_code == 422        # not one of the options
    assert (await post({"text": "tonnes"})).status_code == 422      # free text is not allowed for this question
    assert (await post({"option": "m2"})).status_code == 202
    assert (await post({"option": "m2"})).status_code == 409        # already answered, the run is queued now

    asker["jobs"].clear()  # the first run's resume job
    run_id2, _, _ = await pause(client, dbs, asker, [ask(options=[], free=True, cid="q2")])
    ok = await client.post(f"/api/v1/runs/{run_id2}/answer", headers=asker["csrf"], json={"text": "  per piece  "})
    assert ok.status_code == 202
    assert (await dbs.execute(select(RunQuestion).where(RunQuestion.status == "answered", RunQuestion.answer == "per piece"))).scalar_one()


async def test_only_the_owner_can_answer(client, dbs, asker):
    run_id, _, _ = await pause(client, dbs, asker, [ask()])
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=client._transport.app), base_url="http://cw.test") as other:
        csrf = await login(other, dbs, "other@friends.test")
        assert (await other.post(f"/api/v1/runs/{run_id}/answer", headers=csrf, json={"option": "m3"})).status_code == 404
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=client._transport.app), base_url="http://cw.test") as admin:
        csrf = await login(admin, dbs, "admin@friends.test", admin=True)
        assert (await admin.post(f"/api/v1/runs/{run_id}/answer", headers=csrf, json={"option": "m3"})).status_code == 404  # read-only
    assert (await client.post(f"/api/v1/runs/{run_id}/answer", json={"option": "m3"})).status_code == 403  # no CSRF token
    q = (await dbs.execute(select(RunQuestion))).scalar_one()
    await dbs.refresh(q)
    assert q.status == "open"


async def test_an_unanswered_question_expires_and_fails_the_run(client, dbs, asker):
    run_id, _, _ = await pause(client, dbs, asker, [ask()])
    q = (await dbs.execute(select(RunQuestion))).scalar_one()
    q.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    await dbs.commit()
    late = await client.post(f"/api/v1/runs/{run_id}/answer", headers=asker["csrf"], json={"option": "m3"})
    assert late.status_code == 409 and late.json()["detail"]["type"] == "QuestionExpired"

    assert await maintenance.expire_open_questions() == [uuid.UUID(run_id)]
    run = (await dbs.execute(select(Run))).scalar_one()
    await dbs.refresh(run)
    await dbs.refresh(q)
    assert run.status == "failed" and run.error_type == "question_expired" and "24 hours" in run.error_message and run.state is None
    assert q.status == "expired"
    assert await maintenance.expire_open_questions() == []  # nothing left to do


async def test_each_turn_has_its_own_cost_cap(client, dbs, asker):
    asker["ask_agent"].run_cost_cap_usd = Decimal("0.003")  # one call costs 0.0025; two in one turn would break it
    await dbs.commit()
    run_id, _, _ = await pause(client, dbs, asker, [ask(), completion({"content": json.dumps(FINAL)})])
    await client.post(f"/api/v1/runs/{run_id}/answer", headers=asker["csrf"], json={"option": "m3"})
    (_, (_, token)), = asker["jobs"]
    await runs.resume(uuid.UUID(run_id), token)
    run = (await dbs.execute(select(Run))).scalar_one()
    await dbs.refresh(run)
    assert run.status == "completed" and run.cost_usd == Decimal("0.005000")  # over the cap in total, fine per turn (M-16)


async def test_two_questions_in_one_turn_make_one_question(client, dbs, asker):
    def call(cid, text):
        args = json.dumps({"question": text, "options": OPTIONS, "allow_free_text": True})
        return {"id": cid, "type": "function", "function": {"name": "ask_user", "arguments": args}}
    message = {"role": "assistant", "content": None, "tool_calls": [call("a", "One?"), call("b", "Two?")]}
    both = httpx.Response(200, json={"id": "g", "object": "chat.completion", "created": 1, "model": "a/vision", "provider": "Acme",
                                     "usage": {"prompt_tokens": 1, "completion_tokens": 1, "cost": 0.001},
                                     "choices": [{"index": 0, "finish_reason": "tool_calls", "message": message}]})
    await pause(client, dbs, asker, [both])
    qs = (await dbs.execute(select(RunQuestion))).scalars().all()
    assert [q.question for q in qs] == ["One?"]
    assert (await dbs.execute(select(Run))).scalar_one().status == "awaiting_input"


async def test_agents_without_the_flag_get_no_question_tool(client, dbs, asker):
    llm = respx.post(LLM).mock(side_effect=[completion({"content": json.dumps(FINAL)})])
    r = await start(client, asker)  # platform.document_check
    (_, (rid, token)), = asker["jobs"]
    await runs.execute(uuid.UUID(rid), token)
    tools = {t["function"]["name"] for t in json.loads(llm.calls[0].request.content)["tools"]}
    assert r.status_code == 202 and "ask_user" not in tools
