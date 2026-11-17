"""The pricing agent reads the company's own price lists from the Inventory (M-43, M-70): a list counts even when old, with a flag; the user still sees only the final rate (M-57)."""

import json
import re
from datetime import date, timedelta

import respx
from sqlalchemy import select

from app.models import Department, InventoryDocument, InventoryPrice
from tests.helpers_inventory import EMB, embeddings_handler, fake_vec
from tests.test_pause_resume import LLM
from tests.test_pricing import items_api, purchases, start, t5  # noqa: F401  (t5 is a fixture)
from tests.test_runs import completion

TITLE, SUPPLIER = "LIST-TITLE-MARKER", "LIST-SUPPLIER-MARKER"


async def add_list(dbs, rows, enabled=True, list_date=None, currency="EGP"):
    dept = (await dbs.execute(select(Department).where(Department.slug == "tender"))).scalar_one()
    d = InventoryDocument(department_id=dept.id, doc_type="price_list", title=TITLE, status="ready", enabled=enabled, meta={"supplier": SUPPLIER})
    dbs.add(d)
    await dbs.flush()
    for name, unit, rate in rows:
        dbs.add(InventoryPrice(document_id=d.id, item_name=name, unit=unit, rate=rate, currency=currency, supplier=SUPPLIER, list_date=list_date, embedding=fake_vec(f"{name} ({unit})"), model="m"))
    await dbs.commit()


def judge(pick):
    def respond(request):
        text = json.dumps(json.loads(request.content)["messages"], ensure_ascii=False)
        rows = [int(r) for r in re.findall(r"### row (\d+)", text)]
        return completion({"content": json.dumps({"rows": [{"row": r, "passages": pick} for r in rows]})})
    return respond


async def test_a_price_list_row_is_a_source_even_when_old_with_a_flag_and_the_user_sees_only_the_rate(client, dbs, t5):  # noqa: F811
    items_api([{"name": "CEM-1", "item_name": "Cement bag", "stock_uom": "Nos", "uoms": []}])
    purchases([])
    await add_list(dbs, [("Cement bag", "Nos", 95), ("Sand", "Ton", 300)], list_date=str(date.today() - timedelta(days=400)))
    emb = respx.post(EMB).mock(side_effect=embeddings_handler)
    respx.post(LLM).mock(side_effect=judge([1]))
    rid = await start(client, t5, ["CEM-1"])
    snap = (await client.get(f"/api/v1/runs/{rid}")).json()
    (it,) = snap["output"]["items"]
    assert it["rate"] == 95.0 and it["doc_count"] == 1 and "price list" in it["flags"] and "price list is older than the limit" in it["flags"]  # counts although 400 days old, with a flag
    shown = json.dumps(snap, ensure_ascii=False)
    assert TITLE not in shown and SUPPLIER not in shown and "400" not in shown  # M-57: only the final rate, the count and the flags
    assert emb.call_count == 1


async def test_a_wrong_pick_or_no_pick_gives_no_price_from_the_list(client, dbs, t5):  # noqa: F811
    items_api([{"name": "CEM-1", "item_name": "Cement bag", "stock_uom": "Nos", "uoms": []}])
    purchases([])
    await add_list(dbs, [("Cement bag", "Nos", 95)])
    respx.post(EMB).mock(side_effect=embeddings_handler)
    respx.post(LLM).mock(side_effect=judge([7]))  # a row that was never offered
    rid = await start(client, t5, ["CEM-1"])
    (it,) = (await client.get(f"/api/v1/runs/{rid}")).json()["output"]["items"]
    assert it["rate"] is None and "no history" in it["flags"]


async def test_an_empty_inventory_or_a_turned_off_list_costs_nothing_and_changes_nothing(client, dbs, t5):  # noqa: F811
    items_api([{"name": "CEM-1", "item_name": "Cement bag", "stock_uom": "Nos", "uoms": []}])
    purchases([])
    emb = respx.post(EMB).mock(side_effect=embeddings_handler)
    llm = respx.post(LLM).mock(side_effect=judge([1]))
    rid = await start(client, t5, ["CEM-1"])
    (it,) = (await client.get(f"/api/v1/runs/{rid}")).json()["output"]["items"]
    assert it["rate"] is None and emb.call_count == 0 and llm.call_count == 0
    await add_list(dbs, [("Cement bag", "Nos", 95)], enabled=False)
    rid = await start(client, t5, ["CEM-1"])
    assert (await client.get(f"/api/v1/runs/{rid}")).json()["output"]["items"][0]["rate"] is None and emb.call_count == 0
