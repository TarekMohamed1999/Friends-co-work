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
