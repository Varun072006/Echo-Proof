"""Unit tests for pure domain Pydantic v2 contracts."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.domain.contracts import (
    CalibrationStatus,
    DecisionOutcome,
    DecisionRecord,
    ErrorEnvelope,
    EvidenceRecord,
    ExecutionMode,
    GenerationMode,
)


def test_error_envelope_forbids_extra_fields() -> None:
    env = ErrorEnvelope(code="BAD", message="oops", request_id="r1", retryable=False)
    assert env.model_dump() == {
        "code": "BAD",
        "message": "oops",
        "request_id": "r1",
        "retryable": False,
    }
    with pytest.raises(ValidationError):
        ErrorEnvelope(
            code="BAD",
            message="oops",
            request_id="r1",
            retryable=False,
            traceback="should fail",  # type: ignore[call-arg]
        )


def test_evidence_record_requires_timezone_aware_timestamps() -> None:
    with pytest.raises(ValidationError, match="timezone-aware"):
        EvidenceRecord(
            id=uuid4(),
            workspace_id=uuid4(),
            incident_id=uuid4(),
            provider="prometheus",
            source_id="prom-1",
            canonical_hash="abc123",
            observed_at=datetime(2026, 12, 30, 10, 0, 0),  # naive
            ingested_at=datetime.now(UTC),
            signal_type="metric",
            reliability=0.9,
            provenance_confidence=0.8,
        )


def test_decision_record_preserves_honest_mode_and_calibration_flags() -> None:
    rec = DecisionRecord(
        id=uuid4(),
        run_id=uuid4(),
        revision=1,
        sequence=1,
        outcome=DecisionOutcome.ABSTAIN,
        reason_codes=("INSUFFICIENT_EVIDENCE",),
        top_probability=0.42,
        margin=0.05,
        evidence_coverage=0.3,
        calibration_status=CalibrationStatus.UNCALIBRATED,
        policy_version="fallback-v0",
        scorer_version="scorer-v0",
        execution_mode=ExecutionMode.LAB,
        generation_mode=GenerationMode.DEGRADED_TEMPLATE,
        decided_at=datetime.now(UTC),
    )
    assert rec.calibration_status == CalibrationStatus.UNCALIBRATED
    assert rec.generation_mode == GenerationMode.DEGRADED_TEMPLATE
