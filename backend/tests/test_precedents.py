"""Learning from previous runs (M-70): an approved, pushed template leaves its final breakdown in the Inventory as a precedent the librarian can find later."""

import uuid

import httpx
import respx
from sqlalchemy import select

from app.models import Agent, InventoryChunk, InventoryDocument
from app.services import inventory as inv
from app.services import runs
from tests.helpers_inventory import EMB, embeddings_handler, fake_vec
from tests.test_push import CREATE, DRAFT, pushrun  # noqa: F401  (pushrun is a fixture)


async def switch_on(dbs, s):
    from app.models import Department, DepartmentMember
    dept = (await dbs.execute(select(Department).where(Department.slug == "tender"))).scalar_one()
    dbs.add(DepartmentMember(user_id=s["user"].id, department_id=dept.id))
    a = (await dbs.execute(select(Agent).where(Agent.slug == "tender.indexer"))).scalar_one()
    a.is_enabled, a.connection_id, a.model_id = True, s["agent"].connection_id, "a/vision"
    await dbs.commit()
    respx.post(EMB).mock(side_effect=embeddings_handler)


async def push(client, s, numbers, confirmed=True):
    return await client.post(f"/api/v1/runs/{s['run']}/push", headers=s["csrf"], json={"numbers": numbers, "approved": False, "confirmed": confirmed})


async def test_a_pushed_template_with_a_breakdown_becomes_a_precedent_that_can_be_found(client, dbs, pushrun):  # noqa: F811
    await switch_on(dbs, pushrun)
    respx.post(CREATE).mock(return_value=httpx.Response(200, json={"message": {"name": "WIT-1"}}))
    respx.post(DRAFT).mock(return_value=httpx.Response(200, json={"message": {"name": "WIT-2"}}))
    r = await push(client, pushrun, ["1", "2"])
    assert r.status_code == 200, r.text
    docs = (await dbs.execute(select(InventoryDocument))).scalars().all()
    assert [(d.doc_type, d.source, d.title, d.status) for d in docs] == [("approved_breakdown", "run", "حفر للاساسات", "queued")]  # only the one with a breakdown (2 is name-only)
    assert "Sand x 2.5" in docs[0].meta["text"] and "حفر للاساسات" in docs[0].meta["text"] and docs[0].meta["template"] == "WIT-1"
    (fn, (rid, token)), = pushrun["jobs"]  # the indexing run is queued with the pusher's own token
    assert fn == "execute_run"
    pushrun["jobs"].clear()
    await runs.execute(uuid.UUID(rid), token)
    await dbs.refresh(docs[0])
    assert docs[0].status == "ready" and docs[0].chunk_count == 1
    from app.models import Department
    dept = (await dbs.execute(select(Department).where(Department.slug == "tender"))).scalar_one()
    hits = await inv.search_chunks(dbs, dept.id, fake_vec("حفر للاساسات Sand"), ["approved_breakdown"])
    assert hits and "Approved breakdown" in hits[0]["text"]  # a later run can find it
    # pushing again does not record it twice
    await push(client, pushrun, ["1", "2"])
    assert len((await dbs.execute(select(InventoryDocument))).scalars().all()) == 1


async def test_nothing_is_recorded_while_the_inventory_is_off(client, dbs, pushrun):  # noqa: F811
    respx.post(CREATE).mock(return_value=httpx.Response(200, json={"message": {"name": "WIT-1"}}))
    await push(client, pushrun, ["1"])  # the indexer is not switched on
    assert (await dbs.execute(select(InventoryDocument))).scalars().all() == [] and not pushrun["jobs"]


async def test_nothing_is_recorded_when_the_erp_refuses_the_template(client, dbs, pushrun):  # noqa: F811
    await switch_on(dbs, pushrun)
    respx.post(CREATE).mock(return_value=httpx.Response(417, json={"exc_type": "ValidationError", "message": "refused"}))
    await push(client, pushrun, ["1"])
    assert (await dbs.execute(select(InventoryDocument))).scalars().all() == [] and (await dbs.execute(select(InventoryChunk))).scalars().all() == []


async def test_a_precedent_can_be_turned_off_or_deleted_by_the_pusher(client, dbs, pushrun):  # noqa: F811
    await switch_on(dbs, pushrun)
    respx.post(CREATE).mock(return_value=httpx.Response(200, json={"message": {"name": "WIT-1"}}))
    await push(client, pushrun, ["1"])
    doc = (await dbs.execute(select(InventoryDocument))).scalar_one()
    assert (await client.patch(f"/api/v1/inventory/{doc.id}", headers=pushrun["csrf"], json={"enabled": False})).status_code == 200
    assert (await client.patch(f"/api/v1/inventory/{doc.id}", headers=pushrun["csrf"], json={"doc_type": "other"})).status_code == 422  # an approved breakdown keeps its type
    assert (await client.delete(f"/api/v1/inventory/{doc.id}", headers=pushrun["csrf"])).status_code == 200
