"""Admin-editable settings (doc 03 §6 `settings`). Typed defaults; values validated on save."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Setting

DEFAULTS: dict[str, object] = {
    "erp.base_url": None,  # bootstrapped from CW_BOOTSTRAP_ERP_URL on first use
    "erp.host_header": None,
    "erp.verify_tls": True,
    "erp.epoch": 1,
    "retention.payload_days": 7,
    "retention.metadata_days": 365,
    "proposal.expiry_days": 7,
    "upload.max_mb": 25,
    "upload.max_pages": 40,
    "upload.types": ["pdf", "jpeg", "png", "webp", "tiff", "xlsx", "xls", "ods", "csv"],
    "question.expiry_hours": 24,  # a run waiting for an answer expires after this long (M-16)
    # Tender pricing rules (M-41, M-44, M-45); used by the pricing agent
    "pricing.sources": ["Purchase Invoice", "Purchase Order", "Supplier Quotation", "Subcontractor Contract"],
    "pricing.max_age_days": 60,
    "pricing.pick": "average",  # average | last | lowest; the engineer can change it per line
    "pricing.scope": "company",
    "fx.usd_egp": {"rate": 47.1254, "as_of": "2026-11-16"},
    "budget.alert_pct": 80,
    "session.idle_hours": 8,
    "branding.logo_path": None,
}

# key -> (type, min, max) for scalar numeric validation
RANGES = {
    "retention.payload_days": (int, 1, 365), "retention.metadata_days": (int, 30, 3650),
    "proposal.expiry_days": (int, 1, 90), "upload.max_mb": (int, 1, 100), "upload.max_pages": (int, 1, 200),
    "budget.alert_pct": (int, 1, 100), "session.idle_hours": (int, 1, 60),
    "question.expiry_hours": (int, 1, 720), "pricing.max_age_days": (int, 1, 3650),
}
CHOICES = {"pricing.pick": ("average", "last", "lowest"), "pricing.scope": ("company", "project")}


class SettingError(ValueError):
    pass


def validate(key: str, value):
    if key not in DEFAULTS:
        raise SettingError(f"Unknown setting: {key}")
    if key in RANGES:
        typ, lo, hi = RANGES[key]
        if isinstance(value, bool) or not isinstance(value, typ) or not lo <= value <= hi:
            raise SettingError(f"{key} must be a whole number between {lo} and {hi}")
    if key in CHOICES and value not in CHOICES[key]:
        raise SettingError(f"{key} must be one of: {', '.join(CHOICES[key])}")
    if key == "fx.usd_egp":
        if not isinstance(value, dict) or not isinstance(value.get("rate"), (int, float)) or value["rate"] <= 0:
            raise SettingError("fx.usd_egp needs a positive rate")
    return value


async def get(db: AsyncSession, key: str):
    row = await db.get(Setting, key)
    return row.value if row is not None else DEFAULTS[key]


async def get_all(db: AsyncSession) -> dict:
    out = dict(DEFAULTS)
    for row in (await db.execute(select(Setting))).scalars():
        out[row.key] = row.value
    return out


async def put(db: AsyncSession, key: str, value, user_id=None) -> None:
    validate(key, value)
    row = await db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value=value, updated_by=user_id))
    else:
        row.value, row.updated_by = value, user_id
