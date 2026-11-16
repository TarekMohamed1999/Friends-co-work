from decimal import Decimal

import httpx
import respx
from sqlalchemy import select

from app.models import Agent, ModelConnection
from app.services import catalog, seed
from tests.helpers import login

OR = "https://openrouter.test/api/v1"
MODELS = {"data": [
    {"id": "a/vision", "name": "A Vision", "pricing": {"prompt": "0.000001", "completion": "0.000004", "input_cache_read": "0.0000001"},
     "context_length": 100000, "architecture": {"input_modalities": ["text", "image"]}, "supported_parameters": ["tools", "structured_outputs"]},
    {"id": "b/text", "name": "B Text", "pricing": {"prompt": "0.0000005", "completion": "0.000002"}, "context_length": 8000,
     "architecture": {"input_modalities": ["text"]}, "supported_parameters": ["tools"]},
    {"id": "c/free:free", "name": "C Free", "pricing": {"prompt": "0", "completion": "0"}, "architecture": {"input_modalities": ["text", "image"]},
     "supported_parameters": ["tools", "structured_outputs"]},
    {"id": "d/retained", "name": "D Retained", "pricing": {"prompt": "0.000001", "completion": "0.000001"},
     "architecture": {"input_modalities": ["text", "image"]}, "supported_parameters": ["tools", "structured_outputs"]},
    {"id": "e/nozdr", "name": "E", "pricing": {"prompt": "0.000001", "completion": "0.000001"},
     "architecture": {"input_modalities": ["text", "image"]}, "supported_parameters": ["tools", "structured_outputs"]},
]}
ENDPOINTS = {"data": [
    {"model_id": "a/vision"}, {"model_id": "b/text"}, {"model_id": "c/free:free"},
    {"model_id": "d/retained", "safety_retention": True},
]}


def test_variable_or_absurd_prices_become_unknown():
    rows = catalog.parse_openrouter([{"id": "r/auto", "pricing": {"prompt": "-1", "completion": "-1"}},
                                     {"id": "r/odd", "pricing": {"prompt": "5", "completion": "abc"}}], [])
    assert all(r["price_in_per_mtok"] is None and r["price_out_per_mtok"] is None for r in rows)


def test_zdr_filter_excludes_free_and_safety_retention():
    rows = {r["model_id"]: r for r in catalog.parse_openrouter(MODELS["data"], ENDPOINTS["data"])}
    assert {k for k, r in rows.items() if r["zdr_available"]} == {"a/vision", "b/text"}
    v = rows["a/vision"]
    assert v["price_in_per_mtok"] == Decimal("1.000000") and v["price_out_per_mtok"] == Decimal("4.000000")
    assert v["supports_vision"] and v["supports_tools"] and v["supports_json_schema"]
    assert not rows["b/text"]["supports_vision"]


@respx.mock
async def test_connection_lifecycle_and_picker(client, dbs):
    await seed.run(dbs)
    csrf = await login(client, dbs, "admin@friends.test", admin=True)
    r = await client.post("/api/v1/admin/connections", headers=csrf, json={"name": "OR", "kind": "openrouter", "base_url": OR, "api_key": "sk-secret-9876"})
    assert r.status_code == 201, r.text
    conn = r.json()
    assert conn["key_last4"] == "9876" and "sk-secret" not in r.text and conn["is_default"] is True
    # plain http is refused except localhost
    bad = await client.post("/api/v1/admin/connections", headers=csrf,
                            json={"name": "X", "kind": "openai_compatible", "base_url": "http://evil.example/v1", "api_key": "k"})
    assert bad.status_code == 422
    respx.get(f"{OR}/models").mock(return_value=httpx.Response(200, json=MODELS))
    respx.get(f"{OR}/endpoints/zdr").mock(return_value=httpx.Response(200, json=ENDPOINTS))
    assert (await client.post(f"/api/v1/admin/connections/{conn['id']}/test", headers=csrf)).json()["ok"] is True
    assert (await client.post(f"/api/v1/admin/connections/{conn['id']}/refresh-models", headers=csrf)).json() == {"models": 5}
    picks = (await client.get(f"/api/v1/admin/connections/{conn['id']}/models?capabilities=vision,tools,json_schema")).json()
    assert [m["model_id"] for m in picks] == ["a/vision"]
    # agent settings: only a pickable model is accepted, and enabling needs a model
    agent = (await dbs.execute(select(Agent).where(Agent.slug == "platform.document_check"))).scalar_one()
    url = f"/api/v1/admin/agents/{agent.id}"
    assert (await client.patch(url, headers=csrf, json={"is_enabled": True})).status_code == 422
    assert (await client.patch(url, headers=csrf, json={"connection_id": conn["id"], "model_id": "b/text"})).status_code == 422  # no vision
    ok = await client.patch(url, headers=csrf, json={"connection_id": conn["id"], "model_id": "a/vision", "is_enabled": True})
    assert ok.status_code == 200 and ok.json()["is_enabled"] and ok.json()["model_id"] == "a/vision"


async def test_seed_creates_the_first_connection_from_env(dbs, monkeypatch):
    from app.core import config
    monkeypatch.setenv("CW_OPENROUTER_API_KEY", "sk-from-env-4321")
    config.get_config.cache_clear()
    try:
        assert (await seed.run(dbs))["connections"] == 1
        assert (await seed.run(dbs))["connections"] == 0
        c = (await dbs.execute(select(ModelConnection))).scalar_one()
        assert c.key_last4 == "4321" and c.is_default
    finally:
        config.get_config.cache_clear()
