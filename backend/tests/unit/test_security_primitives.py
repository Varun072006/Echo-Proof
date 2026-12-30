"""Unit tests for Argon2id, versioned Fernet keyring, HMAC tokens, and rate limiter."""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from app.adapters.crypto import KeyRing, generate_opaque_token, hash_token, verify_token
from app.auth.passwords import hash_password, verify_password
from app.auth.rate_limit import SlidingWindowRateLimiter


def test_argon2id_hash_and_verify() -> None:
    pw_hash = hash_password("correct-horse-battery-staple!")
    assert pw_hash.startswith("$argon2id$")
    assert verify_password("correct-horse-battery-staple!", pw_hash) is True
    assert verify_password("wrong-password", pw_hash) is False
    assert verify_password("anything", "not-a-valid-hash") is False


def test_keyring_encrypt_decrypt_and_rotation() -> None:
    k1 = Fernet.generate_key()
    k2 = Fernet.generate_key()

    ring_v1 = KeyRing({"v1": k1}, active_key_id="v1")
    ct_v1 = ring_v1.encrypt("super-secret-api-token")
    assert ct_v1.startswith("v1:")
    assert "super-secret-api-token" not in ct_v1

    # Rotate to v2 while keeping v1 for decrypting existing credentials.
    ring_v2 = KeyRing({"v1": k1, "v2": k2}, active_key_id="v2")
    assert ring_v2.decrypt(ct_v1) == "super-secret-api-token"
    ct_v2 = ring_v2.encrypt("rotated-secret")
    assert ct_v2.startswith("v2:")
    assert ring_v2.decrypt(ct_v2) == "rotated-secret"

    # Tampered ciphertext fails authentication.
    with pytest.raises(ValueError, match="authentication"):
        ring_v2.decrypt(ct_v2[:-2] + ("AA" if ct_v2[-2:] != "AA" else "BB"))


def test_hmac_token_constant_time_verify() -> None:
    pepper = "p" * 64
    tok = generate_opaque_token(32)
    digest = hash_token(tok, pepper)
    assert verify_token(tok, digest, pepper) is True
    assert verify_token(tok + "x", digest, pepper) is False
    assert verify_token(tok, digest, "q" * 64) is False


def test_rate_limiter_blocks_after_threshold() -> None:
    limiter = SlidingWindowRateLimiter(max_attempts=3, window_seconds=60)
    key = "127.0.0.1:admin@example.local"
    assert limiter.is_limited(key) is False
    limiter.record_failure(key)
    limiter.record_failure(key)
    assert limiter.is_limited(key) is False
    limiter.record_failure(key)
    assert limiter.is_limited(key) is True
    limiter.reset(key)
    assert limiter.is_limited(key) is False
