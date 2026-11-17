"""T2 BOQ breakdown engineer (spec docs/agents/tender-breakdown-engineer.md). Sprint 2 day 3: matching only, by code, no model.

Each BOQ line is matched to the ERP's Work Item Templates by description (`matching.py`). When more than one different template fits, the agent
asks the engineer which one and never picks (M-27). Lines with no template are listed for T3 (title) and, on day 4, for the breakdown
suggestion (from similar templates first, then model knowledge, items always existing ERP Items, M-35, M-38, M-40)."""

from pydantic import BaseModel

from app.agents.base import AgentDefinition
from app.agents.context import AgentContext
from app.agents.departments.tender.erp_reads import V1, read_templates
from app.agents.departments.tender.matching import TemplateMatcher
from app.agents.departments.tender.source_lines import lines_from_run, lines_from_text
from app.agents.registry import register
from app.services.intake import IntakeError

MAX_LINES = 500
MAX_QUESTIONS = 10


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
    status: str  # match | check | none | chosen
    template: str | None  # the matched or chosen template (ERP name)
    template_name: str | None
    candidates: list[CandidateOut]
    ambiguous: bool
    problems: list[str]


class MatchOutput(BaseModel):
    answer: str
    lines: list[MatchLine]
    no_template: list[str]  # BOQ item numbers with no template: T3 writes their titles
    warnings: list[dict]


@register
class BreakdownEngineer(AgentDefinition):
    slug = "tender.breakdown_engineer"
    department = "tender"
    code_driven = True
    names = {"en": "BOQ breakdown engineer", "ar": "مهندس تفصيل بنود جدول الكميات"}
    descriptions = {"en": "Matches each BOQ line to an existing Work Item Template and lists the lines that have none.",
                    "ar": "يطابق كل بند في جدول الكميات مع قالب بند عمل موجود، ويعرض البنود التي لا قالب لها."}
    required_capabilities: list[str] = []
    prompt_version = "t2-1"
    input_fields = [
        {"key": "boq_run", "type": "text", "required": False, "label_en": "BOQ parser run (id)", "label_ar": "تشغيل قارئ جدول الكميات (المعرّف)"},
        {"key": "lines", "type": "text", "required": False, "label_en": "Or paste BOQ lines (one per line)", "label_ar": "أو الصق بنودًا (بند في كل سطر)"},
    ]
    output_schema = MatchOutput
    erp_read_methods = {V1 + "list_work_item_templates"}

    def step_label(self, ctx) -> str:
        return "Matching BOQ lines to templates"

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
        out: list[MatchLine] = []
        asked = 0
        for ln in lines:
            m = matcher.match(ln.no, ln.text, ln.uom, ln.parent_text)
            status, template, name = m.status, None, None
            if m.ambiguous and asked < MAX_QUESTIONS:  # never pick between templates that both fit (M-27)
                asked += 1
                opts = [{"label": c.template_name[:110], "value": c.template} for c in m.candidates[:4]] + [{"label": "None of these", "value": "none"}]
                answer = await ctx.ask_keyed(f"tpl:{ln.no}", f'BOQ line {ln.no}: more than one template fits "{ln.text[:120]}". Which one?', opts, allow_free_text=False)
                if answer != "none":
                    chosen = next((c for c in m.candidates if c.template == answer), None)
                    template, name, status = answer, chosen.template_name if chosen else answer, "chosen"
                else:
                    status = "none"
            elif m.status == "match":
                template, name = m.candidates[0].template, m.candidates[0].template_name
            out.append(MatchLine(boq_item_no=ln.no, description=ln.text, unit=ln.uom, status=status, template=template, template_name=name,
                                 candidates=[CandidateOut(template=c.template, template_name=c.template_name, uom=c.uom, score=c.score, reasons=c.reasons) for c in m.candidates[:3]],
                                 ambiguous=m.ambiguous, problems=m.problems))
        none = [x.boq_item_no for x in out if x.template is None and x.status != "check"]
        check = sum(1 for x in out if x.template is None and x.status == "check")
        ar = ctx.language == "ar"
        matched = sum(1 for x in out if x.template)
        answer = (f"طُوبق {matched} بندًا مع قوالب؛ {check} تحتاج مراجعتك؛ {len(none)} بلا قالب." if ar
                  else f"{matched} lines matched to templates; {check} need your check; {len(none)} have no template.")
        return MatchOutput(answer=answer, lines=out, no_template=none, warnings=warnings).model_dump()
