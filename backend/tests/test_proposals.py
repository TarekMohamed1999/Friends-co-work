import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import respx
from sqlalchemy import select

from app.models import AgentGrant, AuditEvent, ProposedAction, Run
from app.services import proposals
from tests.helpers import ERP, login
from tests.test_runs import setup  # noqa: F401 - fixture: signed-in user with Run+Approve on a configured agent


async def make_proposal(dbs, s, action="insert_draft", status="pending", expires_in=timedelta(days=3), payload=None, name=None, status_run="awaiting_approval"):
    run = Run(agent_id=s["agent"].id, department_id=s["agent"].department_id, user_id=s["user"].id, status=status_run)
    dbs.add(run)
    await dbs.flush()
    p = ProposedAction(run_id=run.id, user_id=s["user"].id, agent_id=s["agent"].id, action=action, target_doctype="ToDo", target_name=name,
                       payload=payload or {"doctype": "ToDo", "description": "Order concrete", "status": "Open", "allocated_to": None},
                       preview={"title": "ToDo", "fields": []}, status=status, expires_at=datetime.now(timezone.utc) + expires_in)
    dbs.add(p)
    await dbs.commit()
    return p.id, run.id


async def reload(dbs, model, id_):
    dbs.expire_all()
    return await dbs.get(model, id_)


async def test_approve_writes_a_draft_as_the_user(client, dbs, setup):
    pid, rid = await make_proposal(dbs, setup)
    route = respx.post(f"{ERP}/api/resource/ToDo").mock(return_value=httpx.Response(200, json={"data": {"name": "TD-1"}}))
    r = await client.post(f"/api/v1/proposals/{pid}/approve", headers=setup["csrf"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "executed" and body["result_name"] == "TD-1" and body["erp_link"].endswith("/app/todo/TD-1")
    sent = route.calls[0].request
    assert sent.headers["cookie"] == "sid=SID-worker@friends.test"  # the user's own session
    assert b'"allocated_to":"worker@friends.test"' in sent.content.replace(b" ", b"")
    p = await reload(dbs, ProposedAction, pid)
    assert p.payload is None and p.status == "executed"
    assert (await reload(dbs, Run, rid)).status == "completed"
    assert (await dbs.execute(select(AuditEvent).where(AuditEvent.event == "proposal_approved"))).scalars().first() is not None


async def test_double_approve_writes_once(client, dbs, setup):
    pid, _ = await make_proposal(dbs, setup)
    route = respx.post(f"{ERP}/api/resource/ToDo").mock(return_value=httpx.Response(200, json={"data": {"name": "TD-1"}}))
    rs = await asyncio.gather(*[client.post(f"/api/v1/proposals/{pid}/approve", headers=setup["csrf"]) for _ in range(2)])
    assert sorted(r.status_code for r in rs) == [200, 409]
    assert route.call_count == 1


async def test_reject_writes_nothing_and_keeps_the_note(client, dbs, setup):
    pid, rid = await make_proposal(dbs, setup)
    route = respx.post(f"{ERP}/api/resource/ToDo").mock(return_value=httpx.Response(200, json={"data": {"name": "X"}}))
    r = await client.post(f"/api/v1/proposals/{pid}/reject", headers=setup["csrf"], json={"note": "wrong project"})
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert route.call_count == 0
    p = await reload(dbs, ProposedAction, pid)
    assert p.decision_note == "wrong project" and p.payload is None
    assert (await reload(dbs, Run, rid)).status == "completed"
    assert (await client.post(f"/api/v1/proposals/{pid}/approve", headers=setup["csrf"])).status_code == 409


async def test_erp_error_marks_failed(client, dbs, setup):
    pid, _ = await make_proposal(dbs, setup)
    respx.post(f"{ERP}/api/resource/ToDo").mock(return_value=httpx.Response(417, json={"exception": "frappe.ValidationError: bad", "_server_messages": ""}))
    r = await client.post(f"/api/v1/proposals/{pid}/approve", headers=setup["csrf"])
    assert r.status_code in (409, 422)
    p = await reload(dbs, ProposedAction, pid)
    assert p.status == "failed" and p.erp_error


async def test_update_after_the_document_changed_fails_without_writing(client, dbs, setup):
    pid, _ = await make_proposal(dbs, setup, action="update_draft", name="TD-9", payload={"description": "x"})
    p = await dbs.get(ProposedAction, pid)
    p.base_modified = datetime(2026, 1, 1, tzinfo=timezone.utc)
    await dbs.commit()
    respx.get(f"{ERP}/api/resource/ToDo/TD-9").mock(return_value=httpx.Response(200, json={"data": {"docstatus": 0, "modified": "2026-02-02 10:00:00"}}))
    put = respx.put(f"{ERP}/api/resource/ToDo/TD-9").mock(return_value=httpx.Response(200, json={"data": {}}))
    r = await client.post(f"/api/v1/proposals/{pid}/approve", headers=setup["csrf"])
    assert r.status_code == 409 and put.call_count == 0
    assert (await reload(dbs, ProposedAction, pid)).status == "failed"


async def test_expired_proposal_cannot_be_approved(client, dbs, setup):
    pid, rid = await make_proposal(dbs, setup, expires_in=timedelta(days=-1))
    route = respx.post(f"{ERP}/api/resource/ToDo").mock(return_value=httpx.Response(200, json={"data": {"name": "X"}}))
    assert (await client.post(f"/api/v1/proposals/{pid}/approve", headers=setup["csrf"])).status_code == 409
    assert route.call_count == 0 and (await reload(dbs, ProposedAction, pid)).status == "expired"


async def test_cron_expires_old_proposals(dbs, setup):
    pid, rid = await make_proposal(dbs, setup, expires_in=timedelta(days=-1))
    assert await proposals.expire_due(dbs) == 1
    assert (await reload(dbs, ProposedAction, pid)).status == "expired"
    assert (await reload(dbs, Run, rid)).status == "completed"


async def test_approve_needs_the_approve_right(client, dbs, setup):
    pid, _ = await make_proposal(dbs, setup)
    g = (await dbs.execute(select(AgentGrant))).scalar_one()
    g.can_approve = False
    await dbs.commit()
    assert (await client.post(f"/api/v1/proposals/{pid}/approve", headers=setup["csrf"])).status_code == 403
    assert (await reload(dbs, ProposedAction, pid)).status == "pending"


async def test_only_the_runner_sees_and_approves_admin_may_only_reject(client, dbs, setup):
    pid, _ = await make_proposal(dbs, setup)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=client._transport.app), base_url="http://cw.test") as other:
        h = await login(other, dbs, "other@friends.test")
        assert (await other.get("/api/v1/proposals")).json() == []
        assert (await other.post(f"/api/v1/proposals/{pid}/approve", headers=h)).status_code == 404
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=client._transport.app), base_url="http://cw.test") as adm:
        h = await login(adm, dbs, "boss@friends.test", admin=True)
        assert (await adm.post(f"/api/v1/proposals/{pid}/approve", headers=h)).status_code == 403
        assert (await adm.post(f"/api/v1/proposals/{pid}/reject", headers=h, json={})).status_code == 200
    assert (await reload(dbs, ProposedAction, pid)).status == "rejected"


async def test_list_and_me_pending_count(client, dbs, setup):
    await make_proposal(dbs, setup)
    await make_proposal(dbs, setup, status="executed")
    assert len((await client.get("/api/v1/proposals?status=pending")).json()) == 1
    assert (await client.get("/api/v1/me")).json()["pending_proposals"] == 1
