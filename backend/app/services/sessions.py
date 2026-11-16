"""Server-side sessions in Redis (doc 03 C5). The whole record, including the ERP sid, is
AES-GCM encrypted. The browser only holds an opaque random token in an HttpOnly cookie."""

import json
import time
from dataclasses import asdict, dataclass

from app.core.redis import redis
from app.core.security import decrypt, encrypt, new_token

ABSOLUTE_SECONDS = 60 * 3600  # matches ERP session_expiry 60:00


@dataclass
class Session:
    token: str
    user_id: str
    erp_user: str
    sid: str
    erp_epoch: int
    created_at: float
    last_seen: float
    csrf: str


def _key(token: str) -> str:
    return f"sess:{token}"


def _user_key(user_id: str) -> str:
    return f"user_sessions:{user_id}"


async def create(user_id: str, erp_user: str, sid: str, erp_epoch: int, idle_seconds: int) -> Session:
    now = time.time()
    s = Session(new_token(), user_id, erp_user, sid, erp_epoch, now, now, new_token(24))
    r = redis()
    await r.set(_key(s.token), encrypt(json.dumps(asdict(s))), ex=idle_seconds)
    await r.sadd(_user_key(user_id), s.token)
    return s


async def get(token: str | None, idle_seconds: int) -> Session | None:
    """Returns the session and slides the idle timeout; None if missing, expired or tampered with."""
    if not token:
        return None
    r = redis()
    blob = await r.get(_key(token))
    if blob is None:
        return None
    try:
        s = Session(**json.loads(decrypt(blob)))
    except Exception:
        await r.delete(_key(token))
        return None
    now = time.time()
    if now - s.created_at > ABSOLUTE_SECONDS:
        await delete(s)
        return None
    s.last_seen = now
    remaining = int(min(idle_seconds, ABSOLUTE_SECONDS - (now - s.created_at)))
    await r.set(_key(token), encrypt(json.dumps(asdict(s))), ex=max(remaining, 1))
    return s


async def delete(s: Session) -> None:
    r = redis()
    await r.delete(_key(s.token))
    await r.srem(_user_key(s.user_id), s.token)


async def revoke_user(user_id: str) -> int:
    """Disable/logout everywhere for one user."""
    r = redis()
    tokens = await r.smembers(_user_key(user_id))
    for t in tokens:
        await r.delete(_key(t.decode() if isinstance(t, bytes) else t))
    await r.delete(_user_key(user_id))
    return len(tokens)


async def revoke_all() -> int:
    """After the ERP target changes (epoch bump): everybody signs in again."""
    r = redis()
    n = 0
    async for k in r.scan_iter(match="sess:*", count=200):
        await r.delete(k)
        n += 1
    async for k in r.scan_iter(match="user_sessions:*", count=200):
        await r.delete(k)
    return n
