"""T2 BOQ breakdown engineer (spec docs/agents/tender-breakdown-engineer.md).

Each BOQ line is matched to the ERP's Work Item Templates by description (`matching.py`, code). When more than one different template fits the
agent asks the engineer (M-27). A line the code cannot settle ("check") goes to the model, which may only choose from the shortlist. A line with
no template gets a proposed template: the breakdown copied from the closest existing template, completed by the model (equipment and tools
considered, M-37, M-40, labelled "model knowledge – check"), every item mapped to an existing ERP Item (never created, M-38), and a title from
T3 (M-34). The agent writes nothing to the ERP; the Push action creates the approved templates."""

from pydantic import BaseModel

from app.agents.base import AgentDefinition, localized
from app.agents.context import AgentContext
from app.agents.departments.tender import breakdown as bd
from app.agents.departments.tender import item_rag
from app.agents.departments.tender import librarian
from app.agents.departments.tender.consistency import ConsistencyReviewer
from app.agents.departments.tender.erp_reads import V1, is_session_error, item_names, read_template_breakdown, read_templates
from app.agents.departments.tender.item_map import map_item
from app.agents.departments.tender.item_summariser import ItemSummariser, TitleLine, recheck
from app.agents.departments.tender.matching import TemplateMatcher
from app.agents.departments.tender.text import normalise_text
from app.agents.departments.tender.title_rules import UOMS
from app.agents.departments.tender.source_lines import SourceLine, lines_from_run, lines_from_text
from app.agents.registry import register
from app.erp.errors import ErpError
from app.services import learning
from app.services.intake import IntakeError

MAX_LINES = 500
MAX_QUESTIONS = 10
SIMILAR = 0.2  # a candidate at least this close lends its breakdown to a line with no template
CHOOSE_BATCH, SUGGEST_BATCH = 8, 5


class CandidateOut(BaseModel):
    template: str
    template_name: str
    uom: str | None
    score: float
    reasons: list[str]


class MatchLine(BaseModel):
    boq_item_no: str
    description: str
    unit: str | None
    status: str  # match | chosen (the engineer picked) | suggested (the model picked from the shortlist) | check | none
    template: str | None
    template_name: str | None
    reason: str | None
    candidates: list[CandidateOut]
    ambiguous: bool
    problems: list[str]
    needs_template: bool
    quantity: float | None = None
    section: str = ""
    part: str = "main"
    approved: bool = False


class MatchOutput(BaseModel):
    answer: str
    lines: list[MatchLine]
    templates: list[TitleLine]  # proposed templates for the lines with no template: title and breakdown together (M-34)
    no_template: list[str]
    material_gaps: list[str]  # materials the ERP has no Item for: for the stock department, never created
    warnings: list[dict]


@register
class BreakdownEngineer(AgentDefinition):
    slug = "tender.breakdown_engineer"
    department = "tender"
    code_driven = True
    uses_model = True
    names = {"en": "BOQ breakdown engineer", "ar": "مهندس تفصيل بنود جدول الكميات"}
    descriptions = {"en": "Matches each BOQ line to an existing Work Item Template, or proposes a template with its breakdown when there is none.",
                    "ar": "يطابق كل بند في جدول الكميات مع قالب بند عمل موجود، أو يقترح قالبًا بتفصيله عند عدم وجوده."}
    required_capabilities: list[str] = []
    prompt_version = "t2-8"
    input_fields = [
        {"key": "boq_run", "type": "text", "required": False, "label_en": "BOQ parser run (id)", "label_ar": "تشغيل قارئ جدول الكميات (المعرّف)"},
        {"key": "lines", "type": "text", "required": False, "label_en": "Or paste BOQ lines (one per line)", "label_ar": "أو الصق بنودًا (بند في كل سطر)"},
        {"key": "style", "type": "text", "required": False, "label_en": "Breakdown style: self or subcontract (empty: you will be asked)", "label_ar": "نمط التفصيل: self أو subcontract (اتركه فارغًا لتُسأل)"},
    ]
    output_schema = MatchOutput
    erp_read_methods = {V1 + "list_work_item_templates", V1 + "list_item_options", V1 + "get_tender_view"}
    # The agent itself writes nothing. These are what the Push action may call, as proposals the engineer confirms (M-33, M-36).
    erp_write_methods = {V1 + "create_work_item_template", V1 + "create_work_item_template_draft", V1 + "add_boq_lines"}

    def step_label(self, ctx) -> str:
        return "Matching BOQ lines to templates"

    def after_edit(self, output: dict) -> dict:
        for ln in output["templates"]:
            recheck(ln)
        output["material_gaps"] = sorted({b["item_label"] for t in output["templates"] for b in t["breakdown"] if b["table"] == "material_items" and not b.get("item")})
        return output

    # ---- model steps ----------------------------------------------------------
    async def _choose(self, ctx: AgentContext, todo: list[tuple[SourceLine, object]]) -> dict[str, dict]:
        """For lines the code could not settle: the model picks one template of the shortlist, or none. Returns {line no: {template, reason}}."""
        saved = ctx.recall("choices")
        if saved is not None:
            return saved
        out: dict[str, dict] = {}
        instructions = bd.HEAD + "\n\n" + bd.CHOOSE_RULES
        for i in range(0, len(todo), CHOOSE_BATCH):
            chunk = todo[i:i + CHOOSE_BATCH]
            items = [(n, ln.text, ln.parent_text, [(k, c.template_name, c.uom) for k, c in enumerate(m.candidates[:5], start=1)]) for n, (ln, m) in enumerate(chunk, start=1)]
            res = await ctx.run_json(instructions, bd.choose_prompt(items), bd.Choices)
            for ch in res.rows:
                if 1 <= ch.row <= len(chunk):
                    ln, m = chunk[ch.row - 1]
                    ok = ch.template_number is not None and 1 <= ch.template_number <= min(5, len(m.candidates))
                    out[ln.no] = {"template": m.candidates[ch.template_number - 1].template if ok else None, "reason": ch.reason[:300]}  # outside the shortlist = none
        ctx.remember("choices", out)
        return out

    async def _suggest_one(self, ctx: AgentContext, ln: SourceLine, have: list[dict], style: str | None, examples: list[dict], refs: list[dict] | None = None) -> list[dict]:
        """Model knowledge for one item: what the copied breakdown lacks, or the whole breakdown when no similar template exists. [{table, item_name, qty}].
        One call per item, so the page can show each item as it is done; the answer is kept in the memo, so a replay does not pay again."""
        key = f"suggest:{ln.no}"
        saved = ctx.recall(key)
        if saved is not None:
            return saved
        instructions = bd.HEAD + "\n\n" + bd.suggest_rules(bool(style))
        prompt = bd.suggest_prompt([(1, ln.text, ln.parent_text, have, style, examples, refs or [], ln.uom)])
        res = await ctx.run_json(instructions, prompt, bd.Suggestions, temperature=0)
        out: list[dict] = []
        for r in res.rows:
            if r.row == 1:
                out = [{"table": x.table, "item_name": x.item_name.strip()[:140], "qty": x.qty_per_unit, "unit": x.unit.strip()[:20], "basis": x.basis.strip()[:200]}
                       for x in r.lines if x.item_name.strip()]
        ctx.remember(key, out)
        return out

    async def _breakdown_for(self, ctx: AgentContext, ln: SourceLine, m, style: str, item_cache: dict, read_cache: dict, gaps: set[str], references: list[dict]) -> list[dict]:
        """One item's breakdown. The style leans it, it does not fix it: the closest existing templates built the same way are read to learn the balance between the parts (M-66);
        a close one lends its breakdown; the model completes it; every suggested item is mapped to a real ERP Item or searched with the item retrieval (M-63)."""
        examples: list[dict] = []
        for c in [c for c in m.candidates if c.score >= SIMILAR / 2][:5]:
            if c.template not in read_cache:
                try:
                    read_cache[c.template] = await read_template_breakdown(ctx.erp, c.template)
                except ErpError as e:
                    if is_session_error(e):
                        raise
                    read_cache[c.template] = []
            have = read_cache[c.template]
            if not have or bd.style_of(have) != style:
                continue
            names = await item_names(ctx.erp, [h["item"] for h in have])
            examples.append({"name": c.template_name, "style": style, "score": c.score,
                             "lines": [{"table": h["table"], "item": h["item"], "item_label": names.get(h["item"], h["item"]), "qty_per_unit": h["qty_per_unit"]} for h in have]})
        copied = [dict(x) | {"source": f"similar template: {examples[0]['name'][:80]}"} for x in examples[0]["lines"]] if examples and examples[0]["score"] >= SIMILAR else []
        pack = (await librarian.Librarian().find(ctx, [librarian.Task(f"bd:{ln.no}", ln.source, f"A breakdown is being built for this item (style: {style}).")], list(librarian.BREAKDOWN_TYPES)))[f"bd:{ln.no}"]
        references.extend(pack["sources"])
        suggestions = await self._suggest_one(ctx, ln, copied, style, examples, pack["snippets"])
        mapped = [await map_item(ctx.erp, s["item_name"], item_cache, s["table"]) for s in suggestions]
        wants: dict[str, item_rag.Want] = {}
        for s, mi in zip(suggestions, mapped):
            if mi.code is None:
                key = f"{s['table']}|{normalise_text(s['item_name'])}"
                wants.setdefault(key, item_rag.Want(key, s["item_name"], s["table"], ln.source, s.get("unit", "")))
        found = await item_rag.resolve(ctx, list(wants.values())) if wants else {}
        b = list(copied)
        for s, mi in zip(suggestions, mapped):
            rag = found.get(f"{s['table']}|{normalise_text(s['item_name'])}") if mi.code is None else None
            b.append({"table": s["table"], "item": mi.code, "item_label": mi.name or s["item_name"], "qty_per_unit": s["qty"],
                      "unit": s.get("unit", ""), "basis": s.get("basis", ""), "source": "model knowledge – check",
                      "match": mi.how if mi.code else "", "options": (rag["options"] if rag and (rag["options"] or rag["suggestion"]) else mi.options), "suggestion": rag["suggestion"] if rag else None})
            if mi.code is None and s["table"] == "material_items":
                gaps.add(s["item_name"])
        return b

    # ---- the agent --------------------------------------------------------------
    def plan_steps(self, ctx) -> list[str]:
        return localized(ctx, [("Read the BOQ lines and the ERP templates", "قراءة بنود جدول الكميات وقوالب النظام"), ("Match each line to a template (ask when two fit)", "مطابقة كل بند مع قالب (والسؤال عند تساوي قالبين)"),
                               ("Let the model choose among close matches", "ترك النموذج يختار بين المطابقات القريبة"), ("Write titles and check duplicates", "كتابة العناوين وفحص التكرار"),
                               ("Choose the breakdown style and build breakdowns", "اختيار نمط التفصيل وبناء التفصيل"),
                               ("Check consistency across similar items", "فحص الاتساق بين البنود المتشابهة"), ("Prepare the result", "تجهيز النتيجة")])

    async def run_code(self, ctx: AgentContext) -> dict:
        if (ctx.fields.get("boq_run") or "").strip():
            lines = await lines_from_run(ctx.user_id, ctx.fields["boq_run"])
        elif (ctx.fields.get("lines") or "").strip():
            lines = lines_from_text(ctx.fields["lines"])
        else:
            raise IntakeError("MissingInput", "Give a BOQ parser run or paste the BOQ lines")
        warnings: list[dict] = []
        if len(lines) > MAX_LINES:
            warnings.append({"type": "too_many", "message": f"Only the first {MAX_LINES} of {len(lines)} lines were used."})
            lines = lines[:MAX_LINES]
        rows = await read_templates(ctx.erp)
        if not rows:
            warnings.append({"type": "empty_library", "message": "The ERP has no Work Item Templates to match against."})
        matcher = TemplateMatcher.from_rows(rows)

        await ctx.plan_to(1)
        # 1. code matching; a question when two templates fit (M-27)
        decided: dict[str, dict] = {}
        matches = {}
        asked = 0
        for ln in lines:
            m = matcher.match(ln.no, ln.text, ln.uom, ln.parent_text)
            matches[ln.no] = m
            d = {"status": m.status, "template": None, "name": None, "reason": None}
            if m.ambiguous and asked < MAX_QUESTIONS:
                asked += 1
                opts = [{"label": c.template_name[:110], "value": c.template} for c in m.candidates[:4]] + [{"label": "None of these", "value": "none"}]
                answer = await ctx.ask_keyed(f"tpl:{ln.no}", f'BOQ line {ln.no}: more than one template fits "{ln.text[:120]}". Which one?', opts, allow_free_text=False)
                if answer != "none":
                    chosen = next((c for c in m.candidates if c.template == answer), None)
                    d.update(status="chosen", template=answer, name=chosen.template_name if chosen else answer)
                else:
                    d["status"] = "none"
            elif m.status == "match":
                d.update(template=m.candidates[0].template, name=m.candidates[0].template_name)
            decided[ln.no] = d

        # 2. the model chooses among the shortlist for lines the code could not settle (step 3)
        await ctx.plan_to(2)
        check = [(ln, matches[ln.no]) for ln in lines if decided[ln.no]["status"] == "check"]
        if check:
            picks = await self._choose(ctx, check)
            for ln, m in check:
                pick = picks.get(ln.no)
                if pick and pick["template"]:
                    c = next(c for c in m.candidates if c.template == pick["template"])
                    decided[ln.no].update(status="suggested", template=c.template, name=c.template_name, reason=pick["reason"])
                else:
                    decided[ln.no].update(status="none", reason=(pick or {}).get("reason"))

        # 3. lines with no template, one item after another so the page shows each item as soon as it is done: the titles first (T3, M-34), then for each item the engineer's
        #    style (M-66), then its breakdown from the closest template of that style and the model's knowledge, items mapped to ERP Items (M-63)
        await ctx.plan_to(3)
        none_lines = [ln for ln in lines if decided[ln.no]["template"] is None]
        out_lines: list[MatchLine] = []
        for ln in lines:
            m, d = matches[ln.no], decided[ln.no]
            out_lines.append(MatchLine(boq_item_no=ln.no, description=ln.text, unit=ln.uom, status=d["status"], template=d["template"], template_name=d["name"], reason=d["reason"],
                                       candidates=[CandidateOut(template=c.template, template_name=c.template_name, uom=c.uom, score=c.score, reasons=c.reasons) for c in m.candidates[:3]],
                                       ambiguous=m.ambiguous, problems=m.problems, needs_template=d["template"] is None, quantity=ln.qty, section=ln.section, part=ln.part))
        none_ids = [x.boq_item_no for x in out_lines if x.needs_template]
        matched = sum(1 for x in out_lines if x.template)
        ar = ctx.language == "ar"
        done: dict[str, dict] = ctx.recall("done_items") or {}  # finished proposals, kept across the questions, so a replay does not redo an item
        gaps: set[str] = set(ctx.recall("gaps") or [])

        def snapshot(answer: str) -> dict:
            return MatchOutput(answer=answer, lines=out_lines, templates=[TitleLine(**done[x]) for x in none_ids if x in done], no_template=none_ids,
                               material_gaps=sorted(gaps), warnings=warnings).model_dump()

        if none_lines:
            if done:
                await ctx.publish_partial(snapshot(f"Working: {len(done)} of {len(none_lines)} items done."))
            existing = [r["template_name"] for r in rows if r.get("template_name")]
            categories = sorted({r["category"] for r in rows if r.get("category")})
            uoms = sorted({r["uom"] for r in rows if r.get("uom")} | set(UOMS))
            titles = {tl.boq_item_no: tl for tl in await ItemSummariser().titles_for(ctx, none_lines, existing, categories, uoms)}

            await ctx.plan_to(4)
            sticky = bd.normalise_style(ctx.fields.get("style"))  # a style given on the form applies to every item; "all remaining" answers set it too
            item_cache = ctx.recall("items") or {}
            read_cache: dict[str, list[dict]] = {}
            for k, ln in enumerate(none_lines, start=1):
                if sticky:
                    style = sticky
                else:
                    answer = await ctx.ask_keyed(
                        f"style:{ln.no}", f'BOQ line {ln.no}: "{ln.text[:140]}" has no template. How will this item be done?',
                        [{"label": "Self implementation (our materials, labour and equipment)", "value": "self"}, {"label": "Subcontract (the work is done by a subcontractor)", "value": "subcontract"},
                         {"label": "Self implementation for all remaining items", "value": "self_all"}, {"label": "Subcontract for all remaining items", "value": "subcontract_all"}],
                        allow_free_text=False)
                    style = bd.normalise_style(answer.removesuffix("_all")) or "self"
                    await learning.record_in_run(ctx.run_id, ctx.user_id, "tender.breakdown_engineer", "style_answer", ln.no, normalise_text(ln.text),
                                                 {"style": style, "for_all": answer.endswith("_all"), "text": ln.text[:300], "unit": ln.uom})  # M-77, once per item
                    if answer.endswith("_all"):
                        sticky = style
                if ln.no in done:
                    continue
                label = f"Item {k} of {len(none_lines)}: {ln.text[:70]}" if not ar else f"البند {k} من {len(none_lines)}: {ln.text[:70]}"
                async with ctx.step("other", label):  # live progress, one item after another
                    tl = titles.get(ln.no)
                    d = (tl.model_dump() if tl else {"boq_item_no": ln.no, "source_text": ln.text, "template_name": "", "description": "", "uom": ln.uom, "category": None, "numbers": [],
                                                      "problems": ["the model gave no title"], "hints": [], "blocked": True, "duplicates": [], "decision": "new", "existing_template": None})
                    refs: list[dict] = []
                    d["breakdown"] = await self._breakdown_for(ctx, ln, matches[ln.no], style, item_cache, read_cache, gaps, refs)
                    d["references"] = refs
                    d["style"] = style
                    done[ln.no] = recheck(d)
                ctx.remember("done_items", done)
                ctx.remember("gaps", sorted(gaps))
                ctx.remember("items", item_cache)
                await ctx.publish_partial(snapshot(f"Working: {len(done)} of {len(none_lines)} items done."))
        await ctx.plan_to(5)
        if len(done) >= 2:  # the internal reviewer: similar items get near-similar breakdowns, with every change listed and undoable (M-69)
            async def progress():
                await ctx.publish_partial(snapshot(f"Checking consistency: {len(done)} items."))
            await ConsistencyReviewer().run(ctx, done, {ln.no: ln.source for ln in none_lines}, progress)
        answer = (f"طُوبق {matched} بندًا مع قوالب؛ {len(none_ids)} بلا قالب وقد اقتُرح لها قالب بتفصيله للمراجعة." if ar
                  else f"{matched} lines matched to templates; {len(none_ids)} have no template and got a proposed template with its breakdown to review.")
        await ctx.plan_to(6)
        return snapshot(answer)
