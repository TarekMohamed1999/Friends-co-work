import httpx
import pytest
import respx
from sqlalchemy import select

from app.core import redis as cwredis
from app.main import app
from app.models import Agent, AuditEvent, Department, User
from app.services import seed
from tests.helpers import login


@pytest.fixture
async def seeded(dbs):
    await seed.run(dbs)


def admin_routes():
    out = []
    for r in app.routes:
        if getattr(r, "path", "").startswith("/api/v1/admin"):
            for m in r.methods - {"HEAD", "OPTIONS"}:
                out.append((m, r.path))
    return sorted(out)


def fill(path: str) -> str:
    import re
    return re.sub(r"\{\w+\}", "00000000-0000-0000-0000-000000000000", path)


def test_there_are_admin_routes_to_check():
    assert len(admin_routes()) >= 9


@respx.mock
@pytest.mark.parametrize("method,path", admin_routes())
async def test_every_admin_route_is_403_for_non_admins_and_401_when_signed_out(client, dbs, method, path):
    anon = await client.request(method, fill(path), json={})
    assert anon.status_code == 401
    csrf = await login(client, dbs, "plain@friends.test")
    r = await client.request(method, fill(path), json={}, headers=csrf)
    assert r.status_code == 403, f"{method} {path} -> {r.status_code}"


@respx.mock
async def test_departments_only_for_members_and_direct_url_is_403(client, dbs, seeded):
    admin_csrf = await login(client, dbs, "boss@friends.test", admin=True)
    uid = (await client.get("/api/v1/admin/users")).json()[0]["id"]
    # register a normal user, give them only Tender
    r = await client.post("/api/v1/admin/users", json={"erp_user": "eng@friends.test"}, headers=admin_csrf)
    assert r.status_code == 201
    eid = r.json()["id"]
    assert (await client.put(f"/api/v1/admin/users/{eid}/access", json={"departments": ["tender"]}, headers=admin_csrf)).status_code == 200
    assert len((await client.get("/api/v1/departments")).json()) == 13  # admin sees all, incl. platform
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://cw.test") as other:
        await login(other, dbs, "eng@friends.test")
        mine = [d["slug"] for d in (await other.get("/api/v1/departments")).json()]
        assert mine == ["tender"]
        assert (await other.get("/api/v1/departments/tender")).status_code == 200
        assert (await other.get("/api/v1/departments/finance")).status_code == 403
        assert (await other.get("/api/v1/departments/nope")).status_code == 404
        page = (await other.get("/api/v1/departments/tender")).json()
        assert page["agents"] == [] and page["chat_enabled"] is False  # blank page until agents arrive
        assert (await other.get("/api/v1/me")).json()["has_access"] is True
    assert uid


@respx.mock
async def test_grants_approve_implies_run_and_needs_department(client, dbs, seeded):
    csrf = await login(client, dbs, "boss@friends.test", admin=True)
    uid = (await client.post("/api/v1/admin/users", json={"erp_user": "a@friends.test"}, headers=csrf)).json()["id"]
    bad = await client.put(f"/api/v1/admin/users/{uid}/access", headers=csrf,
                           json={"departments": ["tender"], "grants": [{"agent": "platform.document_check"}]})
    assert bad.status_code == 422
    ok = await client.put(f"/api/v1/admin/users/{uid}/access", headers=csrf, json={
        "departments": ["platform"], "grants": [{"agent": "platform.document_check", "can_run": False, "can_approve": True}]})
    assert ok.json()["grants"] == [{"agent": "platform.document_check", "can_run": True, "can_approve": True}]
    unknown = await client.put(f"/api/v1/admin/users/{uid}/access", headers=csrf, json={"departments": ["zzz"]})
    assert unknown.status_code == 422
    events = [e.event for e in (await dbs.execute(select(AuditEvent))).scalars()]
    assert "grant_changed" in events and "user_changed" in events


@respx.mock
async def test_disabling_a_user_signs_them_out_and_you_cannot_disable_yourself(client, dbs, seeded):
    csrf = await login(client, dbs, "boss@friends.test", admin=True)
    me = (await client.get("/api/v1/me")).json()["id"]
    assert (await client.patch(f"/api/v1/admin/users/{me}", json={"is_active": False}, headers=csrf)).status_code == 422
    assert (await client.patch(f"/api/v1/admin/users/{me}", json={"is_admin": False}, headers=csrf)).status_code == 422
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://cw.test") as other:
        await login(other, dbs, "eng@friends.test")
        assert (await other.get("/api/v1/me")).status_code == 200
        eid = (await dbs.execute(select(User.id).where(User.erp_user == "eng@friends.test"))).scalar_one()
        assert (await client.patch(f"/api/v1/admin/users/{eid}", json={"is_active": False, "monthly_budget_usd": 5}, headers=csrf)).status_code == 200
        assert (await other.get("/api/v1/me")).status_code == 401


@respx.mock
async def test_department_admin_creates_tab_with_orchestrator(client, dbs, seeded):
    csrf = await login(client, dbs, "boss@friends.test", admin=True)
    body = {"slug": "legal", "name_en": "Legal", "name_ar": "الشؤون القانونية", "icon": "audit"}
    assert (await client.post("/api/v1/admin/departments", json=body, headers=csrf)).status_code == 201
    assert (await client.post("/api/v1/admin/departments", json=body, headers=csrf)).status_code == 409
    assert (await client.post("/api/v1/admin/departments", json={**body, "slug": "Bad Slug"}, headers=csrf)).status_code == 422
    assert (await dbs.execute(select(Agent).where(Agent.slug == "legal.orchestrator"))).scalar_one().is_enabled is False
    did = (await dbs.execute(select(Department.id).where(Department.slug == "legal"))).scalar_one()
    r = await client.patch(f"/api/v1/admin/departments/{did}", json={"is_active": False}, headers=csrf)
    assert r.json()["is_active"] is False
    assert "legal" not in [d["slug"] for d in (await client.get("/api/v1/departments")).json()]


@respx.mock
async def test_settings_validation_and_erp_target_change_flow(client, dbs, seeded):
    csrf = await login(client, dbs, "boss@friends.test", admin=True)
    s = (await client.get("/api/v1/admin/settings")).json()
    assert s["erp.base_url"] == "http://erp.test" and s["retention.payload_days"] == 7
    assert (await client.patch("/api/v1/admin/settings", json={"values": {"retention.payload_days": 0}}, headers=csrf)).status_code == 422
    assert (await client.patch("/api/v1/admin/settings", json={"values": {"nope": 1}}, headers=csrf)).status_code == 422
    assert (await client.patch("/api/v1/admin/settings", json={"values": {"erp.epoch": 9}}, headers=csrf)).status_code == 422
    ok = await client.patch("/api/v1/admin/settings", json={"values": {"retention.payload_days": 3}}, headers=csrf)
    assert ok.json()["erp_changed"] is False and (await client.get("/api/v1/me")).status_code == 200
    # a failing connection test blocks the change
    respx.get("http://new-erp.test/api/method/frappe.ping").mock(side_effect=httpx.ConnectError("x"))
    fail = await client.patch("/api/v1/admin/settings", json={"values": {"erp.base_url": "http://new-erp.test"}}, headers=csrf)
    assert fail.status_code == 422 and fail.json()["detail"]["type"] == "ErpTestFailed"
    assert (await client.get("/api/v1/admin/settings")).json()["erp.base_url"] == "http://erp.test"
    # a passing test saves it, bumps the epoch and signs everybody out
    respx.get("http://new-erp.test/api/method/frappe.ping").mock(return_value=httpx.Response(200, json={"message": "pong"}))
    done = await client.patch("/api/v1/admin/settings", json={"values": {"erp.base_url": "http://new-erp.test"}}, headers=csrf)
    assert done.status_code == 200 and done.json()["erp_changed"] is True
    assert (await client.get("/api/v1/me")).status_code == 401
    assert (await cwredis.redis().keys("sess:*")) == []
    events = [e.event for e in (await dbs.execute(select(AuditEvent))).scalars()]
    assert "erp_target_changed" in events and events.count("settings_changed") >= 2


@respx.mock
async def test_language_patch(client, dbs):
    csrf = await login(client, dbs, "x@friends.test")
    assert (await client.patch("/api/v1/me", json={"language": "ar"}, headers=csrf)).json()["language"] == "ar"
    assert (await client.patch("/api/v1/me", json={"language": "fr"}, headers=csrf)).status_code == 422
    assert (await client.get("/api/v1/me")).json()["language"] == "ar"
