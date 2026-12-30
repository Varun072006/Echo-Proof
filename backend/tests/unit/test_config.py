"""Fail-closed configuration validation tests."""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.config import Settings


def _valid_kwargs() -> dict[str, object]:
    key = Fernet.generate_key().decode("utf-8")
    return {
        "app_env": "dev",
        "database_url": "postgresql+psycopg://user:pass@localhost:15432/testdb",
        "session_pepper": "a" * 64,
        "csrf_secret": "b" * 64,
        "encryption_keys": f"v1:{key}",
        "encryption_active_key_id": "v1",
        "dev_insecure_localhost_cookies": True,
        "allowed_origins": "http://127.0.0.1:8080,http://localhost:8080",
    }


def test_valid_dev_settings_pass() -> None:
    s = Settings(_env_file=None, **_valid_kwargs())  # type: ignore[arg-type,call-arg]
    assert s.cookie_secure is False
    assert "v1" in s.parsed_encryption_keys()


def test_production_rejects_insecure_cookies() -> None:
    kwargs = _valid_kwargs()
    kwargs["app_env"] = "production"
    kwargs["dev_insecure_localhost_cookies"] = True
    with pytest.raises(ValidationError, match="DEV_INSECURE_LOCALHOST_COOKIES"):
        Settings(_env_file=None, **kwargs)  # type: ignore[arg-type,call-arg]


def test_placeholder_secret_rejected() -> None:
    kwargs = _valid_kwargs()
    kwargs["session_pepper"] = "CHANGE_ME_" + ("x" * 40)
    with pytest.raises(ValidationError, match="SESSION_PEPPER"):
        Settings(_env_file=None, **kwargs)  # type: ignore[arg-type,call-arg]


def test_missing_active_encryption_key_rejected() -> None:
    kwargs = _valid_kwargs()
    kwargs["encryption_active_key_id"] = "v2"
    with pytest.raises(ValidationError, match="ENCRYPTION_ACTIVE_KEY_ID"):
        Settings(_env_file=None, **kwargs)  # type: ignore[arg-type,call-arg]


def test_gemini_requires_explicit_external_egress() -> None:
    kwargs = _valid_kwargs()
    kwargs["llm_provider"] = "gemini"
    kwargs["llm_allow_external_egress"] = False
    with pytest.raises(ValidationError, match="LLM_ALLOW_EXTERNAL_EGRESS"):
        Settings(_env_file=None, **kwargs)  # type: ignore[arg-type,call-arg]
