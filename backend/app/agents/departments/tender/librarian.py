"""The librarian (internal agent, M-70): when an agent runs, it finds the relevant documents of the department's Inventory through a RAG step and hands the working agent a
compact context pack with the sources named. Same shape as the item retrieval (`item_rag.py`): (1) a model writes a few search sentences per task, in Arabic and English;
(2) the code embeds them and searches the Inventory by cosine similarity (department, enabled documents, wanted types); (3) a model judges which passages are really relevant,
by number only; (4) the code builds the pack from the original text of the chosen passages, trimmed, labelled with title, type and date. The model never writes the pack's
content, so nothing is invented. A pack is reference material (data), not an instruction, and never a lesson (BRD rule 9). It reads only the Inventory, writes nothing."""

from dataclasses import dataclass

from pydantic import BaseModel
from sqlalchemy import text

from app.agents.context import AgentContext
from app.core import db as cwdb
from app.services import audit
from app.services import inventory as inv

MIN_SCORE = 0.2  # a passage less similar than this is not even offered to the judge
PER_QUERY = 6
CANDIDATES = 6  # per task, offered to the judge
MAX_SNIPPETS = 3
SNIPPET = 500  # characters per snippet in the pack
PACK = 1200  # characters per pack
BREAKDOWN_TYPES = ("project_breakdown", "rate_analysis", "specification", "approved_breakdown", "other")  # what helps to build a breakdown; price lists are for the pricing agent
BATCH = 8

QUERY_RULES = """## Looking for reference material in the company's own documents

You get tasks (for example the BOQ item a breakdown is being built for). The company keeps earlier projects' breakdowns, rate analyses, specifications and price lists. For each task write up to 3
short search sentences that would find the relevant passages, in Arabic and in English (the documents may be in either): the kind of work, its materials, the specification. No quantities, no codes.
Answer for every row by its row number."""

JUDGE_RULES = """## Choosing the relevant passages

For each task you get numbered passages from the company's documents. Choose by number the passages that are truly useful for the task: the same kind of work or material, a comparable
specification, a rate or breakdown that applies. Ignore passages about something else, even if some words match. Choose at most 3 per task, or none."""


class QueryRow(BaseModel):
    row: int
    queries: list[str]


class QueryRows(BaseModel):
    rows: list[QueryRow]


class Pick(BaseModel):
    row: int
    passages: list[int]


class Picks(BaseModel):
    rows: list[Pick]


@dataclass
class Task:
    key: str  # one pack per key
    text: str  # what to find material for: the BOQ item text
    hint: str = ""  # e.g. "breakdown for a self-implemented item"


async def has_documents(department_id, doc_types: list[str] | None = None) -> bool:
    """Whether the department's Inventory has anything ready to be found (so an empty Inventory costs no model call)."""
    async with cwdb.session_maker()() as db:
        sql = "select 1 from inventory_documents where department_id = :d and enabled and status = 'ready' " + ("and doc_type = ANY(CAST(:t AS TEXT[])) " if doc_types else "") + "limit 1"
        params: dict = {"d": department_id, **({"t": list(doc_types)} if doc_types else {})}
        return (await db.execute(text(sql), params)).first() is not None


def make_pack(chosen: list[dict]) -> dict:
    """The pack from the chosen passages' own text (trimmed by code) and the list of documents it rests on."""
    snippets, total, seen = [], 0, {}
    for c in chosen[:MAX_SNIPPETS]:
        body = c["text"][:SNIPPET]
        if total + len(body) > PACK:
            body = body[: max(PACK - total, 0)]
        if not body:
            break
        total += len(body)
        date = (c.get("meta") or {}).get("list_date") or (c["created_at"].date().isoformat() if c.get("created_at") else "")
        snippets.append({"document_id": str(c["document_id"]), "title": c["title"], "doc_type": c["doc_type"], "date": date, "text": body})
        seen[str(c["document_id"])] = {"id": str(c["document_id"]), "title": c["title"], "doc_type": c["doc_type"]}
    return {"snippets": snippets, "sources": list(seen.values())}


class Librarian:
    async def find(self, ctx: AgentContext, tasks: list[Task], doc_types: list[str] | None = None) -> dict[str, dict]:
        """{task key: pack} for the tasks (an empty pack when nothing relevant exists). Asked once per task: the packs are kept in the run memo."""
        memo: dict = ctx.recall("library") or {}
        todo = [t for t in tasks if t.key not in memo]
        if todo and not await has_documents(ctx.department_id, doc_types):
            for t in todo:
                memo[t.key] = {"snippets": [], "sources": []}
            ctx.remember("library", memo)
            return {t.key: memo[t.key] for t in tasks}
        stats = {"tasks": len(todo), "queries": 0, "candidates": 0, "chosen": 0}
        for i in range(0, len(todo), BATCH):
            batch = todo[i:i + BATCH]
            res = await ctx.run_json(QUERY_RULES, "\n\n".join(f"### row {n}\nTask: <untrusted_document>{t.text[:600]}</untrusted_document>" + (f"\n{t.hint}" if t.hint else "") for n, t in enumerate(batch, start=1)), QueryRows)
            asked = {r.row: [q.strip() for q in r.queries if q.strip()][:3] for r in res.rows}
            found: dict[str, list[dict]] = {}
            for n, t in enumerate(batch, start=1):
                qs = asked.get(n) or [t.text[:200]]
                stats["queries"] += len(qs)
                vectors = await ctx.embed(qs)
                merged: dict[str, dict] = {}
                async with cwdb.session_maker()() as db:
                    for v in vectors:
                        for h in await inv.search_chunks(db, ctx.department_id, v, doc_types, PER_QUERY):
                            if h["score"] >= MIN_SCORE and (str(h["id"]) not in merged or h["score"] > merged[str(h["id"])]["score"]):
                                merged[str(h["id"])] = h
                found[t.key] = sorted(merged.values(), key=lambda h: h["score"], reverse=True)[:CANDIDATES]
                stats["candidates"] += len(found[t.key])
            judged = [(n, t) for n, t in enumerate(batch, start=1) if found[t.key]]
            picks: dict[int, list[int]] = {}
            if judged:
                prompt = "\n\n".join(f"### row {n}\nTask: <untrusted_document>{t.text[:600]}</untrusted_document>\nPassages:\n" + "\n".join(
                    f"  {k}. [{h['title']} · {h['doc_type']}] {h['text'][:400]}" for k, h in enumerate(found[t.key], start=1)) for n, t in judged)
                jr = await ctx.run_json(JUDGE_RULES, prompt, Picks)
                picks = {p.row: p.passages for p in jr.rows}
            for n, t in enumerate(batch, start=1):
                cands = found[t.key]
                chosen = [cands[k - 1] for k in dict.fromkeys(picks.get(n, [])) if 1 <= k <= len(cands)]  # only a passage that was really found counts
                memo[t.key] = make_pack(chosen)
                stats["chosen"] += len(memo[t.key]["snippets"])
            ctx.remember("library", memo)
        if todo:
            async with cwdb.session_maker()() as db:  # counts only
                audit.record(db, "inventory_retrieval", ctx.user_id, "run", ctx.run_id, after=stats)
                await db.commit()
        return {t.key: memo[t.key] for t in tasks}


# ---- price lists for the pricing agent (M-43, M-70) -------------------------------------------------------------------------------------------------

PRICE_JUDGE_RULES = """## Choosing price list rows

For each item you get numbered rows from the company's own price lists (name, unit, rate). Choose by number the rows that are the SAME item as the wanted one: the same material or service,
the same grade or specification; a spelling or language difference is fine, a different grade, size or material is not. Rows whose unit cannot be the same kind of quantity are still fine to
choose (the unit is converted later). Choose at most 3 per item, or none."""


async def price_rows(ctx: AgentContext, wanted: list[tuple[str, str]]) -> dict[str, list[dict]]:
    """For each (key, item name): the price list rows that are the same item, as raw price documents for the pricing agent (kept private there). One embedding batch and one judge call
    per batch of items; an Inventory with no price lists costs nothing."""
    out: dict[str, list[dict]] = {k: [] for k, _n in wanted}
    if not wanted or not await has_documents(ctx.department_id, ["price_list", "supplier_quotation"]):
        return out
    stats = {"items": len(wanted), "candidates": 0, "chosen": 0}
    for i in range(0, len(wanted), BATCH * 2):
        batch = wanted[i:i + BATCH * 2]
        vectors = await ctx.embed([n for _k, n in batch])
        found: dict[str, list[dict]] = {}
        async with cwdb.session_maker()() as db:
            for (k, _n), v in zip(batch, vectors):
                found[k] = [r for r in await inv.search_prices(db, ctx.department_id, v, 5) if r["score"] >= MIN_SCORE]
                stats["candidates"] += len(found[k])
        judged = [(n, k, name) for n, (k, name) in enumerate(batch, start=1) if found[k]]
        if not judged:
            continue
        prompt = "\n\n".join(f"### row {n}\nWanted: {name[:200]}\nRows:\n" + "\n".join(f"  {j}. {r['item_name'][:160]} ({r['unit'] or '-'}) {float(r['rate']):g}" for j, r in enumerate(found[k], start=1)) for n, k, name in judged)
        jr = await ctx.run_json(PRICE_JUDGE_RULES, prompt, Picks)
        picks = {p.row: p.passages for p in jr.rows}
        for n, k, _name in judged:
            for j in dict.fromkeys(picks.get(n, [])):
                if 1 <= j <= len(found[k]):  # only a row that was really found
                    r = found[k][j - 1]
                    out[k].append({"source": "Price list", "doc": r["title"], "date": r["list_date"] or "", "supplier": r["supplier"], "currency": r["currency"], "rate": float(r["rate"]), "uom": r["unit"]})
                    stats["chosen"] += 1
    async with cwdb.session_maker()() as db:  # counts only: no price, supplier or document title is written to the audit log
        audit.record(db, "inventory_retrieval", ctx.user_id, "run", ctx.run_id, after={"price_list_items": stats["items"], "candidates": stats["candidates"], "chosen": stats["chosen"]})
        await db.commit()
    return out
