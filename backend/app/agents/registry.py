"""Code-defined agents, synced into the `agents` table at startup. Admin settings are never overwritten."""

import importlib
import pkgutil

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base import AgentDefinition
from app.models import Agent, Department

_REGISTRY: dict[str, AgentDefinition] = {}


def register(cls):
    inst = cls()
    if inst.slug in _REGISTRY:
        raise RuntimeError(f"Duplicate agent slug {inst.slug}")
    _REGISTRY[inst.slug] = inst
    return cls


def load_all() -> None:
    import app.agents.departments as pkg
    for m in pkgutil.walk_packages(pkg.__path__, pkg.__name__ + "."):
        importlib.import_module(m.name)


def get(slug: str) -> AgentDefinition | None:
    load_all()
    return _REGISTRY.get(slug)


def all_definitions() -> list[AgentDefinition]:
    load_all()
    return list(_REGISTRY.values())


async def sync(db: AsyncSession) -> int:
    """Create missing agent rows and refresh names and versions. Returns the number created."""
    load_all()
    depts = {d.slug: d for d in (await db.execute(select(Department))).scalars()}
    rows = {a.slug: a for a in (await db.execute(select(Agent))).scalars()}
    created = 0
    for d in _REGISTRY.values():
        if d.department not in depts:
            continue  # the department is added by the admin later; the agent appears then
        a = rows.get(d.slug)
        if a is None:
            a = Agent(slug=d.slug, department_id=depts[d.department].id, kind=d.kind, is_enabled=False)
            db.add(a)
            created += 1
        a.name_en, a.name_ar = d.names["en"], d.names["ar"]
        a.description_en, a.description_ar = d.descriptions["en"], d.descriptions["ar"]
        a.code_version, a.prompt_version = d.code_version, d.prompt_version
        a.required_capabilities = list(d.required_capabilities)
    await db.flush()
    return created
