"""Tools every agent gets, and the typed inputs shared by tools."""

from typing import Literal

from agents import RunContextWrapper, function_tool
from pydantic import BaseModel

from app.agents.context import AgentContext


class PlanItem(BaseModel):
    title: str
    state: Literal["todo", "doing", "done", "skipped"]
    note: str | None


@function_tool
async def update_plan(wrapper: RunContextWrapper[AgentContext], items: list[PlanItem]) -> str:
    """Show the user your to-do list. Call it first with every step you plan, then again whenever a step starts or finishes.
    Each call replaces the whole list."""
    ctx = wrapper.context
    await ctx.replace_plan([i.model_dump() for i in items][:30])
    return "Plan updated"


class QuestionOption(BaseModel):
    label: str
    value: str


@function_tool
async def ask_user(wrapper: RunContextWrapper[AgentContext], question: str, options: list[QuestionOption], allow_free_text: bool) -> str:
    """Ask the user a question when you cannot decide safely yourself, for example which of two candidates fits, or what an unknown unit means.
    Give 2 to 6 short options (label shown to the user, value returned to you). Set allow_free_text true when "something else" is a valid answer.
    The run pauses until the user answers; do not ask more than one question at a time, and never ask what you can find in the document."""
    q = question.strip()[:500]
    opts = [{"label": o.label.strip()[:120], "value": o.value.strip()[:200]} for o in options if o.label.strip() and o.value.strip()][:6]
    if not q or (not opts and not allow_free_text):
        return "The question needs text, and options or free text. Ask it again."
    if not await wrapper.context.ask(q, opts, allow_free_text):
        return "A question is already waiting for the user. Wait for the answer."
    return "Waiting for the user's answer."
