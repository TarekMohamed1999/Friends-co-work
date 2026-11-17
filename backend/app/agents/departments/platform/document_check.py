"""Platform test agent: reads one document, answers a question with evidence, proposes a ToDo (doc 03 C19)."""

import re

from agents import RunContextWrapper, function_tool
from pydantic import BaseModel

from app.agents.base import AgentDefinition
from app.agents.context import AgentContext
from app.agents.registry import register


class Evidence(BaseModel):
    source: str          # "page 3" or "sheet BOQ cell B7"
    page: int | None
    cell: str | None
    quote: str


class Fact(BaseModel):
    label: str
    value: str
    evidence: Evidence
    confidence: float    # 0 to 1


class DocumentCheckOutput(BaseModel):
    answer: str
    facts: list[Fact]
    not_found: list[str]


@function_tool
async def erp_find_project(wrapper: RunContextWrapper[AgentContext], name: str) -> str:
    """Look up a Project in the ERP by (part of) its name or code. Returns up to 5 matches."""
    ctx = wrapper.context
    async with ctx.tool_scope("erp_find_project", "read", {"name": name}, "Looking up the project in the ERP") as t:
        rows = await ctx.erp.get_list("Project", fields=["name", "project_name", "status"], filters=[["project_name", "like", f"%{name}%"]], limit=5)
        t["result"] = rows
        return str(rows) if rows else "No project found"


@function_tool
async def propose_todo(wrapper: RunContextWrapper[AgentContext], description: str, project: str | None) -> str:
    """Propose a ToDo for the user in the ERP. `project` is a Project id from erp_find_project, or null. The user reviews it first."""
    ctx = wrapper.context
    args = {"description": description, "project": project}
    async with ctx.tool_scope("propose_todo", "write_proposal", args, "Preparing a ToDo proposal") as t:
        doc = {"doctype": "ToDo", "description": description[:1000], "status": "Open", "allocated_to": None}
        if project:
            doc.update(reference_type="Project", reference_name=project)
        fields = [{"label": "Description", "value": doc["description"], "key": "description"}]
        if project:
            fields.append({"label": "Project", "value": project})
        preview = {"title": "ToDo", "fields": fields, "editable": ["description"]}  # the user may edit these fields before approving (AGT-08)
        pid = await ctx.propose("insert_draft", "ToDo", doc, preview)
        t["result"] = {"proposal": pid}
        return "Proposal created; the user will review it"


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s)).strip().casefold()


@register
class DocumentCheck(AgentDefinition):
    can_correct = True
    slug = "platform.document_check"
    department = "platform"
    names = {"en": "Document check (test)", "ar": "فحص مستند (تجريبي)"}
    descriptions = {"en": "Reads one document and answers a question with evidence; proposes a ToDo.",
                    "ar": "يقرأ مستندًا ويجيب عن سؤال مع الدليل، ويقترح مهمة."}
    required_capabilities = ["vision", "tools", "json_schema"]
    prompt_version = "2026-11-16.1"
    input_fields = [
        {"key": "question", "type": "text", "required": True, "label_en": "Your question about the document", "label_ar": "سؤالك عن المستند"},
        {"key": "file", "type": "file", "required": True, "label_en": "Document", "label_ar": "المستند"},
    ]
    output_schema = DocumentCheckOutput
    read_tools = [erp_find_project]
    write_tools = [propose_todo]

    def instructions(self, ctx) -> str:
        return ("Answer the user's question about the uploaded document. Put every concrete value you rely on in `facts`, each with its page "
                "(or sheet and cell) and an exact short quote. List what you looked for but could not find in `not_found`.\n"
                "If the question names a project, look it up with erp_find_project.\n"
                + ("If your answer is something to act on, propose one ToDo with propose_todo (description = a one-sentence summary of the answer)."
                   if ctx.can_approve else "You cannot propose ERP changes for this user."))

    def postprocess(self, output: dict, prepared: list) -> dict:
        """Evidence check: a quote counts as verified when it appears in the file's text or cells. Scans cannot be checked."""
        text_pages = {i: _norm(t) for p in prepared for i, t in enumerate(p.text_pages, start=1)}
        cells = _norm(" ".join(str(v) for p in prepared for rows in p.tables.values() for row in rows for _, v in row))
        has_text = any(text_pages.values()) or bool(cells)
        for f in output.get("facts", []):
            q = _norm(f["evidence"]["quote"])
            if not q or not has_text:
                f["evidence_verified"] = None
            else:
                f["evidence_verified"] = any(q in t for t in text_pages.values()) or q in cells
        return output
