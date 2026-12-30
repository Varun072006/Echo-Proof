"""Pure Pydantic v2 contracts for ECHO-PROOF DIAGNOSIS.

One-way dependency rule: this module imports ONLY Python stdlib and Pydantic.
No FastAPI, SQLAlchemy, psycopg, httpx, or LLM SDK imports are permitted here.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

SCHEMA_VERSION = "1.0.0"


class StrictModel(BaseModel):
    """Base contract model forbidding unknown extra fields."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class Role(StrEnum):
    ADMIN = "ADMIN"
    ANALYST = "ANALYST"
    VIEWER = "VIEWER"
    LAB_CONTROLLER = "LAB_CONTROLLER"


class ExecutionMode(StrEnum):
    LIVE = "LIVE"
    LAB = "LAB"
    REPLAY = "REPLAY"


class CalibrationStatus(StrEnum):
    CALIBRATED = "CALIBRATED"
    UNCALIBRATED = "UNCALIBRATED"


class GenerationMode(StrEnum):
    LLM = "LLM"
    DEGRADED_TEMPLATE = "DEGRADED_TEMPLATE"
    CACHED_REPLAY = "CACHED_REPLAY"


class DecisionOutcome(StrEnum):
    SELECT = "SELECT"
    SYNTHESIZE = "SYNTHESIZE"
    TEST = "TEST"
    ABSTAIN = "ABSTAIN"


class CausalClass(StrEnum):
    RESOURCE = "RESOURCE"
    NETWORK = "NETWORK"
    CODE_CONFIG = "CODE_CONFIG"
    DEPENDENCY = "DEPENDENCY"
    EXTERNAL = "EXTERNAL"
    UNKNOWN = "UNKNOWN"


class EvidencePolarity(StrEnum):
    SUPPORT = "SUPPORT"
    CONTRADICT = "CONTRADICT"
    NEUTRAL = "NEUTRAL"
    MISSING = "MISSING"


class HypothesisStatus(StrEnum):
    ACTIVE = "ACTIVE"
    REJECTED = "REJECTED"
    EQUIVALENT_GROUP = "EQUIVALENT_GROUP"


class JobStatus(StrEnum):
    PENDING = "PENDING"
    LEASED = "LEASED"
    COMPLETED = "COMPLETED"
    RETRY_WAIT = "RETRY_WAIT"
    DEAD_LETTER = "DEAD_LETTER"


class IntegrationType(StrEnum):
    ALERTMANAGER = "ALERTMANAGER"
    PROMETHEUS = "PROMETHEUS"
    LOKI = "LOKI"
    JAEGER = "JAEGER"
    TOPOLOGY = "TOPOLOGY"


class ErrorEnvelope(StrictModel):
    """Stable API error response payload with zero traceback leakage."""

    code: str
    message: str
    request_id: str
    retryable: bool = False


class ObservablePrediction(StrictModel):
    """Structured observable prediction used for 4-axis distinctness and testing."""

    signal: str = Field(min_length=1, max_length=128)
    scope: str = Field(min_length=1, max_length=128)
    comparator: str = Field(min_length=1, max_length=32)
    direction: str = Field(min_length=1, max_length=32)
    window_seconds: int = Field(ge=1, le=86400)


class EvidenceRecord(StrictModel):
    """Immutable evidence record preserving origin observation and lineage metadata."""

    schema_version: str = SCHEMA_VERSION
    id: UUID
    workspace_id: UUID
    incident_id: UUID
    provider: str
    integration_id: UUID | None = None
    source_id: str
    origin_observation_id: UUID | None = None
    canonical_hash: str
    observed_at: datetime
    ingested_at: datetime
    window_start: datetime | None = None
    window_end: datetime | None = None
    service_id: str | None = None
    trace_id: str | None = None
    span_id: str | None = None
    rule_id: str | None = None
    signal_type: str
    measurement_value: float | None = None
    unit: str | None = None
    redacted_snippet: str | None = Field(default=None, max_length=4000)
    query_ref: str | None = None
    derived_from_ids: tuple[UUID, ...] = ()
    reliability: float = Field(ge=0.0, le=1.0)
    provenance_confidence: float = Field(ge=0.0, le=1.0)
    provenance_reason: str = ""
    is_missing: bool = False
    is_stale: bool = False

    @field_validator("observed_at", "ingested_at", "window_start", "window_end")
    @classmethod
    def ensure_utc(cls, v: datetime | None) -> datetime | None:
        if v is None:
            return None
        if v.tzinfo is None:
            raise ValueError("Timestamps must be timezone-aware UTC datetimes.")
        return v.astimezone(UTC)


class HypothesisRecord(StrictModel):
    """Structured causal hypothesis with bounded vocabulary atoms and predictions."""

    schema_version: str = SCHEMA_VERSION
    id: UUID
    revision: int = Field(ge=1)
    causal_class: CausalClass
    component: str = Field(min_length=1, max_length=128)
    mechanism: str = Field(min_length=1, max_length=256)
    mechanism_atoms: tuple[str, ...] = ()
    assumptions: tuple[str, ...] = ()
    required_evidence: tuple[str, ...] = ()
    predictions: tuple[ObservablePrediction, ...] = ()
    falsifiers: tuple[str, ...] = ()
    related_test_ids: tuple[str, ...] = ()
    compound_of_ids: tuple[UUID, ...] = ()
    distinctness_score: float | None = Field(default=None, ge=0.0, le=1.0)
    status: HypothesisStatus = HypothesisStatus.ACTIVE
    rejection_reason: str | None = None
    is_unknown: bool = False


class EvidenceClaim(StrictModel):
    """Claim linking a hypothesis to an actual persisted evidence ID and exact value."""

    id: UUID
    hypothesis_id: UUID
    evidence_id: UUID | None = None
    polarity: EvidencePolarity
    observed_value_or_quote: str = Field(max_length=1000)
    likelihood_label: str = Field(min_length=1, max_length=64)
    rationale: str = Field(max_length=1000)
    tagger_version: str


class TestDefinitionRecord(StrictModel):
    """Read-only allowlisted diagnostic test specification (never arbitrary shell/SQL/PromQL)."""

    test_id: str = Field(min_length=1, max_length=128)
    action_type: str = Field(min_length=1, max_length=64)
    arg_schema: dict[str, Any] = Field(default_factory=dict)
    applicable_components: tuple[str, ...] = ()
    read_only: bool = True
    cost_units: float = Field(ge=0.0)
    timeout_seconds: int = Field(ge=1, le=120)
    required_role: Role = Role.ANALYST


class DecisionRecord(StrictModel):
    """Auditable gate decision with explicit calibration status and budget state."""

    schema_version: str = SCHEMA_VERSION
    id: UUID
    run_id: UUID
    revision: int = Field(ge=1)
    sequence: int = Field(ge=1)
    outcome: DecisionOutcome
    reason_codes: tuple[str, ...]
    selected_hypothesis_ids: tuple[UUID, ...] = ()
    recommended_test_id: str | None = None
    top_probability: float = Field(ge=0.0, le=1.0)
    margin: float = Field(ge=0.0, le=1.0)
    evidence_coverage: float = Field(ge=0.0, le=1.0)
    calibration_status: CalibrationStatus = CalibrationStatus.UNCALIBRATED
    calibration_version: str | None = None
    policy_version: str
    scorer_version: str
    execution_mode: ExecutionMode
    generation_mode: GenerationMode
    decided_at: datetime

    @field_validator("decided_at")
    @classmethod
    def ensure_utc_decided(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("decided_at must be timezone-aware UTC datetime.")
        return v.astimezone(UTC)
