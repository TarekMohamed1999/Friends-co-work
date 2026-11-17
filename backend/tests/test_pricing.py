"""T5: prices are read by code from ERP documents and chosen by code; the model never gives a number; nothing is written."""

import json
import uuid
from datetime import date, timedelta

import httpx
import pytest
import respx
from sqlalchemy import select

from app.agents.departments.tender import pricing as pr
from app.models import Agent, AgentGrant
from app.services import runs
from tests.helpers import ERP
from tests.test_pause_resume import LLM
from tests.test_runs import _setup, completion

SLUG = "tender.pricing"
V1 = f"{ERP}/api/method/contracting.contracting.api.external.v1."
FX = f"{ERP}/api/method/erpnext.setup.utils.get_exchange_rate"


def test_pick_rate_by_basis_and_old_prices_are_never_used():
    docs = [{"doc": "A", "date": "2026-11-01", "rate_base": 10.0, "old": False}, {"doc": "B", "date": "2026-11-10", "rate_base": 20.0, "old": False},
            {"doc": "C", "date": "2026-06-01", "rate_base": 1.0, "old": True}]
    assert pr.pick_rate(docs, "average") == (15.0, ["A", "B"])
    assert pr.pick_rate(docs, "last") == (20.0, ["B"]) and pr.pick_rate(docs, "lowest") == (10.0, ["A"])
    assert pr.pick_rate([docs[2]], "average") == (None, [])
    assert pr.flags_for([docs[2]], None) == ["no recent price"] and pr.flags_for([], None) == ["no history"]
    assert "large spread between prices" in pr.flags_for(docs, 15)


def test_unit_conversion_uses_the_items_own_factors_or_refuses():
    assert pr.convert_unit(100, "Nos", "Nos", "Nos", {}) == (100, False)
    assert pr.convert_unit(100, "Box", "Nos", "Nos", {"Box": 10}) == (10.0, True)
    assert pr.convert_unit(100, "Roll", "Nos", "Nos", {}) is None


def test_recompute_follows_the_documents_not_the_client():
    it = {"docs": [{"doc": "A", "date": "2026-11-01", "rate_base": 10.0, "old": False}, {"doc": "B", "date": "2026-11-10", "rate_base": 20.0, "old": False}],
          "basis": "last", "rate": 999, "rate_docs": [], "flags": [], "manual": False}
    assert pr.recompute(it)["rate"] == 20.0 and it["rate_docs"] == ["B"]


@pytest.fixture
async def t5(client, dbs, monkeypatch):
    with respx.mock:
        s = await _setup(client, dbs, monkeypatch)
        agent = (await dbs.execute(select(Agent).where(Agent.slug == SLUG))).scalar_one()
        agent.is_enabled, agent.connection_id, agent.model_id = True, s["agent"].connection_id, "a/vision"
        dbs.add(AgentGrant(user_id=s["user"].id, agent_id=agent.id, can_run=True, can_approve=False))
        await dbs.commit()
        s["llm"] = respx.post(LLM).mock(return_value=httpx.Response(500))
        s["posts"] = respx.route(method="POST", host="erp.test").mock(return_value=httpx.Response(500))
        respx.get(f"{ERP}/api/method/frappe.client.get_value").mock(return_value=httpx.Response(200, json={"message": {"default_currency": "EGP"}}))
        respx.get(FX).mock(return_value=httpx.Response(200, json={"message": 47.5}))
        yield s


def history(code, rows):
    """Mock the three price sources: `rows` = [(source, name, days_ago, supplier, currency, rate, uom)]."""
    def handler(request):
        dt = request.url.path.split("/")[-1].replace("%20", " ")
        out = [{"name": n, ("posting_date" if dt == "Purchase Invoice" else "transaction_date"): str(date.today() - timedelta(days=ago)), "supplier": sup,
                "currency": cur, "rate": rate, "uom": uom} for src, n, ago, sup, cur, rate, uom in rows if src == dt]
        return httpx.Response(200, json={"data": out})
    return handler


async def start(client, s, items):
    r = await client.post(f"/api/v1/agents/{SLUG}/runs", headers=s["csrf"], data={"items": "\n".join(items)})
    assert r.status_code == 202, r.text
    (_, (rid, token)), = s["jobs"]
    s["jobs"].clear()
    await runs.execute(uuid.UUID(rid), token)
    return rid


async def test_rates_equal_the_cited_documents_old_ones_are_references_and_foreign_prices_ask_for_the_rate(client, dbs, t5):
    respx.get(V1 + "list_item_options").mock(return_value=httpx.Response(200, json={"message": {"data": [{"name": "CEM-1", "item_name": "Cement", "stock_uom": "Nos", "uoms": []}]}}))
    respx.get(f"{ERP}/api/resource/Item").mock(return_value=httpx.Response(200, json={"data": [{"name": "CEM-1", "item_name": "Cement"}]}))
    rows = [("Purchase Invoice", "PINV-1", 10, "Acme", "EGP", 100.0, "Nos"), ("Purchase Order", "PO-1", 20, "Beta", "EGP", 120.0, "Nos"),
            ("Purchase Order", "PO-OLD", 200, "Gamma", "EGP", 50.0, "Nos"), ("Supplier Quotation", "SQ-1", 5, "Delta", "USD", 2.0, "Nos")]
    for dt in ("Purchase Invoice", "Purchase Order", "Supplier Quotation"):
        respx.get(f"{ERP}/api/resource/{dt}").mock(side_effect=history("CEM-1", rows))
    rid = await start(client, t5, ["CEM-1"])
    snap = (await client.get(f"/api/v1/runs/{rid}")).json()
    assert snap["status"] == "awaiting_input" and "USD" in snap["question"]["question"] and "47.5" in snap["question"]["question"]
    await client.post(f"/api/v1/runs/{rid}/answer", headers=t5["csrf"], json={"text": "50"})  # the engineer types another rate
    (_, (_, token2)), = t5["jobs"]
    await runs.resume(uuid.UUID(rid), token2)
    done = (await client.get(f"/api/v1/runs/{rid}")).json()
    assert done["status"] == "completed" and done["cost_usd"] == 0, done
    out = done["output"]
    (it,) = out["items"]
    docs = {d["doc"]: d for d in it["docs"]}
    assert docs["SQ-1"]["rate_base"] == 100.0 and docs["SQ-1"]["converted_currency"] and out["fx"] == {"USD": 50.0}
    assert docs["PO-OLD"]["old"] and docs["PINV-1"]["rate_base"] == 100.0 and docs["PO-1"]["rate_base"] == 120.0
    assert it["rate"] == round((100 + 120 + 100) / 3, 4) and sorted(it["rate_docs"]) == ["PINV-1", "PO-1", "SQ-1"]  # average of the fresh ones; PO-OLD is not used
    assert "currency converted" in it["flags"] and it["basis"] == "average" and out["written"] is False
    assert t5["llm"].call_count == 0 and t5["posts"].call_count == 0

    # the engineer switches the line to the lowest: the rate follows the documents
    it["basis"] = "lowest"
    r = await client.patch(f"/api/v1/runs/{rid}/output", headers=t5["csrf"], json={"output": out})
    assert r.status_code == 200
    new = (await client.get(f"/api/v1/runs/{rid}")).json()["output"]["items"][0]
    assert new["rate"] == 100.0 and len(new["rate_docs"]) == 1


async def test_no_history_gets_a_similar_item_chosen_by_the_model_but_priced_by_code(client, dbs, t5):
    def items(request):
        q = request.url.params.get("search", "")
        if q == "WOOD-1":
            return httpx.Response(200, json={"message": {"data": [{"name": "WOOD-1", "item_name": "Plywood 12mm", "stock_uom": "Nos", "uoms": []}]}})
        return httpx.Response(200, json={"message": {"data": [{"name": "WOOD-2", "item_name": "Plywood 15mm", "stock_uom": "Nos", "uoms": []}, {"name": "WOOD-9", "item_name": "Door", "stock_uom": "Nos", "uoms": []}]}})
    respx.get(V1 + "list_item_options").mock(side_effect=items)
    respx.get(f"{ERP}/api/resource/Item").mock(return_value=httpx.Response(200, json={"data": [{"name": "WOOD-1", "item_name": "Plywood 12mm"}]}))
    seen = []

    def purchase(request):
        flt = request.url.params.get("filters", "")
        seen.append(flt)
        if "WOOD-2" in flt:
            return httpx.Response(200, json={"data": [{"name": "PINV-7", "posting_date": str(date.today() - timedelta(days=3)), "supplier": "Acme", "currency": "EGP", "rate": 300.0, "uom": "Nos"}]})
        return httpx.Response(200, json={"data": []})
    for dt in ("Purchase Invoice", "Purchase Order", "Supplier Quotation"):
        respx.get(f"{ERP}/api/resource/{dt}").mock(side_effect=purchase)
    respx.post(LLM).mock(return_value=completion({"content": json.dumps({"rows": [{"row": 1, "number": 1}]})}))
    rid = await start(client, t5, ["WOOD-1"])
    done = (await client.get(f"/api/v1/runs/{rid}")).json()
    assert done["status"] == "completed", done
    (it,) = done["output"]["items"]
    assert it["similar"] == {"item": "WOOD-2", "item_label": "Plywood 15mm"} and it["rate"] == 300.0 and it["rate_docs"] == ["PINV-7"] and "similar item" in it["flags"]
    sent = " ".join(c.request.content.decode() for c in respx.calls if str(c.request.url).startswith("https://openrouter"))
    assert "300" not in sent and "PINV" not in sent  # prices and documents never go to the model


async def test_unreadable_sources_are_a_warning_not_a_silent_no_history(client, dbs, t5):
    respx.get(V1 + "list_item_options").mock(return_value=httpx.Response(200, json={"message": {"data": []}}))
    respx.get(f"{ERP}/api/resource/Item").mock(return_value=httpx.Response(200, json={"data": []}))
    for dt in ("Purchase Invoice", "Purchase Order", "Supplier Quotation"):
        respx.get(f"{ERP}/api/resource/{dt}").mock(return_value=httpx.Response(403, json={"exc_type": "PermissionError"}))
    respx.post(LLM).mock(return_value=completion({"content": json.dumps({"rows": []})}))
    rid = await start(client, t5, ["X-1"])
    out = (await client.get(f"/api/v1/runs/{rid}")).json()["output"]
    assert len(out["warnings"]) == 3 and "no history" in out["items"][0]["flags"] and out["items"][0]["rate"] is None


def test_a_zero_rate_is_no_price():
    docs = [{"doc": "A", "date": "2026-11-01", "rate_base": 0.0, "old": False}, {"doc": "B", "date": "2026-11-02", "rate_base": 10.0, "old": False}]
    assert pr.pick_rate(docs, "average") == (10.0, ["B"])
    assert pr.flags_for([docs[0]], None) == ["no recent price"]
