"""Monthly budgets for an agent, a department and a user (doc 03 C14).

Before every model call the month-to-date spend of each scope is compared with its limit: at the alert
percentage an `budget_alert` event is recorded once per scope and month; at 100% the call is refused before
it is sent. Spend comes from `usage_daily`, which the gateway updates in the same transaction as each call."""

from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select

from app.core import db as cwdb
from app.llm.context import BudgetExceeded, CallContext
from app.models import Agent, AuditEvent, Department, UsageDaily, User
from app.services import audit
from app.services import settings as settings_svc

SCOPES = (("agent", Agent, UsageDaily.agent_id, "agent_id"), ("department", Department, UsageDaily.department_id, "department_id"),
          ("user", User, UsageDaily.user_id, "user_id"))


def month_start(today: date | None = None) -> date:
    return (today or date.today()).replace(day=1)


async def spent(db, column, value, since: date) -> Decimal:
    return (await db.execute(select(func.coalesce(func.sum(UsageDaily.cost_usd), 0)).where(column == value, UsageDaily.day >= since))).scalar_one()


async def status_of(db, today: date | None = None) -> list[dict]:
    """Every scope that has a limit: its spend this month and whether it is ok, alerting or blocked."""
    since, pct = month_start(today), int(await settings_svc.get(db, "budget.alert_pct"))
    out = []
    for scope, model, column, _ in SCOPES:
        for obj in (await db.execute(select(model).where(model.monthly_budget_usd.is_not(None)))).scalars():
            used, limit = await spent(db, column, obj.id, since), obj.monthly_budget_usd
            ratio = (used / limit * 100) if limit else Decimal(100)
            label = getattr(obj, "slug", None) or getattr(obj, "erp_user", None)
            out.append({"scope": scope, "id": str(obj.id), "name": label, "limit_usd": float(limit), "spent_usd": float(used),
                        "pct": float(round(ratio, 1)), "state": "blocked" if ratio >= 100 else "alert" if ratio >= pct else "ok"})
    return out


async def check(ctx: CallContext, before_call: bool = True) -> None:
    """Raise BudgetExceeded when a scope is at 100% (before the call only); record the first 80% alert of the month."""
    async with cwdb.session_maker()() as db:
        since, pct = month_start(), int(await settings_svc.get(db, "budget.alert_pct"))
        blocked, changed = None, False
        for scope, model, column, attr in SCOPES:
            obj = await db.get(model, getattr(ctx, attr))
            limit = obj.monthly_budget_usd if obj else None
            if limit is None:
                continue
            used = await spent(db, column, obj.id, since)
            ratio = (used / limit * 100) if limit else Decimal(100)
            if ratio >= 100 and blocked is None:
                blocked = f"The monthly budget of this {scope} (${limit}) is used up"
            if ratio >= pct:
                done = (await db.execute(select(func.count()).select_from(AuditEvent).where(
                    AuditEvent.event == "budget_alert", AuditEvent.object_type == scope, AuditEvent.object_id == str(obj.id),
                    AuditEvent.at >= datetime(since.year, since.month, 1, tzinfo=timezone.utc)))).scalar_one()
                if not done:
                    audit.record(db, "budget_alert", None, scope, obj.id, after={"limit_usd": float(limit), "spent_usd": float(used), "pct": float(round(ratio, 1))})
                    changed = True
        if changed:
            await db.commit()
        if blocked and before_call:
            raise BudgetExceeded(blocked)
