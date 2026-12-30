"""Workspace-scoped incidents, investigation runs, evidence, and SSE event stream."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.errors import APIError
from app.auth.security import AuthContext, get_auth_context, require_role
from app.db.base import get_db, get_session_factory
from app.db.models import (
    AlertIncidentLink,
    DecisionEvent,
    Evidence,
    Incident,
    InvestigationRun,
)
from app.domain.contracts import ExecutionMode, Role
from app.jobs.queue import enqueue_job
from app.services.evidence_collector import append_run_event

router = APIRouter(prefix="/api/v1", tags=["incidents"])


class IncidentSummaryDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    workspace_id: UUID
    environment_id: UUID
    title: str
    severity: str
    status: str
    primary_service: str | None
    grouping_reason: str
    alert_deliveries: int
    unique_evidence_count: int
    latest_run_id: UUID | None
    opened_at: datetime
    resolved_at: datetime | None
    updated_at: datetime


class PaginatedIncidentsDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[IncidentSummaryDTO]
    next_cursor: str | None = None


class StartInvestigationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=4, max_length=128)
    execution_mode: ExecutionMode = ExecutionMode.LAB


class InvestigationRunDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    workspace_id: UUID
    incident_id: UUID
    execution_mode: str
    generation_mode: str
    status: str
    revision: int
    next_sequence: int
    budget_state: dict[str, object]
    started_at: datetime
    completed_at: datetime | None


class EvidenceDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    provider: str
    source_id: str
    canonical_hash: str
    signal_type: str
    service_id: str | None
    trace_id: str | None
    span_id: str | None
    measurement_value: float | None
    unit: str | None
    redacted_snippet: str | None
    query_ref: str | None
    reliability: float
    provenance_confidence: float
    provenance_reason: str
    is_missing: bool
    is_stale: bool
    observed_at: datetime
    ingested_at: datetime


class DecisionEventDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sequence: int
    outcome: str
    payload: dict[str, object]
    created_at: datetime


def _build_incident_summary(db: Session, inc: Incident) -> IncidentSummaryDTO:
    alert_count = (
        db.execute(
            select(func.count(AlertIncidentLink.id)).where(
                AlertIncidentLink.workspace_id == inc.workspace_id,
                AlertIncidentLink.incident_id == inc.id,
            )
        ).scalar_one()
        or 0
    )
    ev_count = (
        db.execute(
            select(func.count(Evidence.id)).where(
                Evidence.workspace_id == inc.workspace_id,
                Evidence.incident_id == inc.id,
            )
        ).scalar_one()
        or 0
    )
    latest_run = db.execute(
        select(InvestigationRun.id)
        .where(
            InvestigationRun.workspace_id == inc.workspace_id,
            InvestigationRun.incident_id == inc.id,
        )
        .order_by(InvestigationRun.started_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    return IncidentSummaryDTO(
        id=inc.id,
        workspace_id=inc.workspace_id,
        environment_id=inc.environment_id,
        title=inc.title,
        severity=inc.severity,
        status=inc.status,
        primary_service=inc.primary_service,
        grouping_reason=inc.grouping_reason,
        alert_deliveries=int(alert_count),
        unique_evidence_count=int(ev_count),
        latest_run_id=latest_run,
        opened_at=inc.opened_at,
        resolved_at=inc.resolved_at,
        updated_at=inc.updated_at,
    )


@router.get("/incidents", response_model=PaginatedIncidentsDTO)
def list_incidents(
    limit: int = Query(default=25, ge=1, le=100),
    status: str | None = Query(default=None, max_length=32),
    ctx: AuthContext = Depends(get_auth_context),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> PaginatedIncidentsDTO:
    stmt = select(Incident).where(Incident.workspace_id == ctx.workspace_id)
    if status:
        stmt = stmt.where(Incident.status == status.strip().upper())
    rows = (
        db.execute(stmt.order_by(Incident.updated_at.desc(), Incident.id.asc()).limit(limit))
        .scalars()
        .all()
    )
    return PaginatedIncidentsDTO(
        items=[_build_incident_summary(db, inc) for inc in rows],
        next_cursor=None,
    )


@router.get("/incidents/{incident_id}", response_model=IncidentSummaryDTO)
def get_incident(
    incident_id: UUID,
    ctx: AuthContext = Depends(get_auth_context),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> IncidentSummaryDTO:
    inc = db.execute(
        select(Incident).where(
            Incident.id == incident_id,
            Incident.workspace_id == ctx.workspace_id,
        )
    ).scalar_one_or_none()
    if inc is None:
        raise APIError(status_code=404, code="INCIDENT_NOT_FOUND", message="Incident not found.")
    return _build_incident_summary(db, inc)


@router.post(
    "/incidents/{incident_id}/investigations",
    response_model=InvestigationRunDTO,
    status_code=202,
)
def start_investigation(
    incident_id: UUID,
    payload: StartInvestigationRequest,
    ctx: AuthContext = Depends(require_role(Role.ADMIN, Role.ANALYST)),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> InvestigationRunDTO:
    inc = db.execute(
        select(Incident).where(
            Incident.id == incident_id,
            Incident.workspace_id == ctx.workspace_id,
        )
    ).scalar_one_or_none()
    if inc is None:
        raise APIError(status_code=404, code="INCIDENT_NOT_FOUND", message="Incident not found.")

    existing = db.execute(
        select(InvestigationRun).where(
            InvestigationRun.workspace_id == ctx.workspace_id,
            InvestigationRun.incident_id == incident_id,
            InvestigationRun.idempotency_key == payload.idempotency_key,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return InvestigationRunDTO(
            id=existing.id,
            workspace_id=existing.workspace_id,
            incident_id=existing.incident_id,
            execution_mode=existing.execution_mode,
            generation_mode=existing.generation_mode,
            status=existing.status,
            revision=existing.revision,
            next_sequence=existing.next_sequence,
            budget_state=existing.budget_state,
            started_at=existing.started_at,
            completed_at=existing.completed_at,
        )

    now = datetime.now(UTC)
    run = InvestigationRun(
        workspace_id=ctx.workspace_id,
        incident_id=incident_id,
        idempotency_key=payload.idempotency_key,
        execution_mode=payload.execution_mode.value,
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
        outcome="INVESTIGATION_STARTED",
        payload={"requested_by": str(ctx.user_id), "mode": payload.execution_mode.value},
    )
    enqueue_job(
        db,
        workspace_id=ctx.workspace_id,
        job_type="COLLECT_INCIDENT_EVIDENCE",
        idempotency_key=f"manual-collect:{run.id}",
        payload={
            "incident_id": str(inc.id),
            "run_id": str(run.id),
            "service": inc.primary_service or "gateway",
            "trigger": "manual_start",
        },
    )
    db.commit()
    db.refresh(run)
    return InvestigationRunDTO(
        id=run.id,
        workspace_id=run.workspace_id,
        incident_id=run.incident_id,
        execution_mode=run.execution_mode,
        generation_mode=run.generation_mode,
        status=run.status,
        revision=run.revision,
        next_sequence=run.next_sequence,
        budget_state=run.budget_state,
        started_at=run.started_at,
        completed_at=run.completed_at,
    )


@router.get("/investigations/{run_id}/evidence", response_model=list[EvidenceDTO])
def get_investigation_evidence(
    run_id: UUID,
    ctx: AuthContext = Depends(get_auth_context),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[EvidenceDTO]:
    run = db.execute(
        select(InvestigationRun).where(
            InvestigationRun.id == run_id,
            InvestigationRun.workspace_id == ctx.workspace_id,
        )
    ).scalar_one_or_none()
    if run is None:
        raise APIError(
            status_code=404, code="INVESTIGATION_NOT_FOUND", message="Investigation run not found."
        )
    rows = (
        db.execute(
            select(Evidence)
            .where(
                Evidence.workspace_id == ctx.workspace_id,
                Evidence.incident_id == run.incident_id,
            )
            .order_by(Evidence.observed_at.desc(), Evidence.id.asc())
            .limit(200)
        )
        .scalars()
        .all()
    )
    return [
        EvidenceDTO(
            id=r.id,
            provider=r.provider,
            source_id=r.source_id,
            canonical_hash=r.canonical_hash,
            signal_type=r.signal_type,
            service_id=r.service_id,
            trace_id=r.trace_id,
            span_id=r.span_id,
            measurement_value=r.measurement_value,
            unit=r.unit,
            redacted_snippet=r.redacted_snippet,
            query_ref=r.query_ref,
            reliability=r.reliability,
            provenance_confidence=r.provenance_confidence,
            provenance_reason=r.provenance_reason,
            is_missing=r.is_missing,
            is_stale=r.is_stale,
            observed_at=r.observed_at,
            ingested_at=r.ingested_at,
        )
        for r in rows
    ]


@router.get("/investigations/{run_id}/events/poll", response_model=list[DecisionEventDTO])
def poll_investigation_events(
    run_id: UUID,
    after_sequence: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(get_auth_context),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[DecisionEventDTO]:
    """Polling fallback paired with persisted monotonic SSE event stream."""
    run = db.execute(
        select(InvestigationRun).where(
            InvestigationRun.id == run_id,
            InvestigationRun.workspace_id == ctx.workspace_id,
        )
    ).scalar_one_or_none()
    if run is None:
        raise APIError(
            status_code=404, code="INVESTIGATION_NOT_FOUND", message="Investigation run not found."
        )
    rows = (
        db.execute(
            select(DecisionEvent)
            .where(
                DecisionEvent.workspace_id == ctx.workspace_id,
                DecisionEvent.run_id == run_id,
                DecisionEvent.sequence > after_sequence,
            )
            .order_by(DecisionEvent.sequence.asc())
            .limit(200)
        )
        .scalars()
        .all()
    )
    return [
        DecisionEventDTO(
            sequence=ev.sequence,
            outcome=ev.outcome,
            payload=ev.payload_json,
            created_at=ev.created_at,
        )
        for ev in rows
    ]


@router.get("/investigations/{run_id}/events")
async def stream_investigation_events(
    run_id: UUID,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    after_sequence: int = Query(default=0, ge=0),
    max_ticks: int = Query(default=30, ge=1, le=120),
    ctx: AuthContext = Depends(get_auth_context),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> StreamingResponse:
    """SSE stream of persisted monotonic events with workspace check & Last-Event-ID resume."""
    run = db.execute(
        select(InvestigationRun).where(
            InvestigationRun.id == run_id,
            InvestigationRun.workspace_id == ctx.workspace_id,
        )
    ).scalar_one_or_none()
    if run is None:
        raise APIError(
            status_code=404, code="INVESTIGATION_NOT_FOUND", message="Investigation run not found."
        )

    start_seq = after_sequence
    if last_event_id and last_event_id.strip().isdigit():
        start_seq = max(start_seq, int(last_event_id.strip()))

    workspace_id = ctx.workspace_id
    session_factory = get_session_factory()

    async def event_gen() -> AsyncGenerator[str, None]:
        cursor = start_seq
        for _ in range(max_ticks):
            with session_factory() as s:
                events = (
                    s.execute(
                        select(DecisionEvent)
                        .where(
                            DecisionEvent.workspace_id == workspace_id,
                            DecisionEvent.run_id == run_id,
                            DecisionEvent.sequence > cursor,
                        )
                        .order_by(DecisionEvent.sequence.asc())
                        .limit(50)
                    )
                    .scalars()
                    .all()
                )
            for ev in events:
                cursor = ev.sequence
                body = json.dumps(
                    {
                        "sequence": ev.sequence,
                        "outcome": ev.outcome,
                        "payload": ev.payload_json,
                        "created_at": ev.created_at.isoformat(),
                    }
                )
                yield f"id: {ev.sequence}\nevent: decision_event\ndata: {body}\n\n"
            if not events:
                yield ": heartbeat\n\n"
            await asyncio.sleep(1.0)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
