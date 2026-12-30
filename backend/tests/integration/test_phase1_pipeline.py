"""PostgreSQL integration tests for Phase 1: webhook auth/dedup, SKIP LOCKED lease recovery,
DLQ retries, resolved-alert semantics, evidence collection, and two-workspace isolation.
"""

from __future__ import annotations

import os
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import httpx
import pytest
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.ssrf import SafeHTTPClient
from app.auth.passwords import hash_password
from app.config import Settings
from app.db.base import get_db
from app.db.models import AlertInbox, DecisionEvent, Evidence, Job, Membership, User, Workspace
from app.domain.contracts import JobStatus, Role
from app.jobs.queue import claim_next_job, enqueue_job, fail_job
from app.main import create_app
from app.services.evidence_collector import collect_evidence_for_incident

BACKEND_ROOT = Path(__file__).resolve().parents[2]
ORIGIN = "http://127.0.0.1:8088"


def _db_url() -> str | None:
    return os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL")


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not _db_url(), reason="DATABASE_URL/TEST_DATABASE_URL not set"),
]


@pytest.fixture(scope="module")
def p1_engine() -> Generator[Engine, None, None]:
    url = _db_url()
    assert url is not None
    os.environ["DATABASE_URL"] = url
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")
    engine = create_engine(url, pool_pre_ping=True, future=True)
    yield engine
    engine.dispose()


@pytest.fixture()
def p1_env(
    p1_engine: Engine,
) -> Generator[tuple[TestClient, sessionmaker[Session], Settings], None, None]:
    session_local = sessionmaker(bind=p1_engine, autoflush=False, autocommit=False)
    with p1_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE audit_events, decision_events, evidence, alert_incident_links, "
                "alert_inbox, investigation_runs, incidents, environments, jobs, integrations, "
                "sessions, memberships, users, workspaces CASCADE"
            )
        )
    key = Fernet.generate_key().decode("utf-8")
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="test",
        database_url=str(p1_engine.url.render_as_string(hide_password=False)),  # type: ignore[arg-type]
        session_pepper="s" * 64,  # type: ignore[arg-type]
        csrf_secret="c" * 64,  # type: ignore[arg-type]
        encryption_keys=f"v1:{key}",  # type: ignore[arg-type]
        encryption_active_key_id="v1",
        dev_insecure_localhost_cookies=True,
        allowed_origins=ORIGIN,
        monitoring_allowed_hosts="prometheus,loki,jaeger,alertmanager",
        monitoring_allowed_ports="80,443,3100,9090,9093,16686",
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
        yield client, session_local, settings


def _seed_admins(session_local: sessionmaker[Session]) -> tuple[UUID, UUID]:
    with session_local() as db:
        ws_a = Workspace(name="Ops A", slug="ops-a")
        ws_b = Workspace(name="Ops B", slug="ops-b")
        ua = User(
            email="a@echoproof.local",
            display_name="Admin A",
            password_hash=hash_password("StrongPassA123!"),
        )
        ub = User(
            email="b@echoproof.local",
            display_name="Admin B",
            password_hash=hash_password("StrongPassB123!"),
        )
        db.add_all([ws_a, ws_b, ua, ub])
        db.flush()
        db.add_all(
            [
                Membership(workspace_id=ws_a.id, user_id=ua.id, role=Role.ADMIN.value),
                Membership(workspace_id=ws_b.id, user_id=ub.id, role=Role.ADMIN.value),
            ]
        )
        db.commit()
        return ws_a.id, ws_b.id


def test_webhook_auth_dedup_resolved_collect_and_isolation(
    p1_env: tuple[TestClient, sessionmaker[Session], Settings],
) -> None:
    client, session_local, settings = p1_env
    ws_a_id, _ = _seed_admins(session_local)

    # Admin A logs in and creates Alertmanager + Prometheus integrations
    login_a = client.post(
        "/api/v1/auth/login",
        json={"email": "a@echoproof.local", "password": "StrongPassA123!"},
        headers={"Origin": ORIGIN},
    )
    assert login_a.status_code == 200
    csrf_a = login_a.json()["csrf_token"]

    am_res = client.post(
        "/api/v1/integrations",
        json={"name": "AM Lab", "integration_type": "ALERTMANAGER"},
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf_a},
    )
    assert am_res.status_code == 201
    am_id = am_res.json()["id"]
    bearer = am_res.json()["webhook_bearer_token"]

    client.post(
        "/api/v1/integrations",
        json={
            "name": "Prom Lab",
            "integration_type": "PROMETHEUS",
            "base_url": "http://prometheus:9090",
        },
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf_a},
    )

    payload = {
        "groupKey": "grp-gw-1",
        "alerts": [
            {
                "status": "firing",
                "fingerprint": "fp-gw-err-1",
                "labels": {
                    "alertname": "GatewayHighErrorRate",
                    "severity": "critical",
                    "service": "gateway",
                    "env": "lab",
                    "mode": "LAB",
                },
                "annotations": {"summary": "High 5xx error rate detected on gateway"},
                "startsAt": "2026-12-30T11:00:00Z",
                "endsAt": "0001-01-01T00:00:00Z",
            }
        ],
    }

    # Auth & URL secret guards
    assert client.post(f"/api/v1/webhooks/alertmanager/{am_id}", json=payload).status_code == 401
    assert (
        client.post(
            f"/api/v1/webhooks/alertmanager/{am_id}?token={bearer}",
            json=payload,
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/api/v1/webhooks/alertmanager/{am_id}",
            json=payload,
            headers={"Authorization": "Bearer wrong-token"},
        ).status_code
        == 401
    )

    # First firing delivery -> 202 accepted, 1 job created
    r1 = client.post(
        f"/api/v1/webhooks/alertmanager/{am_id}",
        json=payload,
        headers={"Authorization": f"Bearer {bearer}"},
    )
    assert r1.status_code == 202
    assert r1.json()["accepted"] == 1
    assert r1.json()["jobs_created"] == 1
    inc_id = r1.json()["incident_ids"][0]

    # Exact duplicate delivery -> 202, 0 new inbox/jobs
    r2 = client.post(
        f"/api/v1/webhooks/alertmanager/{am_id}",
        json=payload,
        headers={"Authorization": f"Bearer {bearer}"},
    )
    assert r2.status_code == 202
    assert r2.json()["accepted"] == 0
    assert r2.json()["duplicates_skipped"] == 1
    assert r2.json()["jobs_created"] == 0

    with session_local() as db:
        assert db.query(AlertInbox).count() == 1
        assert db.query(Job).count() == 1

    # Simulate worker running evidence collection with mocked Prometheus API
    now_ts = datetime.now(UTC).timestamp()
    mock_http = SafeHTTPClient(
        allowed_hosts=["prometheus"],
        allowed_ports={9090},
        resolve_dns=False,
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(
                200,
                json={"status": "success", "data": {"result": [{"value": [now_ts, "0.65"]}]}},
            )
        ),
    )
    inc_list = client.get("/api/v1/incidents").json()["items"]
    assert len(inc_list) == 1
    run_id = inc_list[0]["latest_run_id"]
    with session_local() as db:
        res = collect_evidence_for_incident(
            db,
            workspace_id=ws_a_id,
            incident_id=UUID(inc_id),
            run_id=UUID(run_id),
            settings=settings,
            http_client=mock_http,
        )
        db.commit()
        assert res["added"] == 5
        assert db.query(Evidence).count() == 5

        # Running identical sample again skips exact canonical_hash duplicates
        res2 = collect_evidence_for_incident(
            db,
            workspace_id=ws_a_id,
            incident_id=UUID(inc_id),
            run_id=UUID(run_id),
            settings=settings,
            http_client=mock_http,
        )
        db.commit()
        assert res2["added"] == 0
        assert res2["skipped_duplicates"] == 5

    # Resolved alert updates status operationally, NEVER proves root cause
    first_alert = payload["alerts"][0]
    assert isinstance(first_alert, dict)
    resolved_payload = {
        "groupKey": "grp-gw-1",
        "alerts": [
            {
                **first_alert,
                "status": "resolved",
                "endsAt": "2026-12-30T11:05:00Z",
            }
        ],
    }
    r_res = client.post(
        f"/api/v1/webhooks/alertmanager/{am_id}",
        json=resolved_payload,
        headers={"Authorization": f"Bearer {bearer}"},
    )
    assert r_res.status_code == 202
    assert client.get(f"/api/v1/incidents/{inc_id}").json()["status"] == "ALERT_RESOLVED"

    events = client.get(f"/api/v1/investigations/{run_id}/events/poll?after_sequence=0").json()
    outcomes = [e["outcome"] for e in events]
    assert outcomes == [
        "ALERT_INGESTED",
        "EVIDENCE_COLLECTED",
        "EVIDENCE_COLLECTED",
        "ALERT_RESOLVED_NOTICE",
    ]
    assert events[-1]["payload"]["root_cause_proven"] is False

    # Metrics probe exposes counters cleanly
    metrics_text = client.get("/metrics").text
    assert "echoproof_alerts_ingested_total 2" in metrics_text
    assert "echoproof_evidence_total 5" in metrics_text

    # Workspace B cannot see Workspace A's incident, evidence, or event stream
    client.post(
        "/api/v1/auth/login",
        json={"email": "b@echoproof.local", "password": "StrongPassB123!"},
        headers={"Origin": ORIGIN},
    )
    assert client.get("/api/v1/incidents").json()["items"] == []
    assert client.get(f"/api/v1/incidents/{inc_id}").status_code == 404
    assert client.get(f"/api/v1/investigations/{run_id}/evidence").status_code == 404
    assert client.get(f"/api/v1/investigations/{run_id}/events/poll").status_code == 404


def test_skip_locked_lease_recovery_and_dlq(
    p1_env: tuple[TestClient, sessionmaker[Session], Settings],
) -> None:
    _, session_local, _ = p1_env
    ws_a_id, _ = _seed_admins(session_local)

    with session_local() as db:
        job, created = enqueue_job(
            db,
            workspace_id=ws_a_id,
            job_type="TEST_TASK",
            idempotency_key="lease-test-1",
            payload={"x": 1},
            max_attempts=2,
        )
        assert created is True and job is not None
        _, created_dup = enqueue_job(
            db,
            workspace_id=ws_a_id,
            job_type="TEST_TASK",
            idempotency_key="lease-test-1",
            payload={"x": 1},
            max_attempts=2,
        )
        assert created_dup is False
        db.commit()

        # Worker 1 claims job, then crashes (lease expires)
        j1 = claim_next_job(db, worker_id="worker-1", lease_seconds=5)
        assert j1 is not None and j1.attempts == 1
        j1.lease_until = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()

        # Worker 2 recovers expired lease!
        j2 = claim_next_job(db, worker_id="worker-2", lease_seconds=30)
        assert j2 is not None and j2.id == j1.id
        assert j2.locked_by == "worker-2"
        assert j2.attempts == 2
        db.commit()

        # Failing at max_attempts moves job cleanly to DEAD_LETTER
        status = fail_job(db, job_id=j2.id, worker_id="worker-2", error_message="simulated failure")
        db.commit()
        assert status == JobStatus.DEAD_LETTER.value
        assert db.query(DecisionEvent).count() == 0
