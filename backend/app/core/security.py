"""AES-GCM encryption with a key-version prefix, CSRF tokens and secret masking (doc 03 C3)."""

import base64
import hmac
import os
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_config

CURRENT = b"v1:"


class CryptoError(Exception):
    pass


def _key(secret: str | None = None) -> bytes:
    raw = base64.b64decode(secret if secret is not None else get_config().secret_key)
    if len(raw) != 32:
        raise CryptoError("CW_SECRET_KEY must be 32 bytes, base64-encoded")
    return raw


def encrypt(plaintext: str | bytes, secret: str | None = None) -> bytes:
    data = plaintext.encode() if isinstance(plaintext, str) else plaintext
    nonce = os.urandom(12)
    return CURRENT + nonce + AESGCM(_key(secret)).encrypt(nonce, data, CURRENT)


def decrypt(blob: bytes, secret: str | None = None) -> str:
    if not blob.startswith(CURRENT):
        raise CryptoError("unknown key version")
    body = blob[len(CURRENT):]
    try:
        return AESGCM(_key(secret)).decrypt(body[:12], body[12:], CURRENT).decode()
    except InvalidTag:
        raise CryptoError("decryption failed") from None


def new_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def tokens_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def mask(secret: str | None) -> str:
    """Display form for keys: ••••1a2b. Never returns more than the last 4 characters."""
    if not secret:
        return ""
    return "••••" + secret[-4:]
