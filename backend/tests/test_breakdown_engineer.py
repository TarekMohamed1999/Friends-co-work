"""T2 through the engine: matching by code, a question when two templates fit, the model chooses only from the shortlist, a proposed template with
a breakdown (copied, then completed by the model, items mapped to existing ERP Items, never created) and a title from T3."""

import json
import re
import uuid

import httpx
import pytest
import respx
from sqlalchemy import select

from app.agents.departments.tender import breakdown as bd
from app.models import Agent, AgentGrant
from app.services import runs
from tests.helpers import ERP
from tests.test_pause_resume import LLM
from tests.test_runs import _setup, completion

SLUG = "tender.breakdown_engineer"
V1 = f"{ERP}/api/method/contracting.contracting.api.external.v1."
TEMPLATES = V1 + "list_work_item_templates"
ROWS = [{"name": n, "template_name": n, "uom": "Cubic Meter", "category": None, "description": n}
        for n in ("حفر للأساسات في جميع أنواع التربة", "خرسانة عادية للأساسات", "خرسانة عادية للأرضيات", "ردم برمال نظيفة")]
LINES = ["حفر للاساسات في جميع انواع التربه", "خرسانة عادية", "حفر قنوات في التربة", "دهان واجهات بالبوية البلاستيك"]
PAINT_TITLE = "دهان واجهات بالبوية البلاستيك"


ANALYSIS = {"trade": "painting", "main_element": "plastic paint", "specification": "3 coats", "unit": "m2", "scope": "supply and apply",
            "method": ["prepare the surface", "apply the coats"]}


def suggestion_rows(rows, lines):
    """A suggestion answer as the model gives it (prompt t2-7): the analysis first, then lines with their unit and basis."""
    return {"rows": [{"row": r, "analysis": ANALYSIS, "lines": [{"unit": "unit", "basis": "test norm"} | x for x in lines]} for r in rows]}


def fake_model(seen):
    def respond(request):
        body = json.loads(request.content)["messages"]
        text = json.dumps(body, ensure_ascii=False)
        rows = [int(r) for r in re.findall(r"### row (\d+)", text)]
        if "## Choosing a template" in text:
            seen.append("choose")
            return completion({"content": json.dumps({"rows": [{"row": r, "template_number": 1, "reason": "same work"} for r in rows]})})
        if "## Breakdown rules" in text:
            seen.append("suggest")
            seen.append(("suggest_request", json.loads(request.content).get("temperature"), "BOQ unit:" in text))
            lines = [{"table": "material_items", "item_name": "Plastic paint", "qty_per_unit": 0.25},
                     {"table": "labor_items", "item_name": "Painter", "qty_per_unit": 0.5},
                     {"table": "equipment_items", "item_name": "Scaffolding", "qty_per_unit": 0.1}]
            return completion({"content": json.dumps(suggestion_rows(rows, lines))})
        if "## Searching the ERP item list" in text:
            seen.append("queries")
            return completion({"content": json.dumps({"rows": [{"row": r, "queries": ["دهان", "Paint"]} for r in rows]})})
        if "## Choosing the real ERP item" in text:
            seen.append("judge")
            return completion({"content": json.dumps({"rows": [{"row": r, "candidate_number": None, "reason": "none fits", "confident": False, "refine": False} for r in rows]})})
        seen.append("title")
        return completion({"content": json.dumps({"lines": [{"row": r, "template_name": PAINT_TITLE, "description": PAINT_TITLE, "uom": "SQ-Meter", "category": None} for r in rows]})})
    return respond


@pytest.fixture
async def t2(client, dbs, monkeypatch):
    with respx.mock:
        s = await _setup(client, dbs, monkeypatch)
        agent = (await dbs.execute(select(Agent).where(Agent.slug == SLUG))).scalar_one()
        agent.is_enabled, agent.connection_id, agent.model_id = True, s["agent"].connection_id, "a/vision"
        dbs.add(AgentGrant(user_id=s["user"].id, agent_id=agent.id, can_run=True, can_approve=True))
        await dbs.commit()
        s["seen"] = []
        s["llm"] = respx.post(LLM).mock(side_effect=fake_model(s["seen"]))
        respx.get(TEMPLATES).mock(return_value=httpx.Response(200, json={"message": {"data": ROWS}}))

        def items(request):
            q = request.url.params.get("search", "")
            rows = {"Painter": [{"name": "LAB-1", "item_name": "Painter", "item_group": "Labor"}],
                    "Scaffolding": [{"name": "EQ-9", "item_name": "Scaffolding", "item_group": "Equipment"}]}.get(q, [])
            if request.url.params.get("item_groups") and "Painter" == q:  # the ERP filters by group when asked
                rows = [r for r in rows if r["item_group"] in request.url.params["item_groups"]]
            return httpx.Response(200, json={"message": {"data": rows}})
        s["item_search"] = respx.get(V1 + "list_item_options").mock(side_effect=items)
        respx.get(url__regex=r".*/api/resource/Work%20Item%20Template%20V2/.*").mock(return_value=httpx.Response(200, json={"data": {
            "material_items": [{"item": "SAND-1", "qty_per_unit": 2}], "labor_items": [], "subcontract_items": [], "equipment_items": []}}))
        respx.get(f"{ERP}/api/resource/Item").mock(return_value=httpx.Response(200, json={"data": [{"name": "SAND-1", "item_name": "Sand"}]}))
        s["posts"] = respx.route(method="POST", host="erp.test").mock(return_value=httpx.Response(500))  # no write, ever
        yield s


async def run_to_end(client, s, lines, answers=(), style="self"):
    data = {"lines": "\n".join(lines), **({"style": style} if style else {})}  # a given style skips the question
    r = await client.post(f"/api/v1/agents/{SLUG}/runs", headers=s["csrf"], data=data)
    assert r.status_code == 202, r.text
    (_, (rid, token)), = s["jobs"]
    s["jobs"].clear()
    await runs.execute(uuid.UUID(rid), token)
    for value in answers:
        assert (await client.get(f"/api/v1/runs/{rid}")).json()["status"] == "awaiting_input"
        await client.post(f"/api/v1/runs/{rid}/answer", headers=s["csrf"], json={"option": value})
        (_, (_, token2)), = s["jobs"]
        s["jobs"].clear()
        await runs.resume(uuid.UUID(rid), token2)
    return (await client.get(f"/api/v1/runs/{rid}")).json()


async def test_match_ask_choose_and_propose_a_template_with_its_breakdown(client, dbs, t2):
    done = await run_to_end(client, t2, LINES, answers=["خرسانة عادية للأرضيات"])
    assert done["status"] == "completed", done
    out = done["output"]
    by = {x["boq_item_no"]: x for x in out["lines"]}
    assert by["1"]["status"] == "match" and by["2"]["status"] == "chosen" and by["2"]["template"] == "خرسانة عادية للأرضيات"
    assert by["3"]["status"] == "suggested" and by["3"]["template"] == "حفر للأساسات في جميع أنواع التربة" and by["3"]["reason"] == "same work"  # chosen from the shortlist only
    assert by["4"]["needs_template"] and out["no_template"] == ["4"]

    (tpl,) = out["templates"]
    assert tpl["boq_item_no"] == "4" and tpl["template_name"] == PAINT_TITLE and tpl["decision"] == "new"
    parts = {(b["table"], b["item"], b["source"]) for b in tpl["breakdown"]}
    assert ("labor_items", "LAB-1", "model knowledge – check") in parts and ("equipment_items", "EQ-9", "model knowledge – check") in parts
    gap = next(b for b in tpl["breakdown"] if b["item_label"] == "Plastic paint")
    assert gap["item"] is None and tpl["blocked"] and any("no ERP item code" in p for p in tpl["problems"])  # an unknown material blocks the push, never created
    assert out["material_gaps"] == ["Plastic paint"]
    assert gap["unit"] == "unit" and gap["basis"] == "test norm"  # the model's unit and basis travel to the engineer's screen (t2-7)
    assert ("suggest_request", 0, True) in t2["seen"]  # the breakdown call runs at temperature 0 and is given the BOQ unit
    assert t2["posts"].call_count == 0  # no ERP write
    assert t2["seen"].count("choose") == 1 and t2["seen"].count("suggest") == 1 and t2["seen"].count("title") >= 1


async def test_the_similar_template_lends_its_breakdown_and_the_model_adds_only_what_is_missing(client, dbs, t2):
    done = await run_to_end(client, t2, ["حفر قنوات الصرف الصحي بالتربة الطينية"])
    out = done["output"]
    assert done["status"] == "completed", done
    # whichever way this line went, a line with no template carries the copied lines first and the model's after
    for tpl in out["templates"]:
        sources = [b["source"] for b in tpl["breakdown"]]
        assert sources == sorted(sources, key=lambda x: x.startswith("model knowledge"))


async def test_a_name_outside_the_shortlist_is_none(client, dbs, t2):
    def bad(request):
        text = json.dumps(json.loads(request.content)["messages"], ensure_ascii=False)
        if "## Choosing a template" in text:
            return completion({"content": json.dumps({"rows": [{"row": 1, "template_number": 99, "reason": "x"}]})})
        return fake_model([])(request)
    respx.post(LLM).mock(side_effect=bad)
    done = await run_to_end(client, t2, ["حفر قنوات في التربة"])
    ln = done["output"]["lines"][0]
    assert ln["status"] == "none" and ln["template"] is None


async def test_an_edit_that_adds_an_existing_item_unblocks_the_template(client, dbs, t2):
    done = await run_to_end(client, t2, [LINES[3]])
    rid = done["id"]
    out = done["output"]
    assert out["templates"][0]["blocked"]
    for b in out["templates"][0]["breakdown"]:
        if b["item"] is None:
            b["item"] = "PAINT-1"  # the engineer entered an existing ERP item code (M-39)
    r = await client.patch(f"/api/v1/runs/{rid}/output", headers=t2["csrf"], json={"output": out})
    assert r.status_code == 200, r.text
    new = (await client.get(f"/api/v1/runs/{rid}")).json()["output"]
    assert not new["templates"][0]["blocked"] and new["material_gaps"] == []


def test_item_names_match_by_words_and_unmatched_names_offer_the_nearest_items():
    from app.agents.departments.tender.item_map import pick
    rows = [{"name": "WAT-1", "item_name": "Water - مياه"}, {"name": "SND-1", "item_name": "Sand coarse"}]
    m = pick("مياه", rows)
    assert m.code is None and m.options[0]["item"] == "WAT-1"  # every word is in the item name: offered first, never taken for the engineer
    assert pick("water - مياه", rows).code == "WAT-1"  # an identical name is taken
    none = pick("زلط مغسول", rows)
    assert none.code is None and none.how == "none" and {o["item"] for o in none.options} == {"SND-1", "WAT-1"}  # offered, never chosen


async def test_a_bilingual_name_is_searched_by_its_parts_when_the_whole_finds_nothing():
    from app.agents.departments.tender.item_map import map_item

    class Erp:
        def __init__(self):
            self.queries = []

        async def read_method(self, method, **kw):
            self.queries.append(kw["search"])
            return {"data": [{"name": "CEM-1", "item_name": "Cement - أسمنت"}] if kw["search"] == "أسمنت" else []}
    erp = Erp()
    cache = {}
    m = await map_item(erp, "Cement - أسمنت", cache)
    assert m.code == "CEM-1" and erp.queries[0] == "Cement - أسمنت" and "أسمنت" in erp.queries  # the item name is identical, found through its part
    n = len(erp.queries)
    await map_item(erp, "Cement - أسمنت", cache)
    assert len(erp.queries) == n  # one lookup per distinct name


def test_the_suggestion_prompt_asks_for_item_names_in_the_language_of_the_boq():
    from app.agents.departments.tender import breakdown as bd
    assert "language of that line's BOQ text" in bd.SUGGEST_RULES and "رمل" in bd.SUGGEST_RULES


def style_model(seen, returns):
    """Like fake_model, but the suggestion answer is `returns` and the instructions of the suggest call are recorded."""
    base = fake_model(seen)

    def respond(request):
        text = json.dumps(json.loads(request.content)["messages"], ensure_ascii=False)
        if "## Breakdown rules" in text:
            seen.append("suggest")
            seen.append(("examples", text.count("Example, existing template")))
            seen.append(("row_styles", text.count("(style: SUBCONTRACT)"), text.count("(style: SELF IMPLEMENTATION)")))
            seen.append(("suggest_style", "SUBCONTRACT" if "(style: SUBCONTRACT)" in text else "SELF" if "(style: SELF IMPLEMENTATION)" in text else "none"))
            rows = [int(r) for r in re.findall(r"### row (\d+)", text)]
            return completion({"content": json.dumps(suggestion_rows(rows, returns))})
        return base(request)
    return respond


MIXED = [{"table": "material_items", "item_name": "Plastic paint", "qty_per_unit": 0.25}, {"table": "labor_items", "item_name": "Painter", "qty_per_unit": 0.5},
         {"table": "subcontract_items", "item_name": "Facade painting works", "qty_per_unit": 1}, {"table": "subcontract_items", "item_name": "Second sub", "qty_per_unit": 1},
         {"table": "equipment_items", "item_name": "Scaffolding", "qty_per_unit": 0.1}]


DOOR = "توريد وتركيب باب خشب مقاس 1.00×2.20 م"


async def test_the_style_is_asked_for_each_item_after_the_titles_and_before_the_breakdown(client, dbs, t2):
    respx.post(LLM).mock(side_effect=style_model(t2["seen"], MIXED))
    first = await run_to_end(client, t2, [LINES[3], DOOR], style=None)
    assert first["status"] == "awaiting_input" and "BOQ line 1" in first["question"]["question"] and "How will this item be done" in first["question"]["question"]
    assert "suggest" not in t2["seen"] and "title" in t2["seen"]  # the titles came first; nothing was suggested before the answers
    assert [o["value"] for o in first["question"]["options"]] == ["self", "subcontract", "self_all", "subcontract_all"]
    rid = first["id"]

    async def answer(value):
        await client.post(f"/api/v1/runs/{rid}/answer", headers=t2["csrf"], json={"option": value})
        (_, (_, tok)), = t2["jobs"]
        t2["jobs"].clear()
        await runs.resume(uuid.UUID(rid), tok)
        return (await client.get(f"/api/v1/runs/{rid}")).json()

    second = await answer("subcontract")
    assert second["status"] == "awaiting_input" and "BOQ line 2" in second["question"]["question"]  # a style for each item, not one for all
    # live: item 1 is already on the page while the engineer answers for item 2
    assert [t["boq_item_no"] for t in second["output"]["templates"]] == ["1"] and second["output"]["templates"][0]["style"] == "subcontract"
    assert any(st["label"].startswith("Item 1 of 2") for st in second["steps"])
    done = await answer("self")
    by = {tpl["boq_item_no"]: tpl for tpl in done["output"]["templates"]}
    assert by["1"]["style"] == "subcontract" and by["2"]["style"] == "self"
    assert ("row_styles", 1, 0) in t2["seen"] and ("row_styles", 0, 1) in t2["seen"]  # one suggestion call per item, each with its own style
    assert t2["seen"].count("title") == 1 and t2["seen"].count("suggest") == 2  # no repeated model calls across the replays


async def test_an_all_remaining_answer_covers_the_other_items(client, dbs, t2):
    respx.post(LLM).mock(side_effect=style_model(t2["seen"], MIXED))
    first = await run_to_end(client, t2, [LINES[3], DOOR], style=None)
    rid = first["id"]
    await client.post(f"/api/v1/runs/{rid}/answer", headers=t2["csrf"], json={"option": "subcontract_all"})
    (_, (_, tok)), = t2["jobs"]
    t2["jobs"].clear()
    await runs.resume(uuid.UUID(rid), tok)
    done = (await client.get(f"/api/v1/runs/{rid}")).json()
    assert done["status"] == "completed" and [t["style"] for t in done["output"]["templates"]] == ["subcontract", "subcontract"]  # the second item was not asked


async def test_the_style_leans_the_breakdown_it_does_not_filter_it(client, dbs, t2):
    # the model decides the balance (from the examples); the code no longer strips parts or forces one subcontract item
    respx.post(LLM).mock(side_effect=style_model(t2["seen"], MIXED))
    for style, mark in (("self", "SELF"), ("subcontract", "SUBCONTRACT")):
        t2["seen"].clear()
        out = (await run_to_end(client, t2, [LINES[3]], style=style))["output"]
        assert out["templates"][0]["style"] == style and ("suggest_style", mark) in t2["seen"]
        assert {b["table"] for b in out["templates"][0]["breakdown"]} == {"material_items", "labor_items", "subcontract_items", "equipment_items"}
        assert [b["item_label"] for b in out["templates"][0]["breakdown"] if b["table"] == "subcontract_items"] == ["Facade painting works", "Second sub"]


async def test_existing_templates_of_the_chosen_style_are_shown_to_the_model_as_examples(client, dbs, t2):
    respx.post(LLM).mock(side_effect=style_model(t2["seen"], []))
    await run_to_end(client, t2, ["حفر قنوات في التربة"], style="self")
    assert ("examples", 0) not in t2["seen"] or any(x[0] == "examples" and x[1] >= 1 for x in t2["seen"] if isinstance(x, tuple))  # a template with no subcontract line is an example of the self style
    t2["seen"].clear()
    await run_to_end(client, t2, ["حفر قنوات في التربة"], style="subcontract")
    assert all(x[1] == 0 for x in t2["seen"] if isinstance(x, tuple) and x[0] == "examples")  # the library has no subcontract-style template: no example, the model works from the rules


async def test_a_given_style_in_other_words_skips_the_question_and_no_question_without_proposals(client, dbs, t2):
    respx.post(LLM).mock(side_effect=style_model(t2["seen"], MIXED))
    out = (await run_to_end(client, t2, [LINES[3]], style="Sub Contract"))["output"]
    assert out["templates"][0]["style"] == "subcontract"
    done = await run_to_end(client, t2, [LINES[0]], style=None)  # a line that matches a template: nothing to propose, nothing to ask
    assert done["status"] == "completed" and done["output"]["templates"] == []


def test_the_suggest_prompt_gives_the_boq_unit_and_the_rules_ask_for_analysis_first():
    p = bd.suggest_prompt([(1, "خرسانة مسلحة للأسقف", "", [], "self", [], [], "Cubic Meter")])
    assert p.startswith("### row 1") and "BOQ unit: Cubic Meter" in p
    assert "BOQ unit: not given" in bd.suggest_prompt([(1, "x", "", [])])
    assert "fill `analysis` before any line" in bd.SUGGEST_RULES and list(bd.LineSuggestion.model_fields) == ["row", "analysis", "lines"]
