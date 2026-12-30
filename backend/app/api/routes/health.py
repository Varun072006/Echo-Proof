"""Internal liveness and readiness probe endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.api.errors import APIError
from app.api.schemas import HealthResponse
from app.db.base import get_db
from app.db.models import AlertInbox, Evidence, Incident, Job

router = APIRouter(tags=["health"])


@router.get("/health/live", response_model=HealthResponse)
def health_live() -> HealthResponse:
    return HealthResponse(status="ok", component="api", phase="phase-1")


@router.get("/health/ready", response_model=HealthResponse)
def health_ready(db: Session = Depends(get_db)) -> HealthResponse:  # noqa: B008
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        raise APIError(
            status_code=503,
            code="DB_UNAVAILABLE",
            message="Database readiness check failed.",
            retryable=True,
        ) from exc
    return HealthResponse(status="ready", component="api", phase="phase-1")


@router.get("/metrics", response_class=PlainTextResponse)
def metrics(db: Session = Depends(get_db)) -> PlainTextResponse:  # noqa: B008
    """Internal Prometheus-format operational counters (no secrets or tenant data)."""
    alert_total = int(db.execute(select(func.count(AlertInbox.id))).scalar_one() or 0)
    incident_total = int(db.execute(select(func.count(Incident.id))).scalar_one() or 0)
    evidence_total = int(db.execute(select(func.count(Evidence.id))).scalar_one() or 0)
    job_rows = db.execute(select(Job.status, func.count(Job.id)).group_by(Job.status)).all()

    lines = [
        "# HELP echoproof_alerts_ingested_total Total unique alert deliveries in inbox.",
        "# TYPE echoproof_alerts_ingested_total counter",
        f"echoproof_alerts_ingested_total {alert_total}",
        "# HELP echoproof_incidents_total Total incidents persisted.",
        "# TYPE echoproof_incidents_total gauge",
        f"echoproof_incidents_total {incident_total}",
        "# HELP echoproof_evidence_total Total canonical evidence rows persisted.",
        "# TYPE echoproof_evidence_total counter",
        f"echoproof_evidence_total {evidence_total}",
        "# HELP echoproof_jobs_by_status Durable job queue counts by status.",
        "# TYPE echoproof_jobs_by_status gauge",
    ]
    for status, cnt in job_rows:
        lines.append(f'echoproof_jobs_by_status{{status="{status}"}} {int(cnt)}')
    return PlainTextResponse("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")
