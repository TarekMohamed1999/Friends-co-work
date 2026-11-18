"""T2's item retrieval: an agentic RAG between the model's suggested resource names and the real ERP Items (spec docs/agents/tender-breakdown-engineer.md, step 7).

Steps for the suggestions an exact name or code did not settle: (1) the model writes a few short search queries per suggestion (Arabic, English, synonym,
head noun); (2) the code runs them through the ERP item search as the signed-in user, merges and ranks the hits; (3) the model judges which candidate is the
same resource, or none, and may ask for ONE more search round with new words; (4) the code checks the chosen number is a real retrieved candidate that fits the
part. The result is a *suggestion* for the engineer to accept: the agent never sets the item itself and never creates one (M-38, M-63). Retrieval sits behind
`Retriever`, so a vector index can replace the live search later. Query results and judgments are kept in the run's memo, so a replay costs nothing."""

from dataclasses import dataclass
from typing import Protocol

from app.agents.context import AgentContext
from app.agents.departments.tender import breakdown as bd
from app.agents.departments.tender.erp_reads import search_items
from app.agents.departments.tender.item_map import closeness
from app.agents.departments.tender.text import normalise_text
from app.core import db as cwdb
from app.erp.errors import ErpError
from app.services import audit

MAX_ITEMS = 60  # suggestions sent to retrieval per run; the rest keep the nearest options only
BATCH = 15
TOP = 8
MAX_QUERIES = 4
PART_NAMES = {"material_items": "material", "labor_items": "labour", "subcontract_items": "subcontract", "equipment_items": "equipment"}


@dataclass
class Want:
    key: str  # "<part>|<normalised name>": one retrieval per distinct name and part
    name: str
    part: str
    line: str  # the BOQ line text the suggestion is for
    unit: str = ""  # the unit the suggestion's quantity was given in (prompt t2-8), a hint for the judge


class Retriever(Protocol):
    async def retrieve(self, erp, want: Want, queries: list[str]) -> list[dict]:
        """Real ERP Items (name = code, item_name, item_group, stock_uom), best first, at most TOP."""


class LiveRetriever:
    """The ERP's own item search, run once per query, as the signed-in user; hits merged by code and ranked by closeness to the wanted name and by how many queries found them."""

    async def retrieve(self, erp, want: Want, queries: list[str]) -> list[dict]:
        found: dict[str, dict] = {}
        for q in queries:
            try:
                rows = await search_items(erp, q[:60], limit=8, table=want.part)
            except ErpError as e:
                if e.type in ("SessionExpired", "AuthenticationError"):
                    raise
                continue
            for r in rows:
                hit = found.setdefault(r["name"], {**r, "hits": 0})
                hit["hits"] += 1
        ranked = sorted(found.values(), key=lambda r: closeness(want.name, r.get("item_name") or "") + 0.05 * min(r["hits"], 3), reverse=True)
        return [{"name": r["name"], "item_name": r.get("item_name") or r["name"], "item_group": r.get("item_group"), "stock_uom": r.get("stock_uom")} for r in ranked[:TOP]]


def _clean(queries: list[str], want: Want) -> list[str]:
    out, seen = [], set()
    for q in [want.name, *queries]:
        q = (q or "").strip()
        k = normalise_text(q)
        if len(q) >= 2 and k not in seen:
            seen.add(k)
            out.append(q[:60])
    return out[:MAX_QUERIES + 1]


async def resolve(ctx: AgentContext, wants: list[Want], retriever: Retriever | None = None) -> dict[str, dict]:
    """For each want: {"suggestion": {item, item_label, reason} | None, "options": [{item, item_label}]}. Nothing here sets an item."""
    retriever = retriever or LiveRetriever()
    memo: dict = ctx.recall("rag") or {}
    todo = [w for w in wants[:MAX_ITEMS] if w.key not in memo]
    stats = {"items": len(todo), "queries": 0, "candidates": 0, "suggested": 0, "rounds": 0}
    for i in range(0, len(todo), BATCH):
        batch = todo[i:i + BATCH]
        cands: dict[str, list[dict]] = {}
        queries: dict[str, list[str]] = {}
        seen_names: dict[str, list[str]] = {w.key: [] for w in batch}
        pending = list(batch)
        for rnd in range(2):  # round 0: first search; round 1: one refinement for the rows the judge could not settle
            if not pending:
                break
            stats["rounds"] += 1
            res = await ctx.run_json(bd.QUERY_RULES, bd.query_prompt([(n, w.name, PART_NAMES.get(w.part, w.part), w.line, seen_names[w.key]) for n, w in enumerate(pending, start=1)]), bd.QueryRows)
            asked = {r.row: r.queries for r in res.rows}
            for n, w in enumerate(pending, start=1):
                qs = [q for q in _clean(asked.get(n, []), w) if q not in queries.get(w.key, [])]
                queries.setdefault(w.key, []).extend(qs)
                stats["queries"] += len(qs)
                merged = {c["name"]: c for c in cands.get(w.key, [])}
                for c in await retriever.retrieve(ctx.erp, w, qs):
                    merged.setdefault(c["name"], c)
                cands[w.key] = list(merged.values())[:TOP]
            judge_rows = [(n, w) for n, w in enumerate(pending, start=1) if cands.get(w.key)]
            verdicts: dict[int, bd.Judgement] = {}
            if judge_rows:
                jr = await ctx.run_json(bd.JUDGE_RULES, bd.judge_prompt([(n, w.name, PART_NAMES.get(w.part, w.part), w.line, cands[w.key], w.unit) for n, w in judge_rows]), bd.Judgements)
                verdicts = {j.row: j for j in jr.rows}
            again = []
            for n, w in enumerate(pending, start=1):
                v, cs = verdicts.get(n), cands.get(w.key, [])
                pick = v.candidate_number if v and v.candidate_number and 1 <= v.candidate_number <= len(cs) else None  # only a real retrieved candidate counts
                sugg = None
                if pick is not None:
                    c = cs[pick - 1]
                    sugg = {"item": c["name"], "item_label": c["item_name"], "reason": (v.reason or "").strip()[:200]}
                    stats["suggested"] += 1
                options = [{"item": c["name"], "item_label": c["item_name"]} for c in cs]
                if sugg:
                    options = [o for o in options if o["item"] != sugg["item"]]
                memo[w.key] = {"suggestion": sugg, "options": options[:3]}
                if sugg is None and v is not None and v.refine and rnd == 0:
                    seen_names[w.key] = [c["item_name"] for c in cs]
                    again.append(w)
            pending = again
            stats["candidates"] += sum(len(cands.get(w.key, [])) for w in batch) if rnd == 0 else 0
        ctx.remember("rag", memo)
    if todo:
        async with cwdb.session_maker()() as db:  # counts only
            audit.record(db, "item_retrieval", ctx.user_id, "run", ctx.run_id, after=stats)
            await db.commit()
    return {w.key: memo[w.key] for w in wants if w.key in memo}
