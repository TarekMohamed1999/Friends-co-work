"""The pricing agent's read-only ERP account (M-58, BRD FR-PRC-09). The one place the platform reads the ERP with a session that is not the
signed-in user's, because Tender users must not see purchase or contract prices (M-57).

Only this module builds an ErpGateway with Caller.PRICE_READER (a test enforces it). The caller can only read: `policy.check_write` refuses every
write for any caller but the proposal executor. The session id is kept encrypted in Redis, and a lost session is replaced by logging in again."""

from app.core.config import get_config
from app.core.redis import redis
from app.core.security import decrypt, encrypt
from app.erp import gateway as erp
from app.erp.errors import ErpError
from app.erp.policy import Caller

KEY = "pricing:reader:sid"
TTL = 6 * 3600


class NotConfigured(Exception):
    """No pricing reader account is set up on the server."""


def configured() -> bool:
    c = get_config()
    return bool(c.pricing_erp_user and c.pricing_erp_password)


async def _login(db) -> str:
    c = get_config()
    sid, _name = await erp.login(c.pricing_erp_user, c.pricing_erp_password, await erp.current_target(db))
    await redis().set(KEY, encrypt(sid), ex=TTL)
    return sid


async def _sid(db, fresh: bool = False) -> str:
    if not configured():
        raise NotConfigured("The pricing reader account is not configured on the server")
    if not fresh:
        blob = await redis().get(KEY)
        if blob:
            return decrypt(blob)
    return await _login(db)


class PriceReader:
    """Read-only ERP access for price history, exchange rates and contract prices. Logs in again once when the session was lost."""

    def __init__(self, db, read_methods=frozenset()):
        self._db, self._methods, self._gw = db, read_methods, None

    async def _gateway(self, fresh: bool = False):
        sid = await _sid(self._db, fresh)
        return erp.ErpGateway(sid, Caller.PRICE_READER, await erp.current_target(self._db), read_methods=self._methods)

    async def _call(self, name: str, *args, **kw):
        gw = self._gw or await self._gateway()
        try:
            self._gw = gw
            return await getattr(gw, name)(*args, **kw)
        except ErpError as e:
            if e.type not in ("SessionExpired", "AuthenticationError"):
                raise
            self._gw = await self._gateway(fresh=True)
            return await getattr(self._gw, name)(*args, **kw)

    async def get_list(self, *a, **kw):
        return await self._call("get_list", *a, **kw)

    async def get_value(self, *a, **kw):
        return await self._call("get_value", *a, **kw)

    async def read_method(self, *a, **kw):
        return await self._call("read_method", *a, **kw)
