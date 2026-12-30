"""Deterministic decision gate and budget controller (pure domain).

Rules from specification:
- SELECT: top >= 0.80, margin >= 0.25, coverage >= 0.60, no tie, no critical
  contradiction, no UNKNOWN leading, no OOD blocker, calibration permitted.
- SYNTHESIZE: explicit mutually exclusive compound state >= 0.85 with joint-specific
  support (never sum P(H1) + P(H2)).
- TEST: valid read-only action within budget with positive expected net value (or
  justified preparatory action).
- ABSTAIN: reason-coded refusal otherwise. Ties NEVER SELECT.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from uuid import UUID

from app.domain.contracts import CalibrationStatus, DecisionOutcome

SELECT_THRESHOLD = 0.80
SYNTHESIZE_THRESHOLD = 0.85
MIN_MARGIN = 0.25
MIN_COVERAGE = 0.60
TIE_EPSILON = 1e-6
COST_WRONG = 10.0
COST_ABSTAIN = 3.5


@dataclass(frozen=True)
class BudgetState:
    max_substantive_hypotheses: int = 5
    max_proposals: int = 10
    max_regenerations: int = 1
    max_tests: int = 6
    max_llm_calls: int = 12
    max_step_seconds: int = 60
    max_wall_clock_seconds: int = 600
    max_cost_units: float = 10.0

    proposals_used: int = 0
    regenerations_used: int = 0
    tests_used: int = 0
    llm_calls_used: int = 0
    cost_used: float = 0.0

    def can_run_test(self, cost_units: float) -> bool:
        return (
            self.tests_used < self.max_tests
            and (self.cost_used + cost_units) <= self.max_cost_units + 1e-9
        )

    def reserve_test(self, cost_units: float) -> BudgetState:
        if not self.can_run_test(cost_units):
            raise ValueError("Budget exhausted for requested diagnostic test.")
        return replace(
            self,
            tests_used=self.tests_used + 1,
            cost_used=round(self.cost_used + cost_units, 6),
        )

    def reserve_llm_call(self) -> BudgetState:
        if self.llm_calls_used >= self.max_llm_calls:
            raise ValueError("LLM call budget exhausted.")
        return replace(self, llm_calls_used=self.llm_calls_used + 1)


@dataclass(frozen=True)
class CandidateTestOption:
    test_id: str
    cost_units: float
    expected_risk_reduction: float
    is_preparatory: bool = False


@dataclass(frozen=True)
class GateEvaluation:
    outcome: DecisionOutcome
    reason_codes: tuple[str, ...]
    selected_ids: tuple[UUID, ...]
    recommended_test_id: str | None
    top_probability: float
    margin: float


def evaluate_gate(
    *,
    probabilities: dict[UUID, float],
    unknown_id: UUID,
    compound_ids: set[UUID],
    evidence_coverage: float,
    independent_evidence_count: int,
    has_critical_contradiction: bool,
    is_out_of_domain: bool,
    calibration_status: CalibrationStatus,
    budget: BudgetState,
    candidate_tests: list[CandidateTestOption],
    allow_uncalibrated_select: bool = False,
) -> GateEvaluation:
    """Deterministically evaluate SELECT / SYNTHESIZE / TEST / ABSTAIN with reason codes."""
    if not probabilities:
        return GateEvaluation(
            outcome=DecisionOutcome.ABSTAIN,
            reason_codes=("NO_HYPOTHESES",),
            selected_ids=(),
            recommended_test_id=None,
            top_probability=0.0,
            margin=0.0,
        )

    ranked = sorted(probabilities.items(), key=lambda kv: (-kv[1], str(kv[0])))
    top_id, top_p = ranked[0]
    second_p = ranked[1][1] if len(ranked) > 1 else 0.0
    margin = max(0.0, top_p - second_p)
    is_tie = len(ranked) > 1 and abs(top_p - second_p) <= TIE_EPSILON

    blockers: list[str] = []
    if is_tie:
        blockers.append("TIE_NO_SELECT")
    if top_id == unknown_id:
        blockers.append("UNKNOWN_LEADS")
    if evidence_coverage < MIN_COVERAGE:
        blockers.append("INSUFFICIENT_EVIDENCE_COVERAGE")
    if independent_evidence_count < 1:
        blockers.append("NO_INDEPENDENT_EVIDENCE")
    if has_critical_contradiction:
        blockers.append("CRITICAL_CONTRADICTION")
    if is_out_of_domain:
        blockers.append("OUT_OF_DOMAIN")
    if calibration_status == CalibrationStatus.UNCALIBRATED and not allow_uncalibrated_select:
        blockers.append("UNCALIBRATED_BELIEF")

    # 1. Explicit compound state synthesis (never summed marginals!)
    if (
        not blockers
        and top_id in compound_ids
        and top_p >= SYNTHESIZE_THRESHOLD
        and margin >= MIN_MARGIN
    ):
        return GateEvaluation(
            outcome=DecisionOutcome.SYNTHESIZE,
            reason_codes=("EXPLICIT_JOINT_THRESHOLD_MET",),
            selected_ids=(top_id,),
            recommended_test_id=None,
            top_probability=top_p,
            margin=margin,
        )

    # 2. Single-cause selection
    if (
        not blockers
        and top_id not in compound_ids
        and top_p >= SELECT_THRESHOLD
        and margin >= MIN_MARGIN
    ):
        return GateEvaluation(
            outcome=DecisionOutcome.SELECT,
            reason_codes=("CALIBRATED_THRESHOLD_MET",),
            selected_ids=(top_id,),
            recommended_test_id=None,
            top_probability=top_p,
            margin=margin,
        )

    if top_id in compound_ids and top_p < SYNTHESIZE_THRESHOLD:
        blockers.append("JOINT_BELOW_THRESHOLD")
    elif top_id not in compound_ids and top_p < SELECT_THRESHOLD:
        blockers.append("BELOW_SELECT_THRESHOLD")
    if margin < MIN_MARGIN and not is_tie:
        blockers.append("LOW_MARGIN")

    # 3. Consider bounded read-only test with positive expected value net cost
    # (or explicitly validated preparatory test).
    feasible = [
        opt
        for opt in candidate_tests
        if budget.can_run_test(opt.cost_units)
        and ((opt.expected_risk_reduction - opt.cost_units) > 0.0 or opt.is_preparatory)
    ]
    if feasible:
        best = max(
            feasible,
            key=lambda o: (o.expected_risk_reduction - o.cost_units, -o.cost_units, o.test_id),
        )
        reason = (
            "PREPARATORY_TEST_RECOMMENDED"
            if best.is_preparatory and (best.expected_risk_reduction - best.cost_units) <= 0.0
            else "POSITIVE_NET_RISK_REDUCTION"
        )
        return GateEvaluation(
            outcome=DecisionOutcome.TEST,
            reason_codes=tuple(blockers + [reason]),
            selected_ids=(),
            recommended_test_id=best.test_id,
            top_probability=top_p,
            margin=margin,
        )

    if not budget.can_run_test(0.0) or (
        candidate_tests and all(not budget.can_run_test(o.cost_units) for o in candidate_tests)
    ):
        blockers.append("BUDGET_EXHAUSTED")
    elif not candidate_tests:
        blockers.append("NO_VALID_TEST")

    return GateEvaluation(
        outcome=DecisionOutcome.ABSTAIN,
        reason_codes=tuple(dict.fromkeys(blockers)) or ("ABSTAIN_CONSERVATIVE",),
        selected_ids=(),
        recommended_test_id=None,
        top_probability=top_p,
        margin=margin,
    )
