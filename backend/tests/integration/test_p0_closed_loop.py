"""P0 closed-loop integration tests on real PostgreSQL 16 (requires TEST_DATABASE_URL)."""

from __future__ import annotations

import os
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.monitoring import CollectedObservation
from app.auth.passwords import hash_password
from app.config import Settings
from app.db.base import get_db
from app.db.models import (
    BeliefSnapshot,
    DecisionEvent,
    Environment,
    Evidence,
    EvidenceEdge,
    HypothesisRevision,
    Incident,
    Integration,
    InvestigationRun,
    Job,
    Membership,
    User,
    Workspace,
)
from app.domain.contracts import Role
from app.jobs.queue import enqueue_job
from app.main import create_app
from app.services.reasoning_pipeline import (
    _load_derived_from_map,
    execute_allowlisted_test,
    run_reasoning_for_investigation,
)
from app.worker import process_one_job

BACKEND_ROOT = Path(__file__).resolve().parents[2]
ORIGIN = "http://127.0.0.1:8088"


def _test_db_url() -> str | None:
    return os.environ.get("TEST_DATABASE_URL")


@pytest.fixture(scope="module")
def p0_engine() -> Generator[Engine, None, None]:
    url = _test_db_url()
    assert url is not None
    os.environ["DATABASE_URL"] = url
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")
    eng = create_engine(url, pool_pre_ping=True, future=True)
    yield eng
    eng.dispose()


def _make_settings(db_url: str) -> Settings:
    key = Fernet.generate_key().decode("utf-8")
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="test",
        database_url=db_url,  # type: ignore[arg-type]
        session_pepper="p" * 64,  # type: ignore[arg-type]
        csrf_secret="q" * 64,  # type: ignore[arg-type]
        encryption_keys=f"v1:{key}",  # type: ignore[arg-type]
        encryption_active_key_id="v1",
        dev_insecure_localhost_cookies=True,
        allowed_origins=ORIGIN,
        monitoring_allowed_hosts="prometheus,localhost,127.0.0.1",
        monitoring_allowed_ports="80,443,9090,3100,16686",
    )


def _seed_workspace_incident(
    db: Session,
    *,
    service: str = "payment",
    with_prom: bool = False,
) -> tuple[Workspace, User, Incident, InvestigationRun]:
    ws = Workspace(name="P0 WS", slug=f"p0-ws-{uuid4().hex[:6]}")
    u = User(
        email=f"p0-{uuid4().hex[:6]}@echoproof.local",
        display_name="P0 Admin",
        password_hash=hash_password("P0AdminPass123!"),
    )
    db.add_all([ws, u])
    db.flush()
    db.add(Membership(workspace_id=ws.id, user_id=u.id, role=Role.ADMIN.value))
    env = Environment(workspace_id=ws.id, name="lab", mode="LAB")
    db.add(env)
    db.flush()
    if with_prom:
        db.add(
            Integration(
                workspace_id=ws.id,
                name="Lab Prom",
                integration_type="PROMETHEUS",
                base_url="http://prometheus:9090",
                is_enabled=True,
            )
        )
    inc = Incident(
        workspace_id=ws.id,
        environment_id=env.id,
        title="Payment 5xx Spike",
        severity="critical",
        status="OPEN",
        primary_service=service,
    )
    db.add(inc)
    db.flush()
    run = InvestigationRun(
        workspace_id=ws.id,
        incident_id=inc.id,
        idempotency_key=f"inv-{uuid4().hex[:8]}",
        execution_mode="LAB",
        status="PENDING",
    )
    db.add(run)
    db.commit()
    return ws, u, inc, run


@pytest.mark.skipif(not _test_db_url(), reason="TEST_DATABASE_URL not set")
def test_worker_auto_enqueues_and_runs_reasoning_after_collection(p0_engine: Engine) -> None:
    session_local = sessionmaker(bind=p0_engine, autoflush=False, autocommit=False)
    with p0_engine.begin() as conn:
        conn.execute(text("TRUNCATE TABLE jobs, workspaces CASCADE"))

    settings = _make_settings(str(p0_engine.url.render_as_string(hide_password=False)))
    with session_local() as db:
        ws, _u, inc, run = _seed_workspace_incident(db, service="payment", with_prom=False)
        enqueue_job(
            db,
            workspace_id=ws.id,
            job_type="COLLECT_INCIDENT_EVIDENCE",
            idempotency_key=f"collect-{run.id}",
            payload={"incident_id": str(inc.id), "run_id": str(run.id)},
        )
        db.commit()

        # 1st tick: collect evidence -> MUST auto-enqueue REASON_INCIDENT
        assert process_one_job(db, worker_id="w-p0", settings=settings) is True
        reason_job = db.execute(
            select(Job).where(Job.workspace_id == ws.id, Job.job_type == "REASON_INCIDENT")
        ).scalar_one_or_none()
        assert reason_job is not None
        assert reason_job.status == "PENDING"

        # 2nd tick: execute REASON_INCIDENT -> MUST persist hypotheses, beliefs, and decision
        assert process_one_job(db, worker_id="w-p0", settings=settings) is True
        revs = db.execute(
            select(HypothesisRevision).where(HypothesisRevision.run_id == run.id)
        ).scalars().all()
        snaps = db.execute(
            select(BeliefSnapshot).where(BeliefSnapshot.run_id == run.id)
        ).scalars().all()
        events = db.execute(
            select(DecisionEvent).where(DecisionEvent.run_id == run.id)
        ).scalars().all()
        assert len(revs) == 1
        assert len(snaps) == 1
        assert any(e.outcome in {"SELECT", "SYNTHESIZE", "TEST", "ABSTAIN"} for e in events)


@pytest.mark.skipif(not _test_db_url(), reason="TEST_DATABASE_URL not set")
def test_closed_loop_test_persistence_eligibility_statuses_and_recommendations(
    p0_engine: Engine,
) -> None:
    session_local = sessionmaker(bind=p0_engine, autoflush=False, autocommit=False)
    with p0_engine.begin() as conn:
        conn.execute(text("TRUNCATE TABLE jobs, workspaces CASCADE"))

    db_url = str(p0_engine.url.render_as_string(hide_password=False))
    settings = _make_settings(db_url)

    with session_local() as db:
        ws, u, inc, run = _seed_workspace_incident(db, service="payment", with_prom=True)
        run_reasoning_for_investigation(db, workspace_id=ws.id, run_id=run.id, settings=settings)
        db.commit()

        # 1. Server-side rejects inapplicable component test (check_db_pool_usage not on payment)
        with pytest.raises(ValueError, match="not applicable"):
            execute_allowlisted_test(
                db,
                workspace_id=ws.id,
                run_id=run.id,
                test_id="check_db_pool_usage",
                service="payment",
                idempotency_key="k-inapp",
                requested_by_user_id=u.id,
                settings=settings,
            )

        # 2. Missing matching integration reports UNAVAILABLE (never COMPLETED)
        res_unavail = execute_allowlisted_test(
            db,
            workspace_id=ws.id,
            run_id=run.id,
            test_id="check_recent_traces",
            service="payment",
            idempotency_key="k-unavail",
            requested_by_user_id=u.id,
            settings=settings,
        )
        assert res_unavail["status"] == "UNAVAILABLE"
        assert res_unavail["evidence_added"] == 0
        assert res_unavail["rescored"] is False

        # 3. Real observation persists as Evidence AND triggers automatic belief re-scoring
        fake_obs = CollectedObservation(
            provider="prometheus",
            source_id="prom:error_rate_5m:payment",
            signal_type="metric:error_rate_5m",
            service_id="payment",
            observed_at=datetime.now(UTC),
            window_start=None,
            window_end=datetime.now(UTC),
            measurement_value=0.72,
            unit="ratio",
            redacted_snippet=None,
            query_ref="template:error_rate_5m(service=payment)",
            trace_id=None,
            span_id=None,
            reliability=0.92,
            provenance_confidence=0.95,
            provenance_reason="Direct Prometheus query",
            is_missing=False,
            is_stale=False,
        )
        with patch(
            "app.services.reasoning_pipeline.PrometheusAdapter.query_template",
            return_value=fake_obs,
        ):
            res_ok = execute_allowlisted_test(
                db,
                workspace_id=ws.id,
                run_id=run.id,
                test_id="check_service_error_rate",
                service="payment",
                idempotency_key="k-ok-1",
                requested_by_user_id=u.id,
                settings=settings,
            )

        assert res_ok["status"] == "COMPLETED"
        assert res_ok["evidence_added"] == 1
        assert res_ok["rescored"] is True
        ev_rows = db.execute(select(Evidence).where(Evidence.incident_id == inc.id)).scalars().all()
        assert len(ev_rows) == 1
        assert "check_service_error_rate" in ev_rows[0].provenance_reason
        snaps = db.execute(
            select(BeliefSnapshot).where(BeliefSnapshot.run_id == run.id)
        ).scalars().all()
        assert len(snaps) == 2  # initial + auto-rescored after test!

        # 4. Repeat execution of same test with FRESH idempotency key is rejected server-side
        with pytest.raises(ValueError, match="already been executed"):
            execute_allowlisted_test(
                db,
                workspace_id=ws.id,
                run_id=run.id,
                test_id="check_service_error_rate",
                service="payment",
                idempotency_key="k-ok-fresh-key",
                requested_by_user_id=u.id,
                settings=settings,
            )

        # 5. Test recommendations endpoint excludes both inapplicable and already-run tests
        app = create_app(settings)

        def _override_db() -> Generator[Session, None, None]:
            s = session_local()
            try:
                yield s
            finally:
                s.close()

        app.dependency_overrides[get_db] = _override_db
        with TestClient(app) as client:
            lr = client.post(
                "/api/v1/auth/login",
                json={"email": u.email, "password": "P0AdminPass123!"},
                headers={"Origin": ORIGIN},
            )
            assert lr.status_code == 200
            recs = client.get(f"/api/v1/investigations/{run.id}/tests/recommendations")
            assert recs.status_code == 200
            ids = {t["test_id"] for t in recs.json()["tests"]}
            assert "check_db_pool_usage" not in ids  # inapplicable to payment
            assert "check_service_error_rate" not in ids  # already completed
            assert "check_recent_traces" in ids  # previously UNAVAILABLE -> retryable


@pytest.mark.skipif(not _test_db_url(), reason="TEST_DATABASE_URL not set")
def test_budgets_wall_clock_regeneration_cap_and_provenance_round_trip(p0_engine: Engine) -> None:
    session_local = sessionmaker(bind=p0_engine, autoflush=False, autocommit=False)
    with p0_engine.begin() as conn:
        conn.execute(text("TRUNCATE TABLE jobs, workspaces CASCADE"))

    settings = _make_settings(str(p0_engine.url.render_as_string(hide_password=False)))
    with session_local() as db:
        ws, _u, inc, run = _seed_workspace_incident(db, service="gateway")

        # Initial reasoning (rev 1) + 1 allowed regeneration (rev 2) + 3rd call must rescore only
        r1 = run_reasoning_for_investigation(
            db, workspace_id=ws.id, run_id=run.id, settings=settings
        )
        r2 = run_reasoning_for_investigation(
            db, workspace_id=ws.id, run_id=run.id, settings=settings
        )
        r3 = run_reasoning_for_investigation(
            db, workspace_id=ws.id, run_id=run.id, settings=settings
        )
        assert r1["revision"] == 1
        assert r2["revision"] == 2
        assert r3["revision"] == 2
        assert r3["rescore_only"] is True
        assert "REGENERATION_BUDGET_EXHAUSTED" in r3["reason_codes"]  # type: ignore[operator]

        # Provenance edge round-trip via _load_derived_from_map
        e1 = Evidence(
            workspace_id=ws.id,
            incident_id=inc.id,
            provider="prometheus",
            source_id="src-1",
            canonical_hash="hash-root",
            signal_type="metric:error_rate_5m",
            service_id="gateway",
            observed_at=datetime.now(UTC),
            ingested_at=datetime.now(UTC),
        )
        e2 = Evidence(
            workspace_id=ws.id,
            incident_id=inc.id,
            provider="manual",
            source_id="src-2",
            canonical_hash="hash-derived",
            signal_type="metric:error_rate_5m",
            service_id="gateway",
            observed_at=datetime.now(UTC),
            ingested_at=datetime.now(UTC),
        )
        db.add_all([e1, e2])
        db.flush()
        db.add(
            EvidenceEdge(
                workspace_id=ws.id,
                source_evidence_id=e1.id,
                target_evidence_id=e2.id,
                edge_type="DERIVED_FROM",
                rationale="test round-trip",
            )
        )
        db.flush()
        dmap = _load_derived_from_map(db, ws.id, [e1.id, e2.id])
        assert dmap[e2.id] == (e1.id,)

        # Wall-clock exhaustion returns ABSTAIN with explicit code
        run.started_at = datetime.now(UTC) - timedelta(seconds=900)
        db.flush()
        r_expired = run_reasoning_for_investigation(
            db, workspace_id=ws.id, run_id=run.id, settings=settings
        )
        assert r_expired["outcome"] == "ABSTAIN"
        assert "WALL_CLOCK_BUDGET_EXHAUSTED" in r_expired["reason_codes"]  # type: ignore[operator]
        db.commit()
