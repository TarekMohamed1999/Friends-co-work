"""The librarian (M-70): finds relevant Inventory documents by meaning, a model judges by number, the pack is built from the original text, and only sources are named."""

import json
import re
import uuid

import pytest
import respx
from sqlalchemy import select

from app.agents.departments.tender import librarian as lib
from app.models import AuditEvent, Department, InventoryChunk, InventoryDocument
from tests.helpers_inventory import EMB, embeddings_handler, fake_vec
from tests.test_breakdown_engineer import LINES, run_to_end, style_model, t2  # noqa: F401  (t2 is a fixture)
from tests.test_pause_resume import LLM
from tests.test_runs import _setup, completion

CONCRETE = "Tower B foundations: plain concrete 250 kg cement per cubic meter, 0.8 cubic meter sand, 0.8 gravel, labour concrete mixer vibrator"
PAINT = "Villa C facade: plastic paint three coats, primer, scaffolding, painter 0.5 day per square meter"
PRICES = "Cement bag 95 EGP, sand ton 300 EGP, gravel ton 280 EGP"


async def add_doc(dbs, dept_id, title, doc_type, text, status="ready", enabled=True):
    d = InventoryDocument(department_id=dept_id, doc_type=doc_type, title=title, status=status, enabled=enabled, chunk_count=1)
    dbs.add(d)
    await dbs.flush()
    dbs.add(InventoryChunk(document_id=d.id, seq=1, text=text, embedding=fake_vec(text), model="m"))
    await dbs.commit()
    return d


class FakeCtx:
    def __init__(self, dept_id, judge, queries=None):
        self.queries = queries or ["plain concrete foundations cement", "خرسانة عادية"]
        self.memo, self.calls, self.user_id, self.run_id, self.department_id = {}, [], uuid.uuid4(), uuid.uuid4(), dept_id
        self.judge = judge

    def recall(self, k):
        return self.memo.get(k)

    def remember(self, k, v):
        self.memo[k] = v

    async def embed(self, texts):
        self.calls.append("embed")
        return [fake_vec(t) for t in texts]

    async def run_json(self, instructions, text, schema):
        rows = [int(r) for r in re.findall(r"### row (\d+)", text)]
        if schema is lib.QueryRows:
            self.calls.append("queries")
            return lib.QueryRows(rows=[lib.QueryRow(row=r, queries=self.queries) for r in rows])
        self.calls.append("judge")
        return lib.Picks(rows=[lib.Pick(row=r, passages=self.judge) for r in rows])


@pytest.fixture(autouse=True)
def _no_audit_for_fake_runs(request, monkeypatch):
    if "t2" not in request.fixturenames:
        monkeypatch.setattr(lib.audit, "record", lambda *a, **k: None)


@pytest.fixture
async def dept(client, dbs, monkeypatch):
    with respx.mock:
        await _setup(client, dbs, monkeypatch)
        yield (await dbs.execute(select(Department).where(Department.slug == "tender"))).scalar_one()


async def test_an_empty_inventory_costs_no_model_call(dbs, dept):
    ctx = FakeCtx(dept.id, [1])
    out = await lib.Librarian().find(ctx, [lib.Task("a", "foundation concrete")])
    assert out["a"] == {"snippets": [], "sources": []} and ctx.calls == []


async def test_the_relevant_passage_is_found_by_meaning_and_the_pack_is_its_original_text(dbs, dept):
    await add_doc(dbs, dept.id, "Tower B breakdown", "project_breakdown", CONCRETE)
    await add_doc(dbs, dept.id, "Villa C paint", "project_breakdown", PAINT)
    ctx = FakeCtx(dept.id, [1])
    pack = (await lib.Librarian().find(ctx, [lib.Task("a", "plain concrete for foundations 250 kg cement")]))["a"]
    assert [s["title"] for s in pack["snippets"]] == ["Tower B breakdown"] and pack["snippets"][0]["text"] == CONCRETE[:lib.SNIPPET]  # not rewritten by the model
    assert pack["sources"] == [{"id": pack["snippets"][0]["document_id"], "title": "Tower B breakdown", "doc_type": "project_breakdown"}]
    assert ctx.calls == ["queries", "embed", "judge"]


async def test_a_judge_pick_outside_the_found_passages_is_ignored_and_none_gives_an_empty_pack(dbs, dept):
    await add_doc(dbs, dept.id, "Tower B breakdown", "project_breakdown", CONCRETE)
    assert (await lib.Librarian().find(FakeCtx(dept.id, [9]), [lib.Task("a", "plain concrete foundations cement")]))["a"]["snippets"] == []
    assert (await lib.Librarian().find(FakeCtx(dept.id, []), [lib.Task("a", "plain concrete foundations cement")]))["a"]["snippets"] == []


async def test_only_the_wanted_types_enabled_ready_documents_are_searched(dbs, dept):
    await add_doc(dbs, dept.id, "Supplier prices", "price_list", PRICES + " plain concrete foundations cement")
    await add_doc(dbs, dept.id, "Turned off", "project_breakdown", CONCRETE, enabled=False)
    await add_doc(dbs, dept.id, "Still reading", "project_breakdown", CONCRETE, status="indexing")
    ctx = FakeCtx(dept.id, [1])
    out = await lib.Librarian().find(ctx, [lib.Task("a", "plain concrete foundations cement")], list(lib.BREAKDOWN_TYPES))
    assert out["a"]["snippets"] == [] and ctx.calls == []  # nothing of the wanted kind is ready: no model call at all


async def test_nothing_similar_enough_is_not_offered_to_the_judge(dbs, dept):
    await add_doc(dbs, dept.id, "Tower B breakdown", "project_breakdown", CONCRETE)
    ctx = FakeCtx(dept.id, [1], queries=["zzzz qqqq wwww"])
    out = await lib.Librarian().find(ctx, [lib.Task("a", "zzzz qqqq wwww")])
    assert out["a"]["snippets"] == [] and "judge" not in ctx.calls


async def test_the_pack_is_capped_and_a_repeat_costs_nothing(dbs, dept):
    for i in range(6):
        await add_doc(dbs, dept.id, f"Project {i}", "project_breakdown", ("plain concrete foundations cement " * 40) + str(i))
    ctx = FakeCtx(dept.id, [1, 2, 3, 4, 5, 6])
    pack = (await lib.Librarian().find(ctx, [lib.Task("a", "plain concrete foundations cement")]))["a"]
    assert len(pack["snippets"]) <= lib.MAX_SNIPPETS and sum(len(s["text"]) for s in pack["snippets"]) <= lib.PACK
    n = len(ctx.calls)
    await lib.Librarian().find(ctx, [lib.Task("a", "plain concrete foundations cement")])
    assert len(ctx.calls) == n  # kept in the run memo


async def test_through_t2_the_references_reach_the_suggestion_prompt_and_the_item_names_its_sources(client, dbs, t2):  # noqa: F811
    dept_row = (await dbs.execute(select(Department).where(Department.slug == "tender"))).scalar_one()
    await add_doc(dbs, dept_row.id, "Villa C facade", "project_breakdown", PAINT)
    respx.post(EMB).mock(side_effect=embeddings_handler)
    prompts = []
    base = style_model(t2["seen"], [{"table": "material_items", "item_name": "Plastic paint", "qty_per_unit": 1}])

    def model(request):
        text = json.dumps(json.loads(request.content)["messages"], ensure_ascii=False)
        rows = [int(r) for r in re.findall(r"### row (\d+)", text)]
        if "## Looking for reference material" in text:
            return completion({"content": json.dumps({"rows": [{"row": r, "queries": ["plastic paint facade three coats"]} for r in rows]})})
        if "## Choosing the relevant passages" in text:
            return completion({"content": json.dumps({"rows": [{"row": r, "passages": [1]} for r in rows]})})
        if "## Breakdown rules" in text:
            prompts.append(text)
        return base(request)
    respx.post(LLM).mock(side_effect=model)
    out = (await run_to_end(client, t2, [LINES[3]], style="self"))["output"]
    assert "Company reference [Villa C facade · project_breakdown]" in prompts[0] and "scaffolding" in prompts[0]
    assert [r["title"] for r in out["templates"][0]["references"]] == ["Villa C facade"]  # titles only
    ev = (await dbs.execute(select(AuditEvent).where(AuditEvent.event == "inventory_retrieval"))).scalars().all()
    assert len(ev) == 1 and set(ev[0].after) == {"tasks", "queries", "candidates", "chosen"} and "Villa" not in json.dumps(ev[0].after)  # counts only
    assert t2["posts"].call_count == 0  # nothing written to the ERP
