"""T2's item retrieval (agentic RAG): the model writes search words, the code searches the real ERP items, the model judges, the code verifies.
The agent only SUGGESTS a real item: it never sets the item itself and never creates one (M-38, M-63)."""

import json
import re
import uuid

import httpx
from sqlalchemy import select

from app.agents.departments.tender import breakdown as bd
from app.agents.departments.tender import item_rag
from app.models import AuditEvent
from tests.test_breakdown_engineer import LINES, V1, fake_model, run_to_end, t2  # noqa: F401  (t2 is a fixture)
from tests.test_pause_resume import LLM
from tests.test_runs import completion

PAINT = {"name": "PNT-1", "item_name": "دهان بلاستيك - Plastic Paint", "item_group": "Stock", "stock_uom": "Ltr", "is_stock_item": 1}


class FakeCtx:
    """What `resolve` needs of the run context, with a scripted model."""

    def __init__(self, queries, verdicts):
        self.memo, self.calls, self.user_id, self.run_id, self.erp = {}, [], uuid.uuid4(), uuid.uuid4(), object()
        self._q, self._v = list(queries), list(verdicts)

    def recall(self, k):
        return self.memo.get(k)

    def remember(self, k, v):
        self.memo[k] = v

    async def run_json(self, instructions, text, schema):
        rows = [int(r) for r in re.findall(r"### row (\d+)", text)]
        if schema is bd.QueryRows:
            self.calls.append("queries")
            return bd.QueryRows(rows=[bd.QueryRow(row=r, queries=self._q.pop(0) if self._q else ["x"]) for r in rows])
        self.calls.append("judge")
        v = self._v.pop(0)
        return bd.Judgements(rows=[bd.Judgement(row=r, **v) for r in rows])


class FakeRetriever:
    def __init__(self, by_query):
        self.by_query, self.asked = by_query, []

    async def retrieve(self, erp, want, queries):
        self.asked.append(list(queries))
        return [c for q in queries for c in self.by_query.get(q, [])]


import pytest


@pytest.fixture(autouse=True)
def _no_audit_for_fake_runs(request, monkeypatch):
    if "t2" not in request.fixturenames:  # the unit tests use a made-up run and user, which the audit table's foreign keys refuse
        monkeypatch.setattr(item_rag.audit, "record", lambda *a, **k: None)


def want(name="Plastic paint", part="material_items"):
    return item_rag.Want(f"{part}|{name.lower()}", name, part, "دهان واجهات")


async def test_a_judged_real_item_becomes_a_suggestion_with_its_reason():
    ctx = FakeCtx([["دهان"]], [{"candidate_number": 1, "reason": "نفس المادة", "confident": True}])
    out = await item_rag.resolve(ctx, [want()], FakeRetriever({"دهان": [{"name": "PNT-1", "item_name": "دهان بلاستيك"}, {"name": "PNT-2", "item_name": "دهان زيت"}]}))
    r = out["material_items|plastic paint"]
    assert r["suggestion"] == {"item": "PNT-1", "item_label": "دهان بلاستيك", "reason": "نفس المادة"}
    assert [o["item"] for o in r["options"]] == ["PNT-2"]  # the suggestion is not repeated among the other options


async def test_a_number_outside_the_retrieved_candidates_is_rejected():
    ctx = FakeCtx([["دهان"]], [{"candidate_number": 9, "reason": "invented", "confident": True}])
    out = await item_rag.resolve(ctx, [want()], FakeRetriever({"دهان": [{"name": "PNT-1", "item_name": "دهان بلاستيك"}]}))
    assert out["material_items|plastic paint"]["suggestion"] is None


async def test_one_refinement_round_at_most():
    ctx = FakeCtx([["دهان"], ["paint"], ["more"]], [{"candidate_number": None, "reason": "no", "refine": True}, {"candidate_number": None, "reason": "still no", "refine": True}, {"candidate_number": None, "reason": "x", "refine": True}])
    ret = FakeRetriever({"دهان": [{"name": "A", "item_name": "a"}], "paint": [{"name": "B", "item_name": "b"}]})
    out = await item_rag.resolve(ctx, [want()], ret)
    assert ctx.calls == ["queries", "judge", "queries", "judge"]  # two rounds, never three
    assert out["material_items|plastic paint"]["suggestion"] is None and len(ret.asked) == 2


async def test_the_second_round_can_find_it():
    ctx = FakeCtx([["دهان"], ["paint"]], [{"candidate_number": None, "reason": "no", "refine": True}, {"candidate_number": 2, "reason": "found", "confident": True}])
    ret = FakeRetriever({"دهان": [{"name": "A", "item_name": "a"}], "paint": [{"name": "B", "item_name": "b"}]})
    out = await item_rag.resolve(ctx, [want()], ret)
    assert out["material_items|plastic paint"]["suggestion"]["item"] == "B"  # the candidates of both rounds are kept


async def test_a_replay_does_not_pay_again():
    ctx = FakeCtx([["دهان"]], [{"candidate_number": 1, "reason": "r"}])
    ret = FakeRetriever({"دهان": [{"name": "PNT-1", "item_name": "x"}]})
    await item_rag.resolve(ctx, [want()], ret)
    n = len(ctx.calls)
    again = await item_rag.resolve(ctx, [want()], ret)
    assert len(ctx.calls) == n and again["material_items|plastic paint"]["suggestion"]["item"] == "PNT-1"


async def test_only_the_first_items_are_sent_to_retrieval():
    ctx = FakeCtx([], [{"candidate_number": None, "reason": "n"}] * 20)
    ws = [want(f"item {i}") for i in range(item_rag.MAX_ITEMS + 5)]
    out = await item_rag.resolve(ctx, ws, FakeRetriever({}))
    assert len(out) == item_rag.MAX_ITEMS


async def test_through_the_agent_the_item_stays_empty_until_the_engineer_accepts(client, dbs, t2):  # noqa: F811
    t2["item_search"].mock(side_effect=lambda req: httpx.Response(200, json={"message": {"data": [PAINT] if req.url.params.get("search") in ("دهان", "Paint") else (
        [{"name": "LAB-1", "item_name": "Painter", "item_group": "Labor"}] if req.url.params.get("search") == "Painter" else (
            [{"name": "EQ-9", "item_name": "Scaffolding", "item_group": "Equipment"}] if req.url.params.get("search") == "Scaffolding" else []))}}))

    def model(request):
        text = json.dumps(json.loads(request.content)["messages"], ensure_ascii=False)
        if "## Choosing the real ERP item" in text:
            t2["seen"].append("judge")
            rows = [int(r) for r in re.findall(r"### row (\d+)", text)]
            return completion({"content": json.dumps({"rows": [{"row": r, "candidate_number": 1, "reason": "نفس مادة الدهان", "confident": True} for r in rows]})})
        return fake_model(t2["seen"])(request)
    import respx
    respx.post(LLM).mock(side_effect=model)
    done = await run_to_end(client, t2, [LINES[3]])
    assert done["status"] == "completed", done
    tpl = done["output"]["templates"][0]
    paint = next(b for b in tpl["breakdown"] if b["item_label"] == "Plastic paint")
    assert paint["item"] is None and tpl["blocked"]  # not taken for the engineer (M-38)
    assert paint["suggestion"] == {"item": "PNT-1", "item_label": "دهان بلاستيك - Plastic Paint", "reason": "نفس مادة الدهان"}
    assert [x for x in t2["seen"] if x in ("queries", "judge")] == ["queries", "judge"]  # Painter and Scaffolding matched by name and skipped retrieval
    assert t2["posts"].call_count == 0
    events = (await dbs.execute(select(AuditEvent).where(AuditEvent.event == "item_retrieval"))).scalars().all()
    assert len(events) == 1 and set(events[0].after) == {"items", "queries", "candidates", "suggested", "rounds"} and "PNT-1" not in json.dumps(events[0].after)


def test_the_judge_sees_the_suggested_unit_as_a_hint():
    from app.agents.departments.tender import breakdown as bd
    cands = [{"name": "Portland cement 50 kg bag", "item_group": "Materials", "stock_uom": "Bag"}]
    p = bd.judge_prompt([(1, "أسمنت بورتلاندي", "material", "خرسانة", cands, "bag")])
    assert "Suggested unit: bag" in p and "(Materials, Bag)" in p
    assert "Suggested unit" not in bd.judge_prompt([(1, "x", "material", "y", cands)])  # older callers without a unit still work
    assert "Never reject the only right resource" in bd.JUDGE_RULES
