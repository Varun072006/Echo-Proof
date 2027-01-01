"""Evidence collection orchestration for Phase 1 worker jobs.

Acquires real read-only metrics (Prometheus), logs (Loki), and traces (Jaeger)
from configured workspace integrations, deduplicates semantic observation copies
by ``canonical_hash``, and appends monotonic persisted events on the investigation run.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.monitoring import (
    CollectedObservation,
    JaegerAdapter,
    LokiAdapter,
    PrometheusAdapter,
)
from app.adapters.ssrf import SafeHTTPClient
from app.config import Settings
from app.db.models import (
    DecisionEvent,
    Evidence,
    Incident,
    Integration,
    InvestigationRun,
)
from app.domain.contracts import IntegrationType

logger = logging.getLogger("echoproof.collector")

_DEFAULT_PROM_TEMPLATES = (
    "error_rate_5m",
    "request_rate_1m",
    "latency_p95_seconds_5m",
    "db_pool_in_use",
    "service_up",
)


def append_run_event(
    db: Session,
    *,
    run: InvestigationRun,
    outcome: str,
    payload: dict[str, object],
) -> DecisionEvent:
    """Append a strictly monotonic event sequence row to an investigation run."""
    seq = run.next_sequence
    run.next_sequence = seq + 1
    run.lock_version += 1
    ev = DecisionEvent(
        workspace_id=run.workspace_id,
        run_id=run.id,
        sequence=seq,
        outcome=outcome,
        payload_json=payload,
        created_at=datetime.now(UTC),
    )
    db.add(ev)
    db.flush()
    return ev


def _safe_client_for(settings: Settings) -> SafeHTTPClient:
    return SafeHTTPClient(
        allowed_hosts=settings.allowed_monitoring_hosts_list,
        allowed_ports=settings.allowed_monitoring_ports_set,
        timeout_seconds=float(settings.monitoring_request_timeout_seconds),
        max_response_bytes=2 * 1024 * 1024,
        resolve_dns=True,
    )


def collect_evidence_for_incident(
    db: Session,
    *,
    workspace_id: UUID,
    incident_id: UUID,
    run_id: UUID | None,
    settings: Settings,
    http_client: SafeHTTPClient | None = None,
) -> dict[str, object]:
    """Query enabled workspace telemetry integrations and persist bounded evidence."""
    incident = db.execute(
        select(Incident).where(
            Incident.id == incident_id,
            Incident.workspace_id == workspace_id,
        )
    ).scalar_one_or_none()
    if incident is None:
        return {"status": "incident_missing", "added": 0, "skipped_duplicates": 0}

    service = incident.primary_service or "gateway"
    integrations = (
        db.execute(
            select(Integration).where(
                Integration.workspace_id == workspace_id,
                Integration.is_enabled.is_(True),
            )
        )
        .scalars()
        .all()
    )

    client = http_client or _safe_client_for(settings)
    collected: list[tuple[Integration, CollectedObservation]] = []
    errors: list[dict[str, str]] = []
    now = datetime.now(UTC)

    for integ in integrations:
        if not integ.base_url:
            continue
        try:
            if integ.integration_type == IntegrationType.PROMETHEUS.value:
                prom = PrometheusAdapter(integ.base_url, client)
                for tpl in _DEFAULT_PROM_TEMPLATES:
                    obs = prom.query_template(template_id=tpl, service=service, now=now)
                    collected.append((integ, obs))
            elif integ.integration_type == IntegrationType.LOKI.value:
                loki = LokiAdapter(integ.base_url, client)
                for obs in loki.fetch_recent_error_logs(service=service, limit=10, now=now):
                    collected.append((integ, obs))
            elif integ.integration_type == IntegrationType.JAEGER.value:
                jaeger = JaegerAdapter(integ.base_url, client)
                for obs in jaeger.fetch_recent_traces(service=service, limit=10):
                    collected.append((integ, obs))
        except Exception as exc:
            logger.warning(
                "Telemetry fetch failed integration=%s type=%s err=%s",
                integ.id,
                integ.integration_type,
                type(exc).__name__,
            )
            errors.append(
                {
                    "integration_id": str(integ.id),
                    "integration_type": integ.integration_type,
                    "error": f"{type(exc).__name__}: {str(exc)[:180]}",
                }
            )

    existing_hashes = set(
        db.execute(
            select(Evidence.canonical_hash).where(
                Evidence.workspace_id == workspace_id,
                Evidence.incident_id == incident_id,
            )
        )
        .scalars()
        .all()
    )

    added = 0
    skipped_dupes = 0
    for integ, obs in collected:
        chash = obs.canonical_hash
        if chash in existing_hashes:
            skipped_dupes += 1
            continue
        existing_hashes.add(chash)
        db.add(
            Evidence(
                workspace_id=workspace_id,
                incident_id=incident_id,
                integration_id=integ.id,
                provider=obs.provider,
                source_id=obs.source_id,
                origin_observation_id=None,
                canonical_hash=chash,
                signal_type=obs.signal_type,
                service_id=obs.service_id,
                trace_id=obs.trace_id,
                span_id=obs.span_id,
                measurement_value=obs.measurement_value,
                unit=obs.unit,
                redacted_snippet=obs.redacted_snippet,
                query_ref=obs.query_ref,
                reliability=obs.reliability,
                provenance_confidence=obs.provenance_confidence,
                provenance_reason=obs.provenance_reason,
                is_missing=obs.is_missing,
                is_stale=obs.is_stale,
                observed_at=obs.observed_at,
                ingested_at=now,
                window_start=obs.window_start,
                window_end=obs.window_end,
            )
        )
        added += 1

    incident.updated_at = now
    db.flush()

    if run_id is not None:
        run = db.execute(
            select(InvestigationRun)
            .where(
                InvestigationRun.id == run_id,
                InvestigationRun.workspace_id == workspace_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if run is not None:
            run.status = "EVIDENCE_COLLECTED" if (added > 0 or not errors) else "PARTIAL_EVIDENCE"
            append_run_event(
                db,
                run=run,
                outcome="EVIDENCE_COLLECTED",
                payload={
                    "service": service,
                    "evidence_added": added,
                    "duplicates_skipped": skipped_dupes,
                    "provider_errors": errors,
                    "note": (
                        "Evidence ingested from configured monitoring adapters. "
                        "Reasoning job automatically enqueued."
                    ),
                },
            )

    return {
        "status": "ok",
        "service": service,
        "added": added,
        "skipped_duplicates": skipped_dupes,
        "total_evidence": len(existing_hashes),
        "provider_errors": errors,
    }
