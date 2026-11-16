"""One place that writes audit events. Secrets are masked before storage."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditEvent

_SECRET_KEYS = ("key", "secret", "password", "pwd", "sid", "token")


def _masked(obj):
    if isinstance(obj, dict):
        return {k: ("••••" if any(s in k.lower() for s in _SECRET_KEYS) and v else _masked(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_masked(v) for v in obj]
    return obj


def record(db: AsyncSession, event: str, actor_user_id=None, object_type=None, object_id=None,
           before=None, after=None, ip=None) -> None:
    db.add(AuditEvent(
        event=event, actor_user_id=actor_user_id, object_type=object_type,
        object_id=str(object_id) if object_id is not None else None,
        before=_masked(before) if before is not None else None,
        after=_masked(after) if after is not None else None, ip=ip,
    ))
