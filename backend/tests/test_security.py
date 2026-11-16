import base64

import pytest

from app.core import security as sec

K1 = base64.b64encode(b"a" * 32).decode()
K2 = base64.b64encode(b"b" * 32).decode()


def test_roundtrip_and_prefix():
    blob = sec.encrypt("sk-secret", K1)
    assert blob.startswith(b"v1:") and b"sk-secret" not in blob
    assert sec.decrypt(blob, K1) == "sk-secret"


def test_nonce_is_random():
    assert sec.encrypt("x", K1) != sec.encrypt("x", K1)


def test_tamper_detected():
    blob = bytearray(sec.encrypt("x", K1))
    blob[-1] ^= 1
    with pytest.raises(sec.CryptoError):
        sec.decrypt(bytes(blob), K1)


def test_wrong_key_and_unknown_version():
    with pytest.raises(sec.CryptoError):
        sec.decrypt(sec.encrypt("x", K1), K2)
    with pytest.raises(sec.CryptoError):
        sec.decrypt(b"v9:" + b"0" * 40, K1)


def test_bad_key_length():
    with pytest.raises(sec.CryptoError):
        sec.encrypt("x", base64.b64encode(b"short").decode())


def test_mask_shows_only_last4():
    assert sec.mask("sk-or-v1-abcdef1a2b") == "••••1a2b"
    assert sec.mask("") == "" and sec.mask(None) == ""
