"""Test-specific expected posterior risk reduction planner (pure domain).

Computes exact 1-step Bayes risk reduction for each allowlisted read-only test using a
documented conditional outcome model P(O = positive | causal_class). Replaces flat
heuristic risk-reduction estimates without touching hidden truth or LLM confidence.

Constants match ``app.domain.decision.gate``:
    BayesRisk(P) = min(C_abstain, C_wrong * (1 - max_i P(H_i)))
    EPRR(t)      = BayesRisk(P) - sum_o P(O = o) * BayesRisk(P(. | O = o))
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from uuid import UUID

from app.domain.contracts import CausalClass, HypothesisRecord
from app.domain.decision.gate import COST_ABSTAIN, COST_WRONG, CandidateTestOption
from app.domain.planner.registry import ALLOWLISTED_TESTS

# Documented conditional probability P(test yields positive/discriminating signal | causal_class).
# Explicitly uncalibrated prior domain model (never fitted on test labels).
TEST_SIGNAL_LIKELIHOODS: dict[str, dict[CausalClass, float]] = {
    "check_db_pool_usage": {
        CausalClass.RESOURCE: 0.85,
        CausalClass.DEPENDENCY: 0.22,
        CausalClass.CODE_CONFIG: 0.20,
        CausalClass.NETWORK: 0.15,
        CausalClass.EXTERNAL: 0.18,
        CausalClass.UNKNOWN: 0.30,
    },
    "check_service_latency_p95": {
        CausalClass.CODE_CONFIG: 0.80,
        CausalClass.RESOURCE: 0.62,
        CausalClass.DEPENDENCY: 0.55,
        CausalClass.NETWORK: 0.45,
        CausalClass.EXTERNAL: 0.40,
        CausalClass.UNKNOWN: 0.40,
    },
    "check_service_error_rate": {
        CausalClass.DEPENDENCY: 0.82,
        CausalClass.NETWORK: 0.78,
        CausalClass.EXTERNAL: 0.70,
        CausalClass.RESOURCE: 0.55,
        CausalClass.CODE_CONFIG: 0.35,
        CausalClass.UNKNOWN: 0.45,
    },
    "check_recent_traces": {
        CausalClass.DEPENDENCY: 0.86,
        CausalClass.CODE_CONFIG: 0.70,
        CausalClass.NETWORK: 0.64,
        CausalClass.RESOURCE: 0.42,
        CausalClass.EXTERNAL: 0.25,
        CausalClass.UNKNOWN: 0.35,
    },
    "check_recent_error_logs": {
        CausalClass.DEPENDENCY: 0.80,
        CausalClass.RESOURCE: 0.66,
        CausalClass.CODE_CONFIG: 0.60,
        CausalClass.NETWORK: 0.40,
        CausalClass.EXTERNAL: 0.28,
        CausalClass.UNKNOWN: 0.38,
    },
    # Preparatory lineage check has zero direct fault-class EIG by design;
    # justified when duplicate/provenance uncertainty exists.
    "check_provenance_source": {
        CausalClass.RESOURCE: 0.50,
        CausalClass.DEPENDENCY: 0.50,
        CausalClass.CODE_CONFIG: 0.50,
        CausalClass.NETWORK: 0.50,
        CausalClass.EXTERNAL: 0.50,
        CausalClass.UNKNOWN: 0.50,
    },
}


@dataclass(frozen=True)
class TestValueEstimate:
    option: CandidateTestOption
    current_risk: float
    expected_posterior_risk: float
    expected_info_gain_nats: float
    net_value: float


def bayes_risk(probabilities: dict[UUID, float]) -> float:
    if not probabilities:
        return COST_ABSTAIN
    top_p = max(probabilities.values())
    return min(COST_ABSTAIN, COST_WRONG * max(0.0, 1.0 - top_p))


def _entropy(probs: dict[UUID, float]) -> float:
    return -sum(p * math.log(p) for p in probs.values() if p > 0.0)


def _positive_likelihood(test_id: str, hyp: HypothesisRecord) -> float:
    table = TEST_SIGNAL_LIKELIHOODS.get(test_id)
    if table is None:
        return 0.5
    p_hit = table.get(hyp.causal_class, 0.5)
    # Compound hypotheses raise combined observability gently without summing marginals.
    if len(hyp.compound_of_ids) >= 2:
        p_hit = min(0.92, p_hit + 0.08)
    return max(0.02, min(0.98, p_hit))


def estimate_test_values(
    *,
    hypotheses: list[HypothesisRecord],
    probabilities: dict[UUID, float],
    already_run_ids: set[str],
    service: str,
    has_provenance_uncertainty: bool = False,
) -> list[TestValueEstimate]:
    """Compute exact 1-step EPRR and EIG for every eligible allowlisted read-only test."""
    active = [h for h in hypotheses if h.id in probabilities and probabilities[h.id] > 0.0]
    if not active:
        return []

    total_p = sum(probabilities[h.id] for h in active)
    norm_p = {h.id: probabilities[h.id] / total_p for h in active}
    cur_risk = bayes_risk(norm_p)
    cur_ent = _entropy(norm_p)

    estimates: list[TestValueEstimate] = []
    for test_id, spec in sorted(ALLOWLISTED_TESTS.items()):
        if test_id in already_run_ids:
            continue
        if service not in spec.applicable_components:
            continue

        p_pos_by_h = {h.id: _positive_likelihood(test_id, h) for h in active}
        p_pos = sum(norm_p[h.id] * p_pos_by_h[h.id] for h in active)
        p_neg = max(0.0, 1.0 - p_pos)

        exp_risk = 0.0
        exp_ent = 0.0
        for outcome_prob, is_positive in ((p_pos, True), (p_neg, False)):
            if outcome_prob <= 1e-12:
                continue
            post: dict[UUID, float] = {}
            for h in active:
                like = p_pos_by_h[h.id] if is_positive else (1.0 - p_pos_by_h[h.id])
                post[h.id] = (norm_p[h.id] * like) / outcome_prob
            exp_risk += outcome_prob * bayes_risk(post)
            exp_ent += outcome_prob * _entropy(post)

        eprr = max(0.0, cur_risk - exp_risk)
        eig = max(0.0, cur_ent - exp_ent)
        is_prep = test_id == "check_provenance_source" and has_provenance_uncertainty
        option = CandidateTestOption(
            test_id=test_id,
            cost_units=spec.cost_units,
            expected_risk_reduction=round(eprr, 4),
            is_preparatory=is_prep,
        )
        estimates.append(
            TestValueEstimate(
                option=option,
                current_risk=round(cur_risk, 4),
                expected_posterior_risk=round(exp_risk, 4),
                expected_info_gain_nats=round(eig, 4),
                net_value=round(eprr - spec.cost_units, 4),
            )
        )
    return estimates
