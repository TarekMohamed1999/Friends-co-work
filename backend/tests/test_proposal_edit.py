"""FR-AGT-08 / D23: the runner edits declared fields of a pending proposal before approving; nothing else can change."""

import httpx
import respx
from sqlalchemy import select

from app.models import AuditEvent, ProposedAction
from tests.helpers import ERP
from tests.test_proposals import make_proposal, reload
from tests.test_runs import setup  # noqa: F401


async def declare(dbs, pid, editable=("description",)):
    p = await dbs.get(ProposedAction, pid)
    p.preview = {"title": "ToDo", "editable": list(editable), "fields": [{"label": "Description", "value": "Order concrete", "key": "description"}]}
    await dbs.commit()


async def test_an_edit_changes_only_a_declared_field_and_the_approval_sends_it(client, dbs, setup):
    pid, _ = await make_proposal(dbs, setup)
    await declare(dbs, pid)
    r = await client.patch(f"/api/v1/proposals/{pid}", headers=setup["csrf"], json={"fields": {"description": "  Order 12 m3 of concrete  "}})
    assert r.status_code == 200, r.text
    assert r.json()["preview"]["fields"][0]["value"] == "Order 12 m3 of concrete" and r.json()["preview"]["edited"] is True
    route = respx.post(f"{ERP}/api/resource/ToDo").mock(return_value=httpx.Response(200, json={"data": {"name": "TD-1"}}))
    assert (await client.post(f"/api/v1/proposals/{pid}/approve", headers=setup["csrf"])).status_code == 200
    assert b"Order 12 m3 of concrete" in route.calls[0].request.content
    assert (await dbs.execute(select(AuditEvent).where(AuditEvent.event == "proposal_edited"))).scalars().first() is not None


async def test_undeclared_fields_empty_values_and_handled_proposals_are_refused(client, dbs, setup):
    pid, _ = await make_proposal(dbs, setup)
    await declare(dbs, pid)
    url = f"/api/v1/proposals/{pid}"
    assert (await client.patch(url, headers=setup["csrf"], json={"fields": {"allocated_to": "someone@else"}})).status_code == 422  # not editable
    assert (await client.patch(url, headers=setup["csrf"], json={"fields": {"description": "   "}})).status_code == 422
    assert (await client.patch(url, headers=setup["csrf"], json={"fields": {"description": "x" * 1001}})).status_code == 422
    p = await reload(dbs, ProposedAction, pid)
    assert p.payload["allocated_to"] is None and p.payload["description"] == "Order concrete"  # nothing changed
    await client.post(f"/api/v1/proposals/{pid}/reject", headers=setup["csrf"], json={})
    assert (await client.patch(url, headers=setup["csrf"], json={"fields": {"description": "late"}})).status_code == 409


async def test_a_proposal_that_declares_nothing_cannot_be_edited(client, dbs, setup):
    pid, _ = await make_proposal(dbs, setup)
    assert (await client.patch(f"/api/v1/proposals/{pid}", headers=setup["csrf"], json={"fields": {"description": "x"}})).status_code == 422
