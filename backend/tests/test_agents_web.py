import httpx
import pytest
import respx
from sqlalchemy import select

from app import main as appmain
from app.main import app
from app.models import Agent
from app.services import seed
from tests.helpers import login

AGENT = "platform.document_check"


@pytest.fixture
async def seeded(dbs):
    await seed.run(dbs)


@respx.mock
async def test_agent_page_needs_the_run_grant_and_returns_inputs_and_limits(client, dbs, seeded):
    boss = await login(client, dbs, "boss@friends.test", admin=True)
    uid = (await client.post("/api/v1/admin/users", json={"erp_user": "eng@friends.test"}, headers=boss)).json()["id"]
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://cw.test") as eng:
        await login(eng, dbs, "eng@friends.test")
        assert (await eng.get(f"/api/v1/agents/{AGENT}")).status_code == 403  # no grant yet
        await client.put(f"/api/v1/admin/users/{uid}/access", headers=boss,
                         json={"departments": ["platform"], "grants": [{"agent": AGENT, "can_run": True}]})
        r = await eng.get(f"/api/v1/agents/{AGENT}")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["can_run"] is True and body["can_approve"] is False and body["is_enabled"] is False
        assert body["department"]["slug"] == "platform"
        assert [f["key"] for f in body["inputs"]] == ["question", "file"]
        assert body["limits"]["max_mb"] == 25 and "pdf" in body["limits"]["types"]
        await client.put(f"/api/v1/admin/users/{uid}/access", headers=boss,
                         json={"departments": ["platform"], "grants": [{"agent": AGENT, "can_approve": True}]})
        assert (await eng.get(f"/api/v1/agents/{AGENT}")).json()["can_approve"] is True
        assert (await eng.get("/api/v1/agents/nope")).status_code == 403
        # an admin has no implicit right either
        assert (await client.get(f"/api/v1/agents/{AGENT}")).status_code == 403


@respx.mock
async def test_orchestrators_have_no_agent_page(client, dbs, seeded):
    boss = await login(client, dbs, "boss@friends.test", admin=True)
    uid = (await client.post("/api/v1/admin/users", json={"erp_user": "x@friends.test"}, headers=boss)).json()["id"]
    orch = (await dbs.execute(select(Agent).where(Agent.slug == "tender.orchestrator"))).scalar_one()
    # even with a (manually inserted) grant, kind=orchestrator is not an agent page
    from app.models import AgentGrant, User
    user = (await dbs.execute(select(User).where(User.erp_user == "x@friends.test"))).scalar_one()
    dbs.add(AgentGrant(user_id=user.id, agent_id=orch.id, can_run=True, can_approve=False))
    await dbs.commit()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://cw.test") as other:
        await login(other, dbs, "x@friends.test")
        assert (await other.get("/api/v1/agents/tender.orchestrator")).status_code == 404
    assert uid


@respx.mock
async def test_admin_agents_list_has_agents_and_the_department_orchestrators(client, dbs, seeded):
    await login(client, dbs, "boss@friends.test", admin=True)
    rows = (await client.get("/api/v1/admin/agents")).json()
    assert sorted(r["slug"] for r in rows if r["kind"] == "agent") == [AGENT, "tender.boq_parser", "tender.boq_to_tender", "tender.breakdown_engineer", "tender.indexer", "tender.item_summariser", "tender.price_search", "tender.pricing"]
    assert "tender.orchestrator" in {r["slug"] for r in rows if r["kind"] == "orchestrator"}  # the admin picks the chat's model like any agent's
    doc_check = next(r for r in rows if r["slug"] == AGENT)
    assert doc_check["department"] == "platform" and doc_check["is_enabled"] is False


async def test_web_app_fallback_serves_index_assets_and_not_the_api(client, tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>app</title>")
    (dist / "assets" / "a.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("nope")
    monkeypatch.setattr(appmain, "DIST", dist)
    r = await client.get("/d/tender")
    assert r.status_code == 200 and "<title>app</title>" in r.text and r.headers["cache-control"] == "no-cache"
    assert (await client.get("/assets/a.js")).text == "console.log(1)"
    assert "immutable" in (await client.get("/assets/a.js")).headers["cache-control"]
    assert (await client.get("/api/v1/nothing")).status_code == 404
    assert (await client.get("/api/v1/nothing")).json()["detail"]["type"] == "NotFound"
    assert (await client.get("/healthz")).json() == {"ok": True}  # real routes still win
    traversal = await client.get("/..%2Fsecret.txt")
    assert "nope" not in traversal.text


async def test_web_app_not_built_says_so(client, tmp_path, monkeypatch):
    monkeypatch.setattr(appmain, "DIST", tmp_path / "missing")
    r = await client.get("/")
    assert r.status_code == 503 and r.json()["detail"]["type"] == "NotBuilt"
