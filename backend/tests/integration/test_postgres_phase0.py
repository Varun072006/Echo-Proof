"""PostgreSQL integration tests for Phase 0 acceptance gate.

Requires ``DATABASE_URL`` pointing at a real PostgreSQL instance (e.g. Compose postgres
on 127.0.0.1:15432 or CI postgres service). Explicitly skips if unset so unit suites
stay honest and never fake Postgres behavior with SQLite.
"""

from __future__ import annotations

import os
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.api.routes.auth import _rate_limiter_cache
from app.auth.passwords import hash_password
from app.config import Settings
from app.db.base import get_db
from app.db.models import (
    AuthSession,
    Environment,
    Incident,
    Membership,
    User,
    Workspace,
)
from app.domain.contracts import Role
from app.main import create_app

BACKEND_ROOT = Path(__file__).resolve().parents[2]
ORIGIN = "http://127.0.0.1:8080"


def _db_url() -> str | None:
    return os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL")


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not _db_url(), reason="DATABASE_URL/TEST_DATABASE_URL not set"),
]


@pytest.fixture(scope="module")
def migrated_engine() -> Generator[Engine, None, None]:
    url = _db_url()
    assert url is not None
    os.environ["DATABASE_URL"] = url
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)

    # Prove clean upgrade -> downgrade -> upgrade cycle against real PostgreSQL.
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")

    engine = create_engine(url, pool_pre_ping=True, future=True)
    yield engine
    engine.dispose()


@pytest.fixture()
def pg_client(
    migrated_engine: Engine,
) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    _rate_limiter_cache.clear()
    session_local = sessionmaker(bind=migrated_engine, autoflush=False, autocommit=False)

    # Clean tables between tests.
    with migrated_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE audit_events, integrations, incidents, environments, "
                "sessions, memberships, users, workspaces CASCADE"
            )
        )

    key = Fernet.generate_key().decode("utf-8")
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="test",
        database_url=str(migrated_engine.url.render_as_string(hide_password=False)),  # type: ignore[arg-type]
        session_pepper="s" * 64,  # type: ignore[arg-type]
        csrf_secret="c" * 64,  # type: ignore[arg-type]
        encryption_keys=f"v1:{key}",  # type: ignore[arg-type]
        encryption_active_key_id="v1",
        dev_insecure_localhost_cookies=True,
        allowed_origins=ORIGIN,
        login_rate_limit_max_attempts=3,
        login_rate_limit_window_seconds=60,
    )
    app = create_app(settings)

    def _override_db() -> Generator[Session, None, None]:
        db = session_local()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    with TestClient(app) as client:
        yield client, session_local


def _seed_two_workspaces(session_local: sessionmaker[Session]) -> dict[str, str]:
    with session_local() as db:
        ws_a = Workspace(name="Workspace Alpha", slug="alpha")
        ws_b = Workspace(name="Workspace Beta", slug="beta")
        admin_a = User(
            email="admin-a@test.local",
            display_name="Admin A",
            password_hash=hash_password("AlphaAdminPass123!"),
        )
        viewer_a = User(
            email="viewer-a@test.local",
            display_name="Viewer A",
            password_hash=hash_password("AlphaViewerPass123!"),
        )
        admin_b = User(
            email="admin-b@test.local",
            display_name="Admin B",
            password_hash=hash_password("BetaAdminPass123!"),
        )
        db.add_all([ws_a, ws_b, admin_a, viewer_a, admin_b])
        db.flush()
        db.add_all(
            [
                Membership(workspace_id=ws_a.id, user_id=admin_a.id, role=Role.ADMIN.value),
                Membership(workspace_id=ws_a.id, user_id=viewer_a.id, role=Role.VIEWER.value),
                Membership(workspace_id=ws_b.id, user_id=admin_b.id, role=Role.ADMIN.value),
            ]
        )
        db.commit()
        return {
            "ws_a": str(ws_a.id),
            "ws_b": str(ws_b.id),
            "admin_a_email": admin_a.email,
            "viewer_a_email": viewer_a.email,
            "admin_b_email": admin_b.email,
        }


def test_health_ready_login_csrf_logout_rotation_and_expiry(
    pg_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_local = pg_client
    seed = _seed_two_workspaces(session_local)

    assert client.get("/health/ready").status_code == 200

    # Login
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": seed["admin_a_email"], "password": "AlphaAdminPass123!"},
        headers={"Origin": ORIGIN},
    )
    assert login_res.status_code == 200
    csrf_1 = login_res.json()["csrf_token"]
    cookie_1 = client.cookies.get("echoproof_session")
    assert cookie_1

    # Reload /me preserves session and returns matching CSRF token
    me_res = client.get("/api/v1/auth/me")
    assert me_res.status_code == 200
    assert me_res.json()["csrf_token"] == csrf_1

    # Login again rotates session token
    login_res2 = client.post(
        "/api/v1/auth/login",
        json={"email": seed["admin_a_email"], "password": "AlphaAdminPass123!"},
        headers={"Origin": ORIGIN},
    )
    assert login_res2.status_code == 200
    csrf_2 = login_res2.json()["csrf_token"]
    cookie_2 = client.cookies.get("echoproof_session")
    assert cookie_2 and cookie_2 != cookie_1

    # Logout without CSRF fails closed
    assert client.post("/api/v1/auth/logout", headers={"Origin": ORIGIN}).status_code == 403

    # Logout with bad Origin fails closed
    assert (
        client.post(
            "/api/v1/auth/logout",
            headers={"Origin": "https://evil.example", "X-CSRF-Token": csrf_2},
        ).status_code
        == 403
    )

    # Proper logout revokes session
    out_res = client.post(
        "/api/v1/auth/logout",
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf_2},
    )
    assert out_res.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401

    # Force expiry check
    client.post(
        "/api/v1/auth/login",
        json={"email": seed["admin_a_email"], "password": "AlphaAdminPass123!"},
        headers={"Origin": ORIGIN},
    )
    with session_local() as db:
        sess = db.query(AuthSession).filter(AuthSession.revoked_at.is_(None)).one()
        sess.expires_at = datetime.now(UTC) - timedelta(seconds=5)
        db.commit()
    assert client.get("/api/v1/auth/me").status_code == 401


def test_login_rate_limit(pg_client: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, session_local = pg_client
    seed = _seed_two_workspaces(session_local)
    for _ in range(3):
        res = client.post(
            "/api/v1/auth/login",
            json={"email": seed["admin_a_email"], "password": "wrong-password"},
            headers={"Origin": ORIGIN},
        )
        assert res.status_code == 401
    limited = client.post(
        "/api/v1/auth/login",
        json={"email": seed["admin_a_email"], "password": "AlphaAdminPass123!"},
        headers={"Origin": ORIGIN},
    )
    assert limited.status_code == 429
    assert limited.json()["retryable"] is True


def test_rbac_viewer_blocked_and_two_workspace_isolation(
    pg_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_local = pg_client
    seed = _seed_two_workspaces(session_local)

    # VIEWER blocked on mutation
    v_login = client.post(
        "/api/v1/auth/login",
        json={"email": seed["viewer_a_email"], "password": "AlphaViewerPass123!"},
        headers={"Origin": ORIGIN},
    )
    assert v_login.status_code == 200
    v_csrf = v_login.json()["csrf_token"]
    blocked = client.post(
        "/api/v1/integrations",
        json={"name": "Prom A", "integration_type": "PROMETHEUS", "base_url": "http://prometheus:9090"},
        headers={"Origin": ORIGIN, "X-CSRF-Token": v_csrf},
    )
    assert blocked.status_code == 403

    # ADMIN A creates ALERTMANAGER integration with secret
    a_login = client.post(
        "/api/v1/auth/login",
        json={"email": seed["admin_a_email"], "password": "AlphaAdminPass123!"},
        headers={"Origin": ORIGIN},
    )
    a_csrf = a_login.json()["csrf_token"]
    created = client.post(
        "/api/v1/integrations",
        json={
            "name": "Alertmanager A",
            "integration_type": "ALERTMANAGER",
            "base_url": "http://alertmanager:9093",
            "api_secret": "top-secret-token-value",
        },
        headers={"Origin": ORIGIN, "X-CSRF-Token": a_csrf},
    )
    assert created.status_code == 201
    created_body = created.json()
    int_a_id = created_body["id"]
    assert created_body["secret_configured"] is True
    assert created_body["webhook_bearer_token"].startswith("epw_")
    assert "top-secret-token-value" not in created.text

    # Subsequent GET never exposes secret or bearer token
    get_a = client.get(f"/api/v1/integrations/{int_a_id}")
    assert get_a.status_code == 200
    assert "webhook_bearer_token" not in get_a.json()

    # ADMIN B logs into Workspace Beta and cannot see Workspace Alpha's integration
    b_login = client.post(
        "/api/v1/auth/login",
        json={"email": seed["admin_b_email"], "password": "BetaAdminPass123!"},
        headers={"Origin": ORIGIN},
    )
    assert b_login.status_code == 200
    assert client.get("/api/v1/integrations").json()["items"] == []
    assert client.get(f"/api/v1/integrations/{int_a_id}").status_code == 404

    # DB-level composite FK blocks linking Workspace B incident to Workspace A environment
    with session_local() as db:
        ws_a = db.query(Workspace).filter_by(slug="alpha").one()
        ws_b = db.query(Workspace).filter_by(slug="beta").one()
        env_a = Environment(workspace_id=ws_a.id, name="Lab A", mode="LAB")
        db.add(env_a)
        db.flush()
        bad_inc = Incident(
            id=uuid4(),
            workspace_id=ws_b.id,
            environment_id=env_a.id,  # wrong workspace!
            title="Cross-tenant link",
            severity="critical",
            status="OPEN",
            grouping_reason="test",
        )
        db.add(bad_inc)
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()
