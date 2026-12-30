"""FastAPI unit tests (no DB required): health, headers, error envelope, SSRF URL filter."""

from __future__ import annotations

from collections.abc import Generator

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.api.errors import APIError
from app.api.routes.integrations import _validate_base_url
from app.config import Settings
from app.db.base import get_db
from app.main import create_app


def _no_db() -> Generator[None, None, None]:
    yield None


def _test_settings() -> Settings:
    key = Fernet.generate_key().decode("utf-8")
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="test",
        database_url="postgresql+psycopg://u:p@127.0.0.1:15432/nonexistent",  # type: ignore[arg-type]
        session_pepper="a" * 64,  # type: ignore[arg-type]
        csrf_secret="b" * 64,  # type: ignore[arg-type]
        encryption_keys=f"v1:{key}",  # type: ignore[arg-type]
        encryption_active_key_id="v1",
        dev_insecure_localhost_cookies=True,
        allowed_origins="http://127.0.0.1:8080,http://localhost:8080",
        monitoring_allowed_hosts="prometheus,alertmanager,localhost,127.0.0.1",
        monitoring_allowed_ports="80,443,9090,9093",
    )


def test_health_live_and_security_headers() -> None:
    app = create_app(_test_settings())
    client = TestClient(app)
    res = client.get("/health/live")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert "x-request-id" in res.headers


def test_unauthenticated_me_returns_error_envelope() -> None:
    app = create_app(_test_settings())
    app.dependency_overrides[get_db] = _no_db
    client = TestClient(app)
    res = client.get("/api/v1/auth/me")
    assert res.status_code == 401
    body = res.json()
    assert set(body.keys()) == {"code", "message", "request_id", "retryable"}
    assert body["code"] == "AUTH_REQUIRED"
    assert "Traceback" not in res.text


def test_validation_error_uses_envelope_without_echoing_password() -> None:
    app = create_app(_test_settings())
    app.dependency_overrides[get_db] = _no_db
    client = TestClient(app)
    res = client.post(
        "/api/v1/auth/login",
        json={"email": "not-an-email", "password": "SuperSecretValue123!"},
        headers={"Origin": "http://127.0.0.1:8080"},
    )
    assert res.status_code == 422
    assert res.json()["code"] == "VALIDATION_ERROR"
    assert "SuperSecretValue123!" not in res.text


def test_integration_url_allowlist_blocks_ssrf_targets() -> None:
    settings = _test_settings()
    assert _validate_base_url("http://prometheus:9090/", settings) == "http://prometheus:9090"

    # Cloud metadata endpoint rejected
    with pytest.raises(APIError) as exc1:
        _validate_base_url("http://169.254.169.254/latest/meta-data", settings)
    assert exc1.value.code == "HOST_NOT_ALLOWLISTED"

    # Embedded credentials rejected
    with pytest.raises(APIError) as exc2:
        _validate_base_url("http://admin:secret@prometheus:9090", settings)
    assert exc2.value.code == "CREDENTIALS_IN_URL_FORBIDDEN"

    # Disallowed scheme rejected
    with pytest.raises(APIError) as exc3:
        _validate_base_url("file:///etc/passwd", settings)
    assert exc3.value.code == "INVALID_INTEGRATION_URL"

    # Disallowed port rejected
    with pytest.raises(APIError) as exc4:
        _validate_base_url("http://prometheus:22", settings)
    assert exc4.value.code == "PORT_NOT_ALLOWLISTED"
