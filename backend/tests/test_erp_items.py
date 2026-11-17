"""The item picker: read only, as the user; a typed code must be an existing ERP Item (M-39)."""

import httpx
import respx

from tests.helpers import ERP
from tests.test_runs import setup  # noqa: F401

LIST = f"{ERP}/api/method/contracting.contracting.api.external.v1.list_item_options"
ROWS = [{"name": "CEM-1", "item_name": "Cement", "item_group": "Raw", "stock_uom": "Bag", "uoms": [{"uom": "Bag", "factor": 1}], "is_stock_item": 1}]


async def test_search_returns_only_codes_names_group_and_unit(client, setup):
    route = respx.get(LIST).mock(return_value=httpx.Response(200, json={"message": {"data": ROWS}}))
    r = await client.get("/api/v1/erp/items", params={"search": "cem"})
    assert r.status_code == 200 and r.json() == [{"name": "CEM-1", "item_name": "Cement", "item_group": "Raw", "stock_uom": "Bag"}]
    assert route.calls[0].request.headers["cookie"] == "sid=SID-worker@friends.test"
    assert (await client.get("/api/v1/erp/items", params={"search": "  "})).json() == []


async def test_an_exact_code_exists_or_is_404(client, setup):
    respx.get(LIST).mock(return_value=httpx.Response(200, json={"message": {"data": ROWS}}))
    assert (await client.get("/api/v1/erp/items/CEM-1")).json()["item_name"] == "Cement"
    assert (await client.get("/api/v1/erp/items/CEM")).status_code == 404  # a part of a code is not an item


async def test_it_needs_a_session(client):
    assert (await client.get("/api/v1/erp/items", params={"search": "x"})).status_code == 401


def test_the_erp_rule_for_each_part_of_a_breakdown():
    """From Work Item Template V2: materials are stock items; labour, subcontract and equipment take one Item Group each."""
    from app.agents.departments.tender.erp_reads import fits_part, part_problem
    dig = {"name": "DIG-1", "item_name": "اعمال حفر", "item_group": "ردم واحلال", "is_stock_item": 0}
    assert not fits_part(dig, "labor_items") and "'Labor' Item Group" in part_problem(dig, "labor_items")
    assert fits_part({"item_group": "Labor"}, "labor_items") and fits_part({"item_group": "Subcontractors Items"}, "subcontract_items")
    assert fits_part({"item_group": "Equipment"}, "equipment_items") and not fits_part({"item_group": "Labor"}, "equipment_items")
    assert fits_part({"item_group": "Raw Material", "is_stock_item": 1}, "material_items") and not fits_part(dig, "material_items")
    assert part_problem({"item_group": "Labor"}, "labor_items") is None
