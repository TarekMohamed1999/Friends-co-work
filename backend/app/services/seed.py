"""Idempotent seed, keyed by slug. Safe to run at every start. Admin edits are never overwritten."""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import registry
from app.core.config import get_config
from app.core.security import encrypt
from app.models import Agent, Department, ModelConnection, Setting
from app.services.settings import DEFAULTS

# (slug, English, Arabic, icon). The first 12 are FR-DEPT-01; `platform` hosts the test agent.
DEPARTMENTS = [
    ("tender", "Tender", "العطاءات", "file-search"),
    ("contracting", "Contracting", "التعاقدات", "file-protect"),
    ("finance", "Finance", "المالية", "bank"),
    ("treasury", "Treasury", "الخزينة", "wallet"),
    ("procurement", "Procurement", "المشتريات", "shopping-cart"),
    ("stores", "Stores", "المخازن", "inbox"),
    ("projects", "Projects (Site Execution)", "المشروعات (التنفيذ)", "build"),
    ("planning-cost-control", "Planning & Cost Control", "التخطيط والرقابة على التكاليف", "line-chart"),
    ("hr", "HR", "الموارد البشرية", "team"),
    ("qaqc", "QA/QC", "ضمان الجودة", "safety-certificate"),
    ("document-control", "Document Control & ISO", "التحكم في المستندات والأيزو", "folder-open"),
    ("management", "Management", "الإدارة", "dashboard"),
]
PLATFORM = ("platform", "Platform (test)", "المنصة (تجريبي)", "experiment")

def orchestrator_for(d: Department) -> Agent:
    return Agent(slug=f"{d.slug}.orchestrator", department_id=d.id, kind="orchestrator", name_en=f"{d.name_en} assistant",
                 name_ar=f"مساعد {d.name_ar}", required_capabilities=["tools"], is_enabled=False,
                 run_cost_cap_usd=Decimal("0.05"), max_turns=6)  # a chat turn only routes: a small cap keeps routing cheap (NFR-12)


async def run(db: AsyncSession) -> dict:
    counts = {"departments": 0, "agents": 0, "settings": 0, "connections": 0}
    existing = {d.slug: d for d in (await db.execute(select(Department))).scalars()}
    for i, (slug, en, ar, icon) in enumerate([*DEPARTMENTS, PLATFORM]):
        if slug not in existing:
            existing[slug] = Department(slug=slug, name_en=en, name_ar=ar, icon=icon, sort_order=i * 10)
            db.add(existing[slug]); counts["departments"] += 1
    await db.flush()
    known_agents = {a.slug for a in (await db.execute(select(Agent))).scalars()}
    dept_slugs = [d[0] for d in [*DEPARTMENTS, PLATFORM]]
    for slug in dept_slugs:  # one orchestrator per department (D13); disabled until agents exist
        if f"{slug}.orchestrator" not in known_agents:
            db.add(orchestrator_for(existing[slug]))
            counts["agents"] += 1
    counts["agents"] += await registry.sync(db)  # code-defined agents (doc 03 C10)
    have = {s.key for s in (await db.execute(select(Setting))).scalars()}
    for key, value in DEFAULTS.items():
        if key not in have:
            db.add(Setting(key=key, value=value)); counts["settings"] += 1
    cfg = get_config()
    if cfg.openrouter_api_key and not (await db.execute(select(ModelConnection.id))).first():  # first connection from .env (M-08)
        db.add(ModelConnection(name="OpenRouter", kind="openrouter", base_url=cfg.openrouter_base_url.rstrip("/"),
                               api_key_enc=encrypt(cfg.openrouter_api_key), key_last4=cfg.openrouter_api_key[-4:], is_default=True))
        counts["connections"] += 1
    await db.commit()
    return counts
