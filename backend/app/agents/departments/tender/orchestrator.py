"""T6: the BOQ-to-Tender pipeline (doc 05 C25, C30; spec docs/agents/tender-orchestrator.md).

One BOQ file in, one review package out. The agent is plain code: it runs T1 (reads the BOQ), T2 (matches templates, proposes breakdowns and
titles; T3's title rules run inside T2) and T5 (prices) as child runs of the same user, each with its own cost, audit and proposals. It reads
and writes nothing in the ERP itself and no model rewrites a number: the package only points at the child runs, which the page shows with the
existing review screens. A step the user may not run is left out and named; a step that fails stops the chain and the earlier steps stay."""

from pydantic import BaseModel

from app.agents.base import AgentDefinition, localized
from app.agents.context import AgentContext
from app.agents.registry import register
from app.services.runs import ChildError, ChildUnavailable

T1, T2, T5 = "tender.boq_parser", "tender.breakdown_engineer", "tender.pricing"
STEPS = [(T1, "Read the BOQ", "قراءة جدول الكميات"), (T2, "Match templates and prepare breakdowns", "مطابقة القوالب وتجهيز التفصيل"), (T5, "Price the items", "تسعير الأصناف")]


class PackageStep(BaseModel):
    agent: str
    label: str
    run_id: str | None = None
    status: str  # running | done | failed | left_out | skipped
    message: str | None = None


class PackageOutput(BaseModel):
    answer: str
    tender: str
    steps: list[PackageStep]
    counts: dict[str, int]  # lines, matched, to_propose, priced, no_price
    warnings: list[dict] = []


def _counts(t1: dict | None, t2: dict | None, t5: dict | None) -> dict[str, int]:
    lines = (t1 or {}).get("lines", [])
    t2_lines = (t2 or {}).get("lines", [])
    items = (t5 or {}).get("items", [])
    priced = sum(1 for i in items if i.get("rate") is not None)
    return {"lines": len(lines), "matched": sum(1 for x in t2_lines if x.get("template")), "to_propose": len((t2 or {}).get("templates", [])),
            "priced": priced, "no_price": len(items) - priced}


@register
class TenderPipeline(AgentDefinition):
    slug = "tender.boq_to_tender"
    department = "tender"
    code_driven = True
    names = {"en": "BOQ to Tender", "ar": "من جدول الكميات إلى العطاء"}
    descriptions = {"en": "Reads a BOQ, matches templates, prepares breakdowns and prices in one go, then gives you one package to review.",
                    "ar": "يقرأ جدول الكميات ويطابق القوالب ويجهّز التفصيل والأسعار دفعة واحدة، ثم يقدّم لك حزمة واحدة للمراجعة."}
    prompt_version = "t6-1"
    min_total_s = 3600  # three child runs, each with its own model calls: one hour in all (the children keep their own limits)
    input_fields = [
        {"key": "file", "type": "file", "required": True, "label_en": "Client BOQ (Excel, ODS, CSV, PDF or image)", "label_ar": "جدول كميات العميل (Excel أو ODS أو CSV أو PDF أو صورة)"},
        {"key": "tender", "type": "text", "required": False, "label_en": "Tender (optional, e.g. TND-2026-00001)", "label_ar": "العطاء (اختياري، مثل TND-2026-00001)"},
        {"key": "style", "type": "text", "required": False, "label_en": "Breakdown style: self or subcontract (empty: you will be asked)", "label_ar": "نمط التفصيل: self أو subcontract (اتركه فارغًا لتُسأل)"},
    ]
    output_schema = PackageOutput
    # No ERP method of its own: every read and write belongs to a child agent (FR-ORC-02).

    def plan_steps(self, ctx) -> list[str]:
        return localized(ctx, [(en, ar) for _slug, en, ar in STEPS] + [("Prepare the package", "تجهيز الحزمة")])

    def step_label(self, ctx) -> str:
        return "Running the BOQ pipeline"

    async def run_code(self, ctx: AgentContext) -> dict:
        tender = (ctx.fields.get("tender") or "").strip()
        ar = ctx.language == "ar"
        steps: list[PackageStep] = []
        outputs: dict[str, dict | None] = {}
        ids: dict[str, str | None] = {}
        failed = False
        for n, (slug, en, ar_label) in enumerate(STEPS):
            label = ar_label if ar else en
            if failed:
                steps.append(PackageStep(agent=slug, label=label, status="skipped"))
                continue
            await ctx.plan_to(n)
            fields: dict = {}
            if slug == T1:
                fields = {"tender": tender} if tender else {}
            elif slug == T2:
                fields = {"boq_run": ids[T1], **({"style": ctx.fields["style"].strip()} if (ctx.fields.get("style") or "").strip() else {})}  # empty: T2 asks after the titles
            elif slug == T5:
                fields = {"breakdown_run": ids[T2]}
            try:
                child_id = await ctx.ensure_child(slug, fields, f"pipeline:{slug}", share_files=slug == T1)
                running = PackageStep(agent=slug, label=label, run_id=child_id, status="running")  # live: the page shows this step's run while it works
                await ctx.publish_partial(PackageOutput(answer="Working…" if not ar else "جارٍ العمل…", tender=tender, steps=[*steps, running], counts=_counts(outputs.get(T1), outputs.get(T2), outputs.get(T5))).model_dump())
                out = await ctx.run_child(slug, fields, key=f"pipeline:{slug}", share_files=slug == T1)
            except ChildUnavailable as e:
                steps.append(PackageStep(agent=slug, label=label, status="left_out", message=e.message))
                if slug != T5:  # without T1 or T2 there is nothing to price: the chain stops, the page says why
                    failed = True
                continue
            except ChildError as e:
                steps.append(PackageStep(agent=slug, label=label, run_id=(ctx.memo.get("children") or {}).get(f"pipeline:{slug}"), status="failed", message=e.message))
                failed = True
                continue
            outputs[slug] = out
            ids[slug] = (ctx.memo.get("children") or {}).get(f"pipeline:{slug}")
            steps.append(PackageStep(agent=slug, label=label, run_id=ids[slug], status="done"))
        await ctx.plan_to(len(STEPS))
        counts = _counts(outputs.get(T1), outputs.get(T2), outputs.get(T5))
        bad = [s for s in steps if s.status in ("failed", "left_out")]
        if ar:
            answer = f"{counts['lines']} بندًا؛ {counts['matched']} لها قالب، و{counts['to_propose']} قالب مقترح، و{counts['priced']} صنفًا مسعّرًا." if not failed else "توقفت الحزمة قبل اكتمالها."
        else:
            answer = (f"{counts['lines']} BOQ lines: {counts['matched']} have a template, {counts['to_propose']} templates are proposed, {counts['priced']} items are priced."
                      if not failed else "The package stopped before it was complete.")
        warnings = [{"type": s.status, "message": f"{s.label}: {s.message}"} for s in bad if s.message]
        return PackageOutput(answer=answer, tender=tender, steps=steps, counts=counts, warnings=warnings).model_dump()
