"""Phase 2 API routes: hypotheses, lineage, beliefs, decision, tests, manual evidence, replay."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.redaction import redact_text
from app.api.errors import APIError
from app.auth.security import AuthContext, get_auth_context, require_role
from app.config import Settings, get_settings
from app.db.base import get_db
from app.db.models import (
    AuditEvent,
    BeliefSnapshot,
    DecisionEvent,
    Evidence,
    EvidenceClaim,
    EvidenceEdge,
    Hypothesis,
    HypothesisRevision,
    Incident,
    InvestigationRun,
    TestRun,
)
from app.domain.contracts import Role
from app.domain.planner.registry import ALLOWLISTED_TESTS
from app.services.reasoning_pipeline import (
    execute_allowlisted_test,
    replay_what_if,
    run_reasoning_for_investigation,
)

router = APIRouter(prefix="/api/v1/investigations/{run_id}", tags=["reasoning"])


class ManualEvidenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(min_length=2, max_length=200)
    signal_type: str = Field(min_length=2, max_length=64)
    service_id: str = Field(min_length=1, max_length=128)
    measurement_value: float | None = None
    unit: str | None = Field(default=None, max_length=32)
    snippet: str = Field(default="", max_length=2000)
    origin_observation_id: UUID | None = None


class ReplayRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exclude_evidence_ids: list[UUID] = Field(default_factory=list, max_length=100)
    soft_rho: float = Field(default=0.0, ge=0.0, le=1.0)


class ExecuteTestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service: str = Field(min_length=1, max_length=64)


def _get_scoped_run(db: Session, workspace_id: UUID, run_id: UUID) -> InvestigationRun:
    run = db.execute(
        select(InvestigationRun).where(
            InvestigationRun.id == run_id,
            InvestigationRun.workspace_id == workspace_id,
        )
    ).scalar_one_or_none()
    if run is None:
        raise APIError(
            status_code=404,
            code="INVESTIGATION_NOT_FOUND",
            message="Investigation run not found.",
        )
    return run


@router.post("/reason")
def trigger_reasoning(
    run_id: UUID,
    ctx: AuthContext = Depends(require_role(Role.ADMIN, Role.ANALYST)),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, object]:
    _get_scoped_run(db, ctx.workspace_id, run_id)
    result = run_reasoning_for_investigation(
        db,
        workspace_id=ctx.workspace_id,
        run_id=run_id,
        settings=settings,
    )
    db.commit()
    return result


@router.get("/hypotheses")
def get_hypotheses(
    run_id: UUID,
    ctx: AuthContext = Depends(get_auth_context),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, object]:
    _get_scoped_run(db, ctx.workspace_id, run_id)
    rev = db.execute(
        select(HypothesisRevision)
        .where(
            HypothesisRevision.workspace_id == ctx.workspace_id, HypothesisRevision.run_id == run_id
        )
        .order_by(HypothesisRevision.revision.desc())
        .limit(1)
    ).scalar_one_or_none()
    if rev is None:
        return {"revision": 0, "items": []}

    rows = (
        db.execute(
            select(Hypothesis)
            .where(Hypothesis.workspace_id == ctx.workspace_id, Hypothesis.revision_id == rev.id)
            .order_by(
                Hypothesis.is_unknown.asc(), Hypothesis.status.asc(), Hypothesis.causal_class.asc()
            )
        )
        .scalars()
        .all()
    )
    items: list[dict[str, object]] = []
    for h in rows:
        claims = (
            db.execute(
                select(EvidenceClaim).where(
                    EvidenceClaim.workspace_id == ctx.workspace_id,
                    EvidenceClaim.hypothesis_id == h.id,
                )
            )
            .scalars()
            .all()
        )
        items.append(
            {
                "id": str(h.id),
                "causal_class": h.causal_class,
                "component": h.component,
                "mechanism": h.mechanism,
                "status": h.status,
                "is_unknown": h.is_unknown,
                "distinctness_score": h.distinctness_score,
                "rejection_reason": h.rejection_reason,
                "record": h.record_json,
                "claim_counts": {
                    "support": sum(1 for c in claims if c.polarity == "SUPPORT"),
                    "contradict": sum(1 for c in claims if c.polarity == "CONTRADICT"),
                    "neutral": sum(1 for c in claims if c.polarity == "NEUTRAL"),
                    "missing": sum(1 for c in claims if c.polarity == "MISSING"),
                },
            }
        )
    return {"revision": rev.revision, "items": items}


@router.get("/lineage")
def get_lineage(
    run_id: UUID,
    ctx: AuthContext = Depends(get_auth_context),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, object]:
    run = _get_scoped_run(db, ctx.workspace_id, run_id)
    nodes = (
        db.execute(
            select(Evidence).where(
                Evidence.workspace_id == ctx.workspace_id,
                Evidence.incident_id == run.incident_id,
            )
        )
        .scalars()
        .all()
    )
    node_ids = [n.id for n in nodes]
    edges = (
        db.execute(
            select(EvidenceEdge).where(
                EvidenceEdge.workspace_id == ctx.workspace_id,
                EvidenceEdge.source_evidence_id.in_(node_ids),
            )
        )
        .scalars()
        .all()
        if node_ids
        else []
    )
    return {
        "nodes": [
            {
                "id": str(n.id),
                "provider": n.provider,
                "signal_type": n.signal_type,
                "service_id": n.service_id,
                "canonical_hash": n.canonical_hash,
                "origin_observation_id": str(n.origin_observation_id)
                if n.origin_observation_id
                else None,
                "is_missing": n.is_missing,
            }
            for n in nodes
        ],
        "edges": [
            {
                "source": str(e.source_evidence_id),
                "target": str(e.target_evidence_id),
                "edge_type": e.edge_type,
                "rationale": e.rationale,
            }
            for e in edges
        ],
    }


@router.get("/beliefs")
def get_beliefs(
    run_id: UUID,
    ctx: AuthContext = Depends(get_auth_context),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[dict[str, object]]:
    _get_scoped_run(db, ctx.workspace_id, run_id)
    snaps = (
        db.execute(
            select(BeliefSnapshot)
            .where(BeliefSnapshot.workspace_id == ctx.workspace_id, BeliefSnapshot.run_id == run_id)
            .order_by(BeliefSnapshot.sequence.asc())
        )
        .scalars()
        .all()
    )
    return [
        {
            "sequence": s.sequence,
            "calibration_status": s.calibration_status,
            "calibration_version": s.calibration_version,
            "scorer_version": s.scorer_version,
            "data": s.probabilities_json,
            "created_at": s.created_at.isoformat(),
        }
        for s in snaps
    ]


@router.get("/decision")
def get_latest_decision(
    run_id: UUID,
    ctx: AuthContext = Depends(get_auth_context),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, object]:
    run = _get_scoped_run(db, ctx.workspace_id, run_id)
    ev = db.execute(
        select(DecisionEvent)
        .where(
            DecisionEvent.workspace_id == ctx.workspace_id,
            DecisionEvent.run_id == run_id,
            DecisionEvent.outcome.in_(["SELECT", "SYNTHESIZE", "TEST", "ABSTAIN"]),
        )
        .order_by(DecisionEvent.sequence.desc())
        .limit(1)
    ).scalar_one_or_none()
    if ev is None:
        return {"status": run.status, "decision": None, "budget": run.budget_state}
    return {
        "status": run.status,
        "sequence": ev.sequence,
        "outcome": ev.outcome,
        "payload": ev.payload_json,
        "budget": run.budget_state,
        "created_at": ev.created_at.isoformat(),
    }


@router.get("/tests/recommendations")
def get_test_recommendations(
    run_id: UUID,
    ctx: AuthContext = Depends(get_auth_context),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, object]:
    run = _get_scoped_run(db, ctx.workspace_id, run_id)
    incident = db.execute(
        select(Incident).where(
            Incident.id == run.incident_id,
            Incident.workspace_id == ctx.workspace_id,
        )
    ).scalar_one_or_none()
    service = incident.primary_service if incident and incident.primary_service else "gateway"
    already_run = set(
        db.execute(
            select(TestRun.test_id).where(
                TestRun.workspace_id == ctx.workspace_id,
                TestRun.run_id == run_id,
                TestRun.status.in_(["COMPLETED", "NO_DATA", "RESERVED"]),
            )
        )
        .scalars()
        .all()
    )
    eligible = [
        spec.model_dump(mode="json")
        for spec in ALLOWLISTED_TESTS.values()
        if service in spec.applicable_components and spec.test_id not in already_run
    ]
    return {
        "budget": run.budget_state,
        "tests": eligible,
    }


@router.post("/tests/{test_id}/execute")
def execute_test(
    run_id: UUID,
    test_id: str,
    payload: ExecuteTestRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=4, max_length=128),
    ctx: AuthContext = Depends(require_role(Role.ADMIN, Role.ANALYST)),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, object]:
    _get_scoped_run(db, ctx.workspace_id, run_id)
    try:
        return execute_allowlisted_test(
            db,
            workspace_id=ctx.workspace_id,
            run_id=run_id,
            test_id=test_id,
            service=payload.service,
            idempotency_key=idempotency_key,
            requested_by_user_id=ctx.user_id,
            settings=settings,
        )
    except ValueError as exc:
        raise APIError(status_code=409, code="TEST_EXECUTION_REJECTED", message=str(exc)) from exc


@router.post("/evidence", status_code=201)
def add_manual_evidence(
    run_id: UUID,
    payload: ManualEvidenceRequest,
    ctx: AuthContext = Depends(require_role(Role.ADMIN, Role.ANALYST)),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, object]:
    """Import redacted manual evidence (e.g., echo injection demo via real ingestion)."""
    run = _get_scoped_run(db, ctx.workspace_id, run_id)
    redacted = redact_text(payload.snippet)
    val_str = f"{payload.measurement_value:.6f}" if payload.measurement_value is not None else ""
    chash = hashlib.sha256(
        f"manual|{payload.signal_type}|{payload.service_id}|{val_str}|{redacted}".encode()
    ).hexdigest()
    now = datetime.now(UTC)
    row = Evidence(
        id=uuid4(),
        workspace_id=ctx.workspace_id,
        incident_id=run.incident_id,
        provider="manual",
        source_id=payload.source_id,
        origin_observation_id=payload.origin_observation_id,
        canonical_hash=chash,
        signal_type=payload.signal_type,
        service_id=payload.service_id,
        measurement_value=payload.measurement_value,
        unit=payload.unit,
        redacted_snippet=redacted,
        query_ref="manual_import",
        reliability=0.75,
        provenance_confidence=0.8 if payload.origin_observation_id else 0.6,
        provenance_reason="Manual evidence import audited by operator.",
        is_missing=False,
        is_stale=False,
        observed_at=now,
        ingested_at=now,
    )
    db.add(row)
    db.add(
        AuditEvent(
            workspace_id=ctx.workspace_id,
            actor_user_id=ctx.user_id,
            event_type="MANUAL_EVIDENCE_IMPORTED",
            resource_type="evidence",
            resource_id=str(row.id),
            details_json={
                "origin_observation_id": str(payload.origin_observation_id)
                if payload.origin_observation_id
                else None
            },
        )
    )
    db.commit()
    return {
        "id": str(row.id),
        "canonical_hash": chash,
        "origin_observation_id": str(row.origin_observation_id)
        if row.origin_observation_id
        else None,
    }


@router.post("/replay")
def run_what_if_replay(
    run_id: UUID,
    payload: ReplayRequest,
    ctx: AuthContext = Depends(require_role(Role.ADMIN, Role.ANALYST)),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, object]:
    _get_scoped_run(db, ctx.workspace_id, run_id)
    try:
        return replay_what_if(
            db,
            workspace_id=ctx.workspace_id,
            run_id=run_id,
            exclude_evidence_ids=set(payload.exclude_evidence_ids),
            soft_rho=payload.soft_rho,
        )
    except ValueError as exc:
        raise APIError(status_code=422, code="REPLAY_ERROR", message=str(exc)) from exc
