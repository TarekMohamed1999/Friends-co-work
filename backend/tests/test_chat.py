"""The Tender chat: a message becomes one run of the orchestrator agent, which can only route (list, start, report). It never reaches the ERP and never says a price."""

import json
import uuid

import httpx
import pytest
import respx
from sqlalchemy import select

from app.agents import registry
from app.agents.departments.tender.chat import TenderChat, report_of
from app.models import Agent, AgentGrant, Conversation, DepartmentMember, Message, Run, RunFile
from app.services import runs
from tests.test_pause_resume import LLM
from tests.test_runs import _setup, completion, tool_call

DEPT = "tender"


async def _on(dbs, s, slug, grant=True, enabled=True):
    a = (await dbs.execute(select(Agent).where(Agent.slug == slug))).scalar_one()
    a.is_enabled, a.connection_id, a.model_id = enabled, s["agent"].connection_id, "a/vision"
    if grant:
        dbs.add(AgentGrant(user_id=s["user"].id, agent_id=a.id, can_run=True, can_approve=False))
    return a


@pytest.fixture
async def chat(client, dbs, monkeypatch):
    with respx.mock:
        s = await _setup(client, dbs, monkeypatch)
        from app.models import Department
        dept = (await dbs.execute(select(Department).where(Department.slug == DEPT))).scalar_one()
        dbs.add(DepartmentMember(user_id=s["user"].id, department_id=dept.id))
        await _on(dbs, s, "tender.orchestrator", grant=False)
        await _on(dbs, s, "tender.boq_to_tender")
        await _on(dbs, s, "tender.breakdown_engineer")
        await dbs.commit()
        s["dept"] = dept
        yield s


async def say(client, s, text, conv=None, file=None):
    data = {"message": text, **({"conversation_id": conv} if conv else {})}
    r = await client.post(f"/api/v1/departments/{DEPT}/chat", headers=s["csrf"], data=data, files={"file": file} if file else None)
    return r


async def turn(client, s, text, **kw):
    r = await say(client, s, text, **kw)
    assert r.status_code == 202, r.text
    (_, (rid, token)), = s["jobs"]
    s["jobs"].clear()
    await runs.execute(uuid.UUID(rid), token)
    return r.json(), token


async def test_a_message_creates_a_conversation_and_a_chat_run_and_the_reply_comes_from_its_output(client, dbs, chat):
    llm = respx.post(LLM).mock(side_effect=[completion({"content": json.dumps({"answer": "I can read a BOQ, match templates and price items."})})])
    body, _ = await turn(client, chat, "what can you do?")
    conv = (await client.get(f"/api/v1/conversations/{body['conversation_id']}")).json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant"]
    assert conv["messages"][1]["content"] == "I can read a BOQ, match templates and price items." and conv["messages"][1]["status"] == "completed"
    run = await dbs.get(Run, uuid.UUID(body["run_id"]))
    assert run.conversation_id == uuid.UUID(body["conversation_id"]) and llm.call_count == 1
    assert [c["title"] for c in (await client.get(f"/api/v1/conversations?dept={DEPT}")).json()] == ["what can you do?"]


async def test_only_the_last_twenty_messages_go_to_the_model(client, dbs, chat):
    r = await say(client, chat, "first")
    cid = r.json()["conversation_id"]
    chat["jobs"].clear()
    for i in range(14):  # 15 user messages: the history of the next turn is the 20 newest of what exists
        dbs.add(Message(conversation_id=uuid.UUID(cid), role="user", content=f"m{i}"))
    await dbs.commit()
    r2 = await say(client, chat, "last", conv=cid)
    run = await dbs.get(Run, uuid.UUID(r2.json()["run_id"]))
    assert len(run.input_fields["history"]) <= 20 and run.input_fields["message"] == "last"


async def test_with_no_runnable_agent_the_chat_answers_409_and_never_calls_the_model(client, dbs, chat):
    for slug in ("tender.boq_to_tender", "tender.breakdown_engineer"):
        a = (await dbs.execute(select(Agent).where(Agent.slug == slug))).scalar_one()
        a.is_enabled = False
    await dbs.commit()
    llm = respx.post(LLM).mock(return_value=completion({"content": "{}"}))
    r = await say(client, chat, "hello")
    assert r.status_code == 409 and r.json()["detail"]["type"] == "NoAgents" and llm.call_count == 0 and not chat["jobs"]


async def test_a_chat_that_is_not_switched_on_says_so(client, dbs, chat):
    a = (await dbs.execute(select(Agent).where(Agent.slug == "tender.orchestrator"))).scalar_one()
    a.is_enabled = False
    await dbs.commit()
    r = await say(client, chat, "hello")
    assert r.status_code == 409 and r.json()["detail"]["type"] == "ChatNotReady"
    page = (await client.get(f"/api/v1/departments/{DEPT}")).json()
    assert page["chat_enabled"] is True and page["chat_ready"] is False


async def test_start_agent_starts_the_users_own_run_with_the_attached_file_copied(client, dbs, chat):
    respx.post(LLM).mock(side_effect=[
        tool_call("start_agent", {"slug": "tender.boq_to_tender", "fields": [{"key": "tender", "value": "TND-9"}], "use_attached_file": True}, "c1"),
        completion({"content": json.dumps({"answer": "Started BOQ to Tender on your file."})})])
    body, token = await turn(client, chat, "price this BOQ", file=("boq.csv", b"a,b\n1,2\n", "application/octet-stream"))
    started = (await dbs.execute(select(Run).where(Run.conversation_id == uuid.UUID(body["conversation_id"])))).scalars().all()
    pipeline = next(r for r in started if r.id != uuid.UUID(body["run_id"]))
    assert pipeline.user_id == chat["user"].id and pipeline.input_fields["tender"] == "TND-9" and pipeline.input_fields["file"] == "boq.csv" and pipeline.status == "queued"
    files = (await dbs.execute(select(RunFile).where(RunFile.run_id == pipeline.id))).scalars().all()
    assert len(files) == 1 and files[0].filename == "boq.csv"
    (fn, (rid, tok)), = chat["jobs"]  # the started run is queued with the user's own token
    assert fn == "execute_run" and rid == str(pipeline.id) and tok == token
    conv = (await client.get(f"/api/v1/conversations/{body['conversation_id']}")).json()
    assert [x["run_id"] for x in conv["messages"][1]["runs"]] == [str(pipeline.id)]


async def test_start_agent_refuses_what_the_user_may_not_run(client, dbs, chat):
    a = (await dbs.execute(select(Agent).where(Agent.slug == "tender.breakdown_engineer"))).scalar_one()
    g = (await dbs.execute(select(AgentGrant).where(AgentGrant.agent_id == a.id))).scalar_one()
    await dbs.delete(g)
    await dbs.commit()
    replies = []

    def model(request):
        replies.append(1)
        n = len(replies)
        calls = [("tender.breakdown_engineer", [{"key": "lines", "value": "x"}]), ("platform.document_check", []), ("tender.boq_to_tender", [])]
        if n <= len(calls):
            slug, fields = calls[n - 1]
            return tool_call("start_agent", {"slug": slug, "fields": fields, "use_attached_file": False}, f"c{n}")
        return completion({"content": json.dumps({"answer": "I could not start those."})})
    respx.post(LLM).mock(side_effect=model)
    body, _ = await turn(client, chat, "do things")
    others = (await dbs.execute(select(Run).where(Run.conversation_id == uuid.UUID(body["conversation_id"]), Run.id != uuid.UUID(body["run_id"])))).scalars().all()
    assert others == []  # no grant, another department's agent, and a missing required file: nothing started
    assert not chat["jobs"]


async def test_run_report_whitelists_what_it_tells_and_never_leaks_prices(client, dbs, chat):
    leak = {"answer": "3 of 4 items have a recent price", "items": [{"item_label": "SECRET-SUPPLIER-ACME", "rate": 123.45, "docs": ["PINV-LEAK"]}], "counts": {"lines": 4, "priced": 3, "note": "x"},
            "steps": [{"agent": "tender.pricing", "status": "done", "run_id": "r", "message": "PINV-LEAK"}]}
    agent = (await dbs.execute(select(Agent).where(Agent.slug == "tender.pricing"))).scalar_one()
    run = Run(agent_id=agent.id, department_id=agent.department_id, user_id=chat["user"].id, status="completed", output=leak, summary="Pricing · 4 items")
    dbs.add(run)
    await dbs.commit()
    rep = json.dumps(report_of(run), ensure_ascii=False)
    assert "SECRET-SUPPLIER" not in rep and "123.45" not in rep and "PINV-LEAK" not in rep and '"priced": 3' in rep and "note" not in rep
    respx.post(LLM).mock(side_effect=[tool_call("run_report", {"run_id": str(run.id)}, "c1"), completion({"content": json.dumps({"answer": "3 of 4 items have a recent price."})})])
    body, _ = await turn(client, chat, "how is the pricing?")
    sent = json.dumps([json.loads(c.request.content) for c in respx.calls if str(c.request.url) == LLM], ensure_ascii=False)
    assert "SECRET-SUPPLIER" not in sent and "123.45" not in sent  # the model never saw them


async def test_another_users_run_is_not_reported_and_a_conversation_is_private(client, dbs, chat):
    from app.models import User as U
    stranger = U(erp_user="x@friends.test", full_name="x")
    dbs.add(stranger)
    await dbs.flush()
    agent = (await dbs.execute(select(Agent).where(Agent.slug == "tender.pricing"))).scalar_one()
    run = Run(agent_id=agent.id, department_id=agent.department_id, user_id=stranger.id, status="completed", output={"answer": "SECRET"}, summary="s")
    conv = Conversation(user_id=stranger.id, department_id=chat["dept"].id, title="theirs")
    dbs.add_all([run, conv])
    await dbs.commit()
    respx.post(LLM).mock(side_effect=[tool_call("run_report", {"run_id": str(run.id)}, "c1"), completion({"content": json.dumps({"answer": "No such run."})})])
    await turn(client, chat, "report that run")
    assert "SECRET" not in json.dumps([json.loads(c.request.content) for c in respx.calls if str(c.request.url) == LLM][-1])
    assert (await client.get(f"/api/v1/conversations/{conv.id}")).status_code == 404
    assert (await say(client, chat, "hi", conv=str(conv.id))).status_code == 404


def test_the_chat_has_no_erp_methods_and_does_not_read_files_into_its_prompt():
    d = TenderChat()
    assert d.erp_read_methods == {"contracting.contracting.api.external.v1.list_tenders"} and not d.erp_write_methods and not d.write_tools and d.reads_files is False
    assert registry.get("tender.orchestrator").kind == "orchestrator"


async def test_the_model_gets_the_agents_and_recent_runs_in_the_message_so_it_need_not_call_a_tool_to_answer(client, dbs, chat):
    agent = (await dbs.execute(select(Agent).where(Agent.slug == "tender.boq_to_tender"))).scalar_one()
    dbs.add(Run(agent_id=agent.id, department_id=agent.department_id, user_id=chat["user"].id, status="completed", summary="BOQ to Tender · 12 lines"))
    await dbs.commit()
    llm = respx.post(LLM).mock(side_effect=[completion({"content": json.dumps({"answer": "Your last run was BOQ to Tender."})})])
    await turn(client, chat, "what was my last run?")
    sent = json.dumps(json.loads(llm.calls[0].request.content), ensure_ascii=False)
    assert "What you can use now" in sent and "BOQ to Tender · 12 lines" in sent and "BOQ breakdown engineer" in sent
    assert "Never answer" in sent and "find_tenders looks up Tenders" in sent


TENDERS = "https://erp.test/api/method/contracting.contracting.api.external.v1.list_tenders"


async def test_find_tenders_reads_as_the_user_and_returns_no_amounts(client, dbs, chat):
    from tests.helpers import ERP
    rows = [{"name": "TND-2026-00007", "project_name": "Tower", "project_tender": "PT-1", "status": "Submitted", "tender_version": 2, "modified": "2026-11-16 10:00:00",
             "total_direct_cost": 9999111.0, "tender_final_cost": 8888222.0, "sell_amount": 7777333.0}]
    route = respx.get(f"{ERP}/api/method/contracting.contracting.api.external.v1.list_tenders").mock(return_value=httpx.Response(200, json={"message": {"data": rows}}))
    llm = respx.post(LLM).mock(side_effect=[tool_call("find_tenders", {"search": "", "limit": 3}, "c1"), completion({"content": json.dumps({"answer": "The latest is TND-2026-00007 (Tower), submitted."})})])
    body, _ = await turn(client, chat, "what is the last tender?")
    assert route.call_count == 1 and "sid=SID-worker@friends.test" in route.calls[0].request.headers["cookie"]  # the user's own ERP session
    sent = json.dumps([json.loads(c.request.content) for c in llm.calls], ensure_ascii=False)
    assert "TND-2026-00007" in sent and "9999111" not in sent and "8888222" not in sent and "7777333" not in sent  # the model never sees an amount
    conv = (await client.get(f"/api/v1/conversations/{body['conversation_id']}")).json()
    assert "TND-2026-00007" in conv["messages"][1]["content"]


def test_an_empty_answer_is_not_a_valid_reply():
    import pytest as _p
    from app.agents.departments.tender.chat import ChatReply
    with _p.raises(Exception):
        ChatReply(answer="")
