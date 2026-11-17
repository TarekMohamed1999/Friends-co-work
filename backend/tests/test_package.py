"""Approving a package of proposals in order, with $ref between them (doc 05 flow 4.3)."""

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import respx
from sqlalchemy import select

from app.models import AuditEvent, ProposedAction, Run
from tests.helpers import ERP
from tests.test_runs import setup  # noqa: F401


async def make_package(dbs, s, n=3, refs=True):
    run = Run(agent_id=s["agent"].id, department_id=s["agent"].department_id, user_id=s["user"].id, status="awaiting_approval")
    dbs.add(run)
    await dbs.flush()
    ids = []
    for i in range(n):
        p = ProposedAction(run_id=run.id, package_run_id=run.id, position=i + 1, user_id=s["user"].id, agent_id=s["agent"].id, action="insert_draft",
                           target_doctype="ToDo", payload={"doctype": "ToDo", "description": f"step {i + 1}", "status": "Open", "allocated_to": None,
                                                           **({"reference_name": f"$ref:{ids[-1]}"} if refs and ids else {})},
                           depends_on=ids[-1] if refs and ids else None, preview={}, status="pending",
                           expires_at=datetime.now(timezone.utc) + timedelta(days=3))
        dbs.add(p)
        await dbs.flush()
        ids.append(p.id)
    await dbs.commit()
    return run.id, ids


def names(*xs):
    it = iter(xs)
    return lambda request: httpx.Response(200, json={"data": {"name": next(it)}})


async def test_package_runs_in_order_and_resolves_references(client, dbs, setup):
    rid, ids = await make_package(dbs, setup)
    route = respx.post(f"{ERP}/api/resource/ToDo").mock(side_effect=names("TD-1", "TD-2", "TD-3"))
    r = await client.post(f"/api/v1/runs/{rid}/package/approve", headers=setup["csrf"])
    assert r.status_code == 200, r.text
    assert [e["result_name"] for e in r.json()["executed"]] == ["TD-1", "TD-2", "TD-3"] and r.json()["failed"] is None and r.json()["remaining"] == 0
    bodies = [c.request.content.decode() for c in route.calls]
    assert '"reference_name":"TD-1"' in bodies[1].replace(" ", "") and '"reference_name":"TD-2"' in bodies[2].replace(" ", "")
    dbs.expire_all()
    assert (await dbs.get(Run, rid)).status == "completed"
    assert (await dbs.execute(select(AuditEvent).where(AuditEvent.event == "package_approved"))).scalars().first() is not None


async def test_first_failure_stops_and_a_rerun_skips_what_ran(client, dbs, setup):
    rid, ids = await make_package(dbs, setup)
    calls = []

    def flaky(request):
        calls.append(1)
        if len(calls) == 2:
            return httpx.Response(417, json={"exc_type": "ValidationError", "_server_messages": '["[\\"No good\\"]"]'})
        return httpx.Response(200, json={"data": {"name": f"TD-{len(calls)}"}})
    respx.post(f"{ERP}/api/resource/ToDo").mock(side_effect=flaky)
    r = await client.post(f"/api/v1/runs/{rid}/package/approve", headers=setup["csrf"])
    body = r.json()
    assert r.status_code == 200 and len(body["executed"]) == 1 and body["failed"]["id"] == str(ids[1]) and body["remaining"] == 2
    dbs.expire_all()
    assert [(await dbs.get(ProposedAction, i)).status for i in ids] == ["executed", "failed", "pending"]
    assert (await dbs.get(ProposedAction, ids[1])).payload is not None  # kept, so the step can be tried again
    assert (await dbs.get(Run, rid)).status == "awaiting_approval"

    r = await client.post(f"/api/v1/runs/{rid}/package/approve", headers=setup["csrf"])
    assert [e["result_name"] for e in r.json()["executed"]] == ["TD-3", "TD-4"] and r.json()["remaining"] == 0
    assert len(calls) == 4  # the executed first step was not written again


async def test_double_click_writes_each_step_once(client, dbs, setup):
    rid, _ = await make_package(dbs, setup, n=2, refs=False)
    route = respx.post(f"{ERP}/api/resource/ToDo").mock(side_effect=names("TD-1", "TD-2", "TD-3", "TD-4"))
    rs = await asyncio.gather(*[client.post(f"/api/v1/runs/{rid}/package/approve", headers=setup["csrf"]) for _ in range(2)])
    assert route.call_count == 2 and all(r.status_code in (200, 409) for r in rs)


async def test_superseded_steps_are_skipped_and_a_stranger_gets_404(client, dbs, setup):
    rid, ids = await make_package(dbs, setup, n=2, refs=False)
    (await dbs.get(ProposedAction, ids[0])).status = "superseded"
    await dbs.commit()
    route = respx.post(f"{ERP}/api/resource/ToDo").mock(side_effect=names("TD-1"))
    r = await client.post(f"/api/v1/runs/{rid}/package/approve", headers=setup["csrf"])
    assert route.call_count == 1 and len(r.json()["executed"]) == 1
    assert (await client.post("/api/v1/runs/not-an-id/package/approve", headers=setup["csrf"])).status_code == 404
