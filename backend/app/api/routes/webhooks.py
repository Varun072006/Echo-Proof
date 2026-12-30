"""Alertmanager webhook ingestion route (separate machine bearer auth).

Security & durability invariants:
- Separate machine auth: ``Authorization: Bearer epw_...`` verified in constant time
  against HMAC-SHA256 hash stored on the scoped ``integrations`` row BEFORE JSON parsing.
- No secrets accepted in query strings / URLs.
- Strict payload byte cap (256 KiB) and per-integration sliding-window rate limit.
- Transactional inbox dedup via unique ``(workspace_id, integration_id, event_key)``;
  ``event_key`` (delivery identity) is distinct from alert ``fingerprint``.
- Returns ``202 Accepted`` ONLY after inbox + incident + job transaction commits.
- Resolved alerts update operational status only; NEVER treated as root-cause proof.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.adapters.crypto import verify_token
from app.adapters.redaction import redact_mapping, redact_text
from app.api.errors import APIError
from app.auth.rate_limit import SlidingWindowRateLimiter
from app.config import Settings, get_settings
from app.db.base import get_db
from app.db.models import (
    AlertInbox,
    AlertIncidentLink,
    AuditEvent,
    Environment,
    Incident,
    Integration,
    InvestigationRun,
)
from app.domain.contracts import ExecutionMode, IntegrationType
from app.jobs.queue import enqueue_job
from app.services.evidence_collector import append_run_event

router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])

MAX_WEBHOOK_BYTES = 256 * 1024
_webhook_limiter = SlidingWindowRateLimiter(max_attempts=120, window_seconds=60)


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _extract_bearer_token(request: Request) -> str:
    if "token" in request.query_params or "secret" in request.query_params:
        raise APIError(
            status_code=400,
            code="SECRET_IN_URL_FORBIDDEN",
            message=(
                "Webhook credentials must be passed in the Authorization header, never the URL."
            ),
        )
    auth_header = request.headers.get("authorization", "")
    if not auth_header.startswith("Bearer "):
        raise APIError(
            status_code=401,
            code="WEBHOOK_AUTH_REQUIRED",
            message="Missing Bearer webhook token.",
        )
    token = auth_header[7:].strip()
    if not token:
        raise APIError(
            status_code=401,
            code="WEBHOOK_AUTH_REQUIRED",
            message="Empty Bearer webhook token.",
        )
    return token


def _compute_event_key(alert: dict[str, Any], group_key: str) -> str:
    """Stable delivery dedup key distinct from alert fingerprint and observation ID."""
    fp = str(alert.get("fingerprint", ""))
    status = str(alert.get("status", "firing"))
    starts_at = str(alert.get("startsAt", ""))
    ends_at = str(alert.get("endsAt", ""))
    raw = f"{group_key}|{fp}|{status}|{starts_at}|{ends_at}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _get_or_create_environment(
    db: Session,
    *,
    workspace_id: UUID,
    env_name: str,
    mode: ExecutionMode,
) -> Environment:
    env = db.execute(
        select(Environment).where(
            Environment.workspace_id == workspace_id,
            Environment.name == env_name,
        )
    ).scalar_one_or_none()
    if env is None:
        env = Environment(
            workspace_id=workspace_id,
            name=env_name,
            mode=mode.value,
            created_at=_utcnow(),
        )
        db.add(env)
        db.flush()
    return env


@router.post("/alertmanager/{integration_id}", status_code=202)
async def receive_alertmanager_webhook(
    integration_id: UUID,
    request: Request,
    db: Session = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> JSONResponse:
    # Authenticate integration before reading/parsing large bodies.
    raw_token = _extract_bearer_token(request)
    rate_key = f"wh:{integration_id}"
    if _webhook_limiter.is_limited(rate_key):
        raise APIError(
            status_code=429,
            code="WEBHOOK_RATE_LIMITED",
            message="Webhook delivery rate limit exceeded.",
            retryable=True,
        )

    integration = db.execute(
        select(Integration).where(
            Integration.id == integration_id,
            Integration.integration_type == IntegrationType.ALERTMANAGER.value,
            Integration.is_enabled.is_(True),
        )
    ).scalar_one_or_none()
    if integration is None or not integration.webhook_token_hash:
        raise APIError(
            status_code=401,
            code="WEBHOOK_AUTH_INVALID",
            message="Invalid webhook integration or credential.",
        )

    if not verify_token(
        raw_token,
        integration.webhook_token_hash,
        settings.session_pepper.get_secret_value(),
    ):
        _webhook_limiter.record_failure(rate_key)
        raise APIError(
            status_code=401,
            code="WEBHOOK_AUTH_INVALID",
            message="Invalid webhook integration or credential.",
        )

    raw_body = await request.body()
    if len(raw_body) > MAX_WEBHOOK_BYTES:
        raise APIError(
            status_code=413,
            code="PAYLOAD_TOO_LARGE",
            message="Webhook payload exceeds maximum allowed size.",
        )

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise APIError(
            status_code=400,
            code="INVALID_JSON",
            message="Malformed JSON webhook payload.",
        ) from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("alerts"), list):
        raise APIError(
            status_code=422,
            code="INVALID_ALERTMANAGER_PAYLOAD",
            message="Expected Alertmanager payload object with an 'alerts' list.",
        )

    alerts = payload["alerts"]
    if len(alerts) > 100:
        raise APIError(
            status_code=422,
            code="TOO_MANY_ALERTS",
            message="Grouped Alertmanager payload exceeds 100 alerts per delivery.",
        )

    group_key = str(payload.get("groupKey", ""))
    workspace_id = integration.workspace_id
    now = _utcnow()
    accepted_count = 0
    duplicate_count = 0
    jobs_created = 0
    affected_incidents: list[str] = []

    for entry in alerts:
        if not isinstance(entry, dict):
            continue
        raw_labels = entry.get("labels")
        labels: dict[str, Any] = raw_labels if isinstance(raw_labels, dict) else {}
        raw_annotations = entry.get("annotations")
        annotations: dict[str, Any] = raw_annotations if isinstance(raw_annotations, dict) else {}
        status = str(entry.get("status", "firing")).lower()
        fingerprint = str(entry.get("fingerprint", "")).strip() or hashlib.sha256(
            json.dumps(labels, sort_keys=True).encode("utf-8")
        ).hexdigest()[:32]
        event_key = _compute_event_key(entry, group_key)

        service = str(labels.get("service") or labels.get("job") or "unknown").strip()[:128]
        env_name = str(labels.get("env") or labels.get("environment") or "lab").strip()[:120]
        mode_raw = str(labels.get("mode", "LAB")).upper()
        exec_mode = (
            ExecutionMode(mode_raw)
            if mode_raw in {m.value for m in ExecutionMode}
            else ExecutionMode.LAB
        )
        severity = str(labels.get("severity", "warning")).lower()[:32]
        alert_name = str(labels.get("alertname", "Alert")).strip()[:180]
        summary = redact_text(str(annotations.get("summary") or alert_name), max_length=256)

        redacted_entry = redact_mapping(
            {
                "status": status,
                "fingerprint": fingerprint,
                "labels": labels,
                "annotations": annotations,
                "startsAt": entry.get("startsAt"),
                "endsAt": entry.get("endsAt"),
            }
        )

        # Idempotent transactional inbox insert.
        inbox_row = db.execute(
            pg_insert(AlertInbox)
            .values(
                workspace_id=workspace_id,
                integration_id=integration_id,
                event_key=event_key,
                fingerprint=fingerprint,
                status=status,
                payload_redacted=redacted_entry,
                received_at=now,
            )
            .on_conflict_do_nothing(constraint="uq_alert_inbox_dedup")
            .returning(AlertInbox)
        ).scalar_one_or_none()

        if inbox_row is None:
            duplicate_count += 1
            continue

        accepted_count += 1
        env = _get_or_create_environment(
            db, workspace_id=workspace_id, env_name=env_name, mode=exec_mode
        )

        # Group by verified environment + active incident + primary service + 30m window.
        window_cutoff = now - timedelta(minutes=30)
        incident = db.execute(
            select(Incident)
            .where(
                Incident.workspace_id == workspace_id,
                Incident.environment_id == env.id,
                Incident.primary_service == service,
                Incident.status == "OPEN",
                Incident.updated_at >= window_cutoff,
            )
            .order_by(Incident.updated_at.desc())
            .limit(1)
        ).scalar_one_or_none()

        if incident is None:
            if status == "resolved":
                # Do not open a brand new incident for an isolated resolved notification.
                continue
            incident = Incident(
                workspace_id=workspace_id,
                environment_id=env.id,
                title=summary,
                severity=severity,
                status="OPEN",
                primary_service=service,
                grouping_reason=f"new_active:env={env_name},service={service},fp={fingerprint[:12]}",
                opened_at=now,
                updated_at=now,
            )
            db.add(incident)
            db.flush()
            link_reason = "opened_incident"
        else:
            incident.updated_at = now
            link_reason = (
                f"grouped_active:env={env_name},service={service},window=30m,status={status}"
            )
            if status == "resolved":
                # Operational status only — NEVER treated as root-cause proof!
                incident.status = "ALERT_RESOLVED"
                incident.resolved_at = now

        db.add(
            AlertIncidentLink(
                workspace_id=workspace_id,
                alert_inbox_id=inbox_row.id,
                incident_id=incident.id,
                link_reason=link_reason,
            )
        )
        affected_incidents.append(str(incident.id))

        if status == "firing":
            # Ensure one initial bounded investigation run per incident fingerprint wave.
            run_idem = f"alert-init:{incident.id}"
            run = db.execute(
                select(InvestigationRun).where(
                    InvestigationRun.workspace_id == workspace_id,
                    InvestigationRun.incident_id == incident.id,
                    InvestigationRun.idempotency_key == run_idem,
                )
            ).scalar_one_or_none()
            if run is None:
                run = InvestigationRun(
                    workspace_id=workspace_id,
                    incident_id=incident.id,
                    idempotency_key=run_idem,
                    execution_mode=exec_mode.value,
                    generation_mode="DEGRADED_TEMPLATE",
                    status="PENDING_EVIDENCE",
                    revision=1,
                    lock_version=0,
                    next_sequence=1,
                    started_at=now,
                    budget_state={
                        "max_substantive_hypotheses": 5,
                        "max_proposals": 10,
                        "max_regenerations": 1,
                        "max_tests": 6,
                        "max_llm_calls": 12,
                        "max_step_seconds": 60,
                        "max_wall_clock_seconds": 600,
                        "max_cost_units": 10.0,
                    },
                )
                db.add(run)
                db.flush()
                append_run_event(
                    db,
                    run=run,
                    outcome="ALERT_INGESTED",
                    payload={
                        "alert_name": alert_name,
                        "fingerprint": fingerprint,
                        "service": service,
                        "severity": severity,
                        "note": "Alert queued for live evidence collection.",
                    },
                )

            _, created = enqueue_job(
                db,
                workspace_id=workspace_id,
                job_type="COLLECT_INCIDENT_EVIDENCE",
                idempotency_key=f"collect:{incident.id}:{fingerprint}",
                payload={
                    "incident_id": str(incident.id),
                    "run_id": str(run.id),
                    "service": service,
                    "trigger": "alertmanager_webhook",
                },
            )
            if created:
                jobs_created += 1
        elif status == "resolved":
            latest_run = db.execute(
                select(InvestigationRun)
                .where(
                    InvestigationRun.workspace_id == workspace_id,
                    InvestigationRun.incident_id == incident.id,
                )
                .order_by(InvestigationRun.started_at.desc())
                .limit(1)
            ).scalar_one_or_none()
            if latest_run is not None:
                append_run_event(
                    db,
                    run=latest_run,
                    outcome="ALERT_RESOLVED_NOTICE",
                    payload={
                        "fingerprint": fingerprint,
                        "root_cause_proven": False,
                        "note": (
                            "Alert resolved operationally; this does NOT prove root cause "
                            "or erase prior investigation evidence."
                        ),
                    },
                )

    integration.last_verified_at = now
    integration.health_status = "HEALTHY"
    db.add(
        AuditEvent(
            workspace_id=workspace_id,
            actor_user_id=None,
            event_type="WEBHOOK_RECEIVED",
            resource_type="integration",
            resource_id=str(integration.id),
            details_json={
                "accepted": accepted_count,
                "duplicates_skipped": duplicate_count,
                "jobs_created": jobs_created,
            },
        )
    )
    # 202 Accepted ONLY after durable commit succeeds.
    db.commit()

    return JSONResponse(
        status_code=202,
        content={
            "status": "accepted",
            "accepted": accepted_count,
            "duplicates_skipped": duplicate_count,
            "jobs_created": jobs_created,
            "incident_ids": sorted(set(affected_incidents)),
        },
    )
