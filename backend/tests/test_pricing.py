"""T5: prices are read by code with the pricing reader service account and chosen by code; the model never gives a number; nothing is written; and
**no purchase or contract price, supplier, document or date ever reaches a user** (M-57, M-58)."""

import json
import uuid
from datetime import date, timedelta

import httpx
import pytest
import respx
from sqlalchemy import select, text

from app.agents.departments.tender import pricing as pr
from app.core.config import get_config
from app.core.redis import redis
from app.models import Agent, AgentGrant, AuditEvent, LlmCall, Run, RunOutput, RunPrivate, ToolCall
from app.services import price_reader, retention, runs
from tests.helpers import ERP
from tests.test_pause_resume import LLM
from tests.test_runs import _setup, completion

SLUG = "tender.pricing"
V1 = f"{ERP}/api/method/contracting.contracting.api.external.v1."
FX = f"{ERP}/api/method/erpnext.setup.utils.get_exchange_rate"
SVC, USER = "sid=SID-pricing", "sid=SID-worker@friends.test"
SECRETS = ("SECRET-SUPPLIER", "PINV-LEAK", "PO-LEAK", "SQ-LEAK", "CONTRACT-LEAK", "123.45", "77.77")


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


def test_a_zero_rate_is_no_price():
    docs = [{"doc": "A", "date": "2026-11-01", "rate_base": 0.0, "old": False}, {"doc": "B", "date": "2026-11-02", "rate_base": 10.0, "old": False}]
    assert pr.pick_rate(docs, "average") == (10.0, ["B"])
    assert pr.flags_for([docs[0]], None) == ["no recent price"]


@pytest.fixture
async def t5(client, dbs, monkeypatch):
    with respx.mock:
        s = await _setup(client, dbs, monkeypatch)
        agent = (await dbs.execute(select(Agent).where(Agent.slug == SLUG))).scalar_one()
        agent.is_enabled, agent.connection_id, agent.model_id = True, s["agent"].connection_id, "a/vision"
        dbs.add(AgentGrant(user_id=s["user"].id, agent_id=agent.id, can_run=True, can_approve=False))
        await dbs.commit()
        # the pricing reader service account (M-58): its own login, not the user's session
        cfg = get_config()
        monkeypatch.setattr(cfg, "pricing_erp_user", "svc@friends.test")
        monkeypatch.setattr(cfg, "pricing_erp_password", "pw")
        logins = []

        async def fake_login(usr, pwd, target=None):
            logins.append(usr)
            return "SID-pricing", "Pricing"
        monkeypatch.setattr("app.erp.gateway.login", fake_login)
        await redis().delete(price_reader.KEY)
        s["logins"] = logins
        s["llm"] = respx.post(LLM).mock(return_value=httpx.Response(500))
        s["posts"] = respx.route(method="POST", host="erp.test").mock(return_value=httpx.Response(500))
        respx.get(f"{ERP}/api/method/frappe.client.get_value").mock(return_value=httpx.Response(200, json={"message": {"default_currency": "EGP"}}))
        respx.get(FX).mock(return_value=httpx.Response(200, json={"message": 47.5}))
        yield s


def history(rows):
    """Mock the three price sources: `rows` = [(source, name, days_ago, supplier, currency, rate, uom)]."""
    def handler(request):
        dt = request.url.path.split("/")[-1].replace("%20", " ")
        out = [{"name": n, ("posting_date" if dt == "Purchase Invoice" else "transaction_date"): str(date.today() - timedelta(days=ago)), "supplier": sup,
                "currency": cur, "rate": rate, "uom": uom} for src, n, ago, sup, cur, rate, uom in rows if src == dt]
        return httpx.Response(200, json={"data": out})
    return handler


def items_api(rows):
    respx.get(V1 + "list_item_options").mock(return_value=httpx.Response(200, json={"message": {"data": rows}}))
    respx.get(f"{ERP}/api/resource/Item").mock(return_value=httpx.Response(200, json={"data": [{"name": r["name"], "item_name": r["item_name"]} for r in rows]}))


def purchases(rows):
    return [respx.get(f"{ERP}/api/resource/{dt}").mock(side_effect=history(rows)) for dt in ("Purchase Invoice", "Purchase Order", "Supplier Quotation")]


def contracts(rows):
    """rows = [(contract, days_ago, template, unit_price)]"""
    data = [{"name": n, "contract_date": str(date.today() - timedelta(days=ago)), "work_item_template": t, "unit_price": p, "uom": "Cubic Meter"} for n, ago, t, p in rows]
    return respx.get(f"{ERP}/api/resource/Subcontractor Contract").mock(return_value=httpx.Response(200, json={"data": data}))


async def start(client, s, items=None, data=None):
    r = await client.post(f"/api/v1/agents/{SLUG}/runs", headers=s["csrf"], data=data or {"items": "\n".join(items)})
    assert r.status_code == 202, r.text
    (_, (rid, token)), = s["jobs"]
    s["jobs"].clear()
    await runs.execute(uuid.UUID(rid), token)
    return rid


async def finish(client, s, rid, answer):
    await client.post(f"/api/v1/runs/{rid}/answer", headers=s["csrf"], json={"text": answer})
    (_, (_, token2)), = s["jobs"]
    s["jobs"].clear()
    await runs.resume(uuid.UUID(rid), token2)
    return (await client.get(f"/api/v1/runs/{rid}")).json()


ROWS = [("Purchase Invoice", "PINV-LEAK-1", 10, "SECRET-SUPPLIER-ACME", "EGP", 100.0, "Nos"), ("Purchase Order", "PO-LEAK-1", 20, "SECRET-SUPPLIER-BETA", "EGP", 123.45, "Nos"),
        ("Purchase Order", "PO-LEAK-OLD", 200, "SECRET-SUPPLIER-GAMMA", "EGP", 77.77, "Nos"), ("Supplier Quotation", "SQ-LEAK-1", 5, "SECRET-SUPPLIER-DELTA", "USD", 2.0, "Nos")]


async def test_the_rate_is_computed_from_the_documents_but_only_the_rate_reaches_the_user(client, dbs, t5):
    items_api([{"name": "CEM-1", "item_name": "Cement", "stock_uom": "Nos", "uoms": []}])
    pur = purchases(ROWS)
    rid = await start(client, t5, ["CEM-1"])
    snap = (await client.get(f"/api/v1/runs/{rid}")).json()
    assert snap["status"] == "awaiting_input" and "USD" in snap["question"]["question"] and "47.5" in snap["question"]["question"]
    done = await finish(client, t5, rid, "50")
    assert done["status"] == "completed" and done["cost_usd"] == 0, done
    out = done["output"]
    (it,) = out["items"]
    assert it["rate"] == round((100 + 123.45 + 100) / 3, 4) and it["doc_count"] == 3 and it["basis"] == "average" and "currency converted" in it["flags"]
    assert not {"docs", "rate_docs"} & set(it) and out["fx"] == {"USD": 50.0} and out["written"] is False
    assert t5["llm"].call_count == 0 and t5["posts"].call_count == 0  # no model call, no ERP write
    # the reads were made by the service account, never with the user's session
    assert all(c.request.headers["cookie"] == SVC for r in pur for c in r.calls) and t5["logins"] == ["svc@friends.test"]

    # nothing a user can read carries a supplier, document, date or price
    everything = [json.dumps(done), (await client.get(f"/api/v1/runs/{rid}/outputs/1")).text, (await client.get(f"/api/v1/runs/{rid}/versions")).text, (await client.get("/api/v1/runs")).text]
    rows = [dict(r) for r in (await dbs.execute(text("select output::text, state::text from runs where id = :i"), {"i": rid})).mappings()]
    everything += [json.dumps(rows), json.dumps([o.output for o in (await dbs.execute(select(RunOutput))).scalars()]), json.dumps([t.args for t in (await dbs.execute(select(ToolCall))).scalars()], default=str),
                   json.dumps([(a.before, a.after) for a in (await dbs.execute(select(AuditEvent))).scalars()], default=str),
                   json.dumps([(c.request_body, c.response_body) for c in (await dbs.execute(select(LlmCall))).scalars()], default=str)]
    blob = " ".join(everything)
    for secret in SECRETS:
        assert secret not in blob, secret
    audit = (await dbs.execute(select(AuditEvent).where(AuditEvent.event == "price_lookup"))).scalar_one()
    assert audit.after["items"] == 1 and audit.after["documents"]["Purchase Order"] == 2  # counts only
    private = (await dbs.execute(select(RunPrivate).where(RunPrivate.key == "docs"))).scalar_one()
    assert "SECRET-SUPPLIER-ACME" in json.dumps(private.data)  # the server keeps them

    # the engineer switches to the lowest: the server recomputes from its own documents and returns only the rate
    it["basis"], it["rate"] = "lowest", 999999
    r = await client.patch(f"/api/v1/runs/{rid}/output", headers=t5["csrf"], json={"output": out})
    assert r.status_code == 200
    new = (await client.get(f"/api/v1/runs/{rid}")).json()["output"]["items"][0]
    assert new["rate"] == 100.0 and new["doc_count"] == 1  # a rate sent by the browser is not trusted
    new["basis"], new["rate"] = "manual", 61.5
    await client.patch(f"/api/v1/runs/{rid}/output", headers=t5["csrf"], json={"output": {**out, "items": [new]}})
    typed = (await client.get(f"/api/v1/runs/{rid}")).json()["output"]["items"][0]
    assert typed["rate"] == 61.5 and typed["manual"] and "manual rate" in typed["flags"]


async def test_a_subcontract_price_is_the_newest_approved_contract_for_the_matched_template(client, dbs, t5):
    items_api([])
    purchases([])
    con = contracts([("CONTRACT-LEAK-2", 20, "concrete 300", 500.0), ("CONTRACT-LEAK-1", 30, "concrete 300", 450.0)])
    run = Run(agent_id=(await dbs.execute(select(Agent).where(Agent.slug == "tender.breakdown_engineer"))).scalar_one().id, department_id=t5["agent"].department_id, user_id=t5["user"].id,
              status="completed", output={"answer": "x", "templates": [], "no_template": [], "material_gaps": [], "warnings": [],
                                          "lines": [{"boq_item_no": "1", "template": "concrete 300"}, {"boq_item_no": "2", "template": "concrete 300"}]})
    dbs.add(run)
    await dbs.commit()
    respx.get(f"{ERP}/api/resource/Work%20Item%20Template%20V2/concrete%20300").mock(return_value=httpx.Response(200, json={"data": {"material_items": [], "labor_items": [], "subcontract_items": [], "equipment_items": []}}))
    rid = await start(client, t5, data={"breakdown_run": str(run.id)})
    out = (await client.get(f"/api/v1/runs/{rid}")).json()["output"]
    (it,) = out["items"]
    assert (it["table"], it["item"], it["rate"], it["basis"], it["lines"]) == ("subcontract_items", "concrete 300", 500.0, "last", ["1", "2"])
    assert it["flags"] == ["contract price"] and it["doc_count"] == 1  # a recent contract; the age limit applies to contracts too (M-44)
    sent = con.calls[0].request.url.params
    assert "Approved" in sent["filters"] and "concrete 300" in sent["filters"] and con.calls[0].request.headers["cookie"] == SVC
    assert "CONTRACT-LEAK" not in json.dumps(out) and "450" not in json.dumps(out)
    # switching to the lowest contract is possible, and still shows only the rate
    it["basis"] = "lowest"
    await client.patch(f"/api/v1/runs/{rid}/output", headers=t5["csrf"], json={"output": out})
    assert (await client.get(f"/api/v1/runs/{rid}")).json()["output"]["items"][0]["rate"] == 450.0


async def test_a_contract_older_than_the_age_limit_is_not_a_price(client, dbs, t5):
    items_api([])
    purchases([])
    con = contracts([("CONTRACT-LEAK-2", 400, "concrete 300", 500.0)])
    run = Run(agent_id=(await dbs.execute(select(Agent).where(Agent.slug == "tender.breakdown_engineer"))).scalar_one().id, department_id=t5["agent"].department_id, user_id=t5["user"].id,
              status="completed", output={"answer": "x", "templates": [], "no_template": [], "material_gaps": [], "warnings": [],
                                          "lines": [{"boq_item_no": "1", "template": "concrete 300"}, {"boq_item_no": "2", "template": "concrete 300"}]})
    dbs.add(run)
    await dbs.commit()
    respx.get(f"{ERP}/api/resource/Work%20Item%20Template%20V2/concrete%20300").mock(return_value=httpx.Response(200, json={"data": {"material_items": [], "labor_items": [], "subcontract_items": [], "equipment_items": []}}))
    rid = await start(client, t5, data={"breakdown_run": str(run.id)})
    out = (await client.get(f"/api/v1/runs/{rid}")).json()["output"]
    (it,) = out["items"]
    assert (it["table"], it["item"], it["rate"], it["doc_count"]) == ("subcontract_items", "concrete 300", None, 0)
    assert "no recent price" in it["flags"] and "CONTRACT-LEAK" not in json.dumps(out) and "500" not in json.dumps(out)


async def test_no_history_gets_a_similar_item_chosen_by_the_model_but_priced_by_code(client, dbs, t5):
    def items(request):
        q = request.url.params.get("search", "")
        if q == "WOOD-1":
            return httpx.Response(200, json={"message": {"data": [{"name": "WOOD-1", "item_name": "Plywood 12mm", "stock_uom": "Nos", "uoms": []}]}})
        return httpx.Response(200, json={"message": {"data": [{"name": "WOOD-2", "item_name": "Plywood 15mm", "stock_uom": "Nos", "uoms": []}, {"name": "WOOD-9", "item_name": "Door", "stock_uom": "Nos", "uoms": []}]}})
    respx.get(V1 + "list_item_options").mock(side_effect=items)
    respx.get(f"{ERP}/api/resource/Item").mock(return_value=httpx.Response(200, json={"data": [{"name": "WOOD-1", "item_name": "Plywood 12mm"}]}))

    def purchase(request):
        if "WOOD-2" in request.url.params.get("filters", ""):
            return httpx.Response(200, json={"data": [{"name": "PINV-7", "posting_date": str(date.today() - timedelta(days=3)), "supplier": "Acme", "currency": "EGP", "rate": 300.0, "uom": "Nos"}]})
        return httpx.Response(200, json={"data": []})
    for dt in ("Purchase Invoice", "Purchase Order", "Supplier Quotation"):
        respx.get(f"{ERP}/api/resource/{dt}").mock(side_effect=purchase)
    respx.post(LLM).mock(return_value=completion({"content": json.dumps({"rows": [{"row": 1, "number": 1}]})}))
    rid = await start(client, t5, ["WOOD-1"])
    done = (await client.get(f"/api/v1/runs/{rid}")).json()
    assert done["status"] == "completed", done
    (it,) = done["output"]["items"]
    assert it["similar"] == {"item": "WOOD-2", "item_label": "Plywood 15mm"} and it["rate"] == 300.0 and it["doc_count"] == 1 and "similar item" in it["flags"]
    sent = " ".join(c.request.content.decode() for c in respx.calls if str(c.request.url).startswith("https://openrouter"))
    assert "300" not in sent and "PINV" not in sent  # prices and documents never go to the model


async def test_unreadable_sources_are_a_warning_and_a_missing_account_is_a_plain_failure(client, dbs, t5, monkeypatch):
    items_api([])
    for dt in ("Purchase Invoice", "Purchase Order", "Supplier Quotation"):
        respx.get(f"{ERP}/api/resource/{dt}").mock(return_value=httpx.Response(403, json={"exc_type": "PermissionError"}))
    respx.post(LLM).mock(return_value=completion({"content": json.dumps({"rows": []})}))
    rid = await start(client, t5, ["X-1"])
    out = (await client.get(f"/api/v1/runs/{rid}")).json()["output"]
    assert len(out["warnings"]) == 3 and "no history" in out["items"][0]["flags"] and out["items"][0]["rate"] is None

    monkeypatch.setattr(get_config(), "pricing_erp_user", "")
    rid2 = await start(client, t5, ["X-1"])
    failed = (await client.get(f"/api/v1/runs/{rid2}")).json()
    assert failed["status"] == "failed" and "not set up" in failed["error"]["message"]


async def test_a_lost_service_session_logs_in_again_once(client, dbs, t5):
    items_api([{"name": "CEM-1", "item_name": "Cement", "stock_uom": "Nos", "uoms": []}])
    await redis().set(price_reader.KEY, price_reader.encrypt("SID-stale"), ex=60)
    calls = []

    def handler(request):
        calls.append(request.headers["cookie"])
        if request.headers["cookie"] == "sid=SID-stale":
            return httpx.Response(401, json={"exc_type": "AuthenticationError"})
        return httpx.Response(200, json={"data": []})
    for dt in ("Purchase Invoice", "Purchase Order", "Supplier Quotation"):
        respx.get(f"{ERP}/api/resource/{dt}").mock(side_effect=handler)
    respx.post(LLM).mock(return_value=completion({"content": json.dumps({"rows": []})}))
    rid = await start(client, t5, ["CEM-1"])
    assert (await client.get(f"/api/v1/runs/{rid}")).json()["status"] == "completed"
    assert "sid=SID-stale" in calls and SVC in calls and t5["logins"] == ["svc@friends.test"]


def test_the_price_reader_cannot_write_and_nothing_else_builds_it():
    from app.erp.errors import PolicyError
    from app.erp.policy import Caller, check_write
    with pytest.raises(PolicyError):
        check_write(Caller.PRICE_READER, "insert_draft", {"doctype": "ToDo"})
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[1] / "app"
    users = [str(p.relative_to(root)) for p in root.rglob("*.py") if "Caller.PRICE_READER" in p.read_text() and p.name not in ("policy.py", "price_reader.py")]
    assert users == []


async def test_the_private_documents_are_purged_with_the_other_payloads(client, dbs, t5):
    items_api([{"name": "CEM-1", "item_name": "Cement", "stock_uom": "Nos", "uoms": []}])
    purchases([("Purchase Invoice", "PINV-LEAK-1", 3, "SECRET-SUPPLIER-ACME", "EGP", 100.0, "Nos")])
    respx.post(LLM).mock(return_value=completion({"content": json.dumps({"rows": []})}))
    rid = await start(client, t5, ["CEM-1"])
    assert (await dbs.execute(select(RunPrivate))).scalars().first() is not None
    run = await dbs.get(Run, uuid.UUID(rid))
    run.created_at = run.created_at - timedelta(days=400)
    await dbs.commit()
    await retention.purge(dbs)
    dbs.expire_all()
    assert (await dbs.execute(select(RunPrivate))).scalars().first() is None


async def test_labour_equipment_and_subcontract_rates_come_from_earlier_tenders_within_the_age_limit(client, dbs, t5):
    items_api([{"name": "LAB-1", "item_name": "Mason", "stock_uom": "Day", "uoms": []}, {"name": "EQ-1", "item_name": "Mixer", "stock_uom": "Hour", "uoms": []}])
    purchases([])

    def tender_rows(request):
        fields = request.url.params.get("fields", "")
        child = "Tender Labor Item" if "Tender Labor Item" in fields else "Tender Equipment Item"
        recent, old = str(date.today() - timedelta(days=10)) + " 10:00:00", str(date.today() - timedelta(days=400)) + " 10:00:00"
        rows = {"Tender Labor Item": [{"name": "TND-SECRET-1", "modified": recent, "rate": 200.0, "currency": "EGP"}, {"name": "TND-SECRET-2", "modified": old, "rate": 50.0, "currency": "EGP"}],
                "Tender Equipment Item": [{"name": "TND-SECRET-3", "modified": old, "rate": 900.0, "currency": "EGP"}]}[child]
        return httpx.Response(200, json={"data": rows})
    respx.get(f"{ERP}/api/resource/Tender").mock(side_effect=tender_rows)
    run = Run(agent_id=(await dbs.execute(select(Agent).where(Agent.slug == "tender.breakdown_engineer"))).scalar_one().id, department_id=t5["agent"].department_id, user_id=t5["user"].id,
              status="completed", output={"answer": "x", "lines": [], "no_template": [], "material_gaps": [], "warnings": [], "templates": [
                  {"boq_item_no": "1", "breakdown": [{"table": "labor_items", "item": "LAB-1"}, {"table": "equipment_items", "item": "EQ-1"}]}]})
    dbs.add(run)
    await dbs.commit()
    rid = await start(client, t5, data={"breakdown_run": str(run.id)})
    out = (await client.get(f"/api/v1/runs/{rid}")).json()["output"]
    by = {it["item"]: it for it in out["items"]}
    assert by["LAB-1"]["rate"] == 200.0 and by["LAB-1"]["doc_count"] == 1 and "rate from an earlier Tender" in by["LAB-1"]["flags"]
    assert by["EQ-1"]["rate"] is None and "no recent price" in by["EQ-1"]["flags"]  # the age limit applies to Tender rates too
    assert "TND-SECRET" not in json.dumps(out) and "900" not in json.dumps(out)  # M-57: no document, no individual price


async def test_prices_are_shown_while_the_run_is_still_working_and_the_partial_has_no_documents(client, dbs, t5, monkeypatch):
    items_api([{"name": f"I-{n}", "item_name": f"Item {n}", "stock_uom": "Nos", "uoms": []} for n in (1, 2, 3)])
    purchases(ROWS)
    seen = []
    from app.agents.context import AgentContext
    orig = AgentContext.publish_partial

    async def spy(self, output):
        seen.append(json.loads(json.dumps(output)))
        await orig(self, output)
    monkeypatch.setattr(AgentContext, "publish_partial", spy)
    rid = await start(client, t5, ["I-1", "I-2", "I-3"])
    snap = await finish(client, t5, rid, "50") if (await client.get(f"/api/v1/runs/{rid}")).json()["status"] == "awaiting_input" else (await client.get(f"/api/v1/runs/{rid}")).json()
    assert snap["status"] == "completed" and len(snap["output"]["items"]) == 3
    assert [len(o["items"]) for o in seen] == [1, 2]  # item by item, the last one is the final output
    assert not any(x in json.dumps(seen) for x in SECRETS)
