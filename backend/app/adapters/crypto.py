"""Authenticated encryption (versioned Fernet) and HMAC token hashing utilities."""

from __future__ import annotations

import hashlib
import hmac
import secrets

from cryptography.fernet import Fernet, InvalidToken


class KeyRing:
    """Versioned Fernet keyring for encrypting retrievable integration credentials.

    Ciphertext format: ``<key_id>:<fernet_token>`` so new writes use the active key
    while existing rows continue decrypting seamlessly during key rotation.
    """

    def __init__(self, keys: dict[str, bytes], active_key_id: str) -> None:
        if not keys:
            raise ValueError("KeyRing requires at least one key.")
        if active_key_id not in keys:
            raise ValueError(f"Active key ID '{active_key_id}' not found in keyring.")
        self._active_key_id = active_key_id
        self._ciphers: dict[str, Fernet] = {kid: Fernet(kbytes) for kid, kbytes in keys.items()}

    @property
    def active_key_id(self) -> str:
        return self._active_key_id

    def encrypt(self, plaintext: str) -> str:
        cipher = self._ciphers[self._active_key_id]
        token = cipher.encrypt(plaintext.encode("utf-8")).decode("utf-8")
        return f"{self._active_key_id}:{token}"

    def decrypt(self, envelope: str) -> str:
        if ":" not in envelope:
            raise ValueError("Invalid encrypted credential envelope format.")
        key_id, token = envelope.split(":", 1)
        cipher = self._ciphers.get(key_id)
        if cipher is None:
            raise ValueError(f"Unknown encryption key ID '{key_id}'.")
        try:
            return cipher.decrypt(token.encode("utf-8")).decode("utf-8")
        except InvalidToken as exc:
            raise ValueError("Encrypted credential failed authentication check.") from exc


def generate_opaque_token(nbytes: int = 32) -> str:
    """Generate a cryptographically random URL-safe opaque token."""
    return secrets.token_urlsafe(nbytes)


def hash_token(token: str, pepper: str) -> str:
    """Return hex HMAC-SHA256 digest of a verification-only token."""
    return hmac.new(
        pepper.encode("utf-8"),
        token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verify_token(token: str, expected_digest: str, pepper: str) -> bool:
    """Constant-time comparison for hashed session, CSRF, or webhook bearer tokens."""
    actual = hash_token(token, pepper)
    return hmac.compare_digest(actual, expected_digest)
