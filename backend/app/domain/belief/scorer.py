"""Deterministic log-likelihood belief scorer and temperature calibration (pure domain).

Math contract:
    score_i = log(prior_i) + sum_{g in canonical_groups} w_g * log(L_g(H_i))
    P_i = exp(score_i - logsumexp(scores))

Invariants:
- Identical result regardless of evidence arrival order.
- Missing evidence contributes factor 1.0 (log 0.0) — never negative update.
- Equal factor across all hypotheses leaves ranking and probabilities unchanged.
- Exact/derived echoes collapse to canonical group weight once (0 echo drift).
- Never sum P(H1) + P(H2) as joint probability; score explicit mutually exclusive states.
- Beliefs remain labeled UNCALIBRATED unless a validated temperature artifact is provided.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from uuid import UUID

from app.domain.contracts import CalibrationStatus, EvidenceClaim, EvidencePolarity
from app.domain.lineage.graph import EvidenceGroup

# Initial heuristic likelihood factor map (explicitly UNCALIBRATED until fit on TRAIN).
HEURISTIC_FACTORS: dict[str, float] = {
    "STRONG_SUPPORT": 4.0,
    "WEAK_SUPPORT": 1.6,
    "NEUTRAL": 1.0,
    "WEAK_CONTRADICT": 0.6,
    "STRONG_CONTRADICT": 0.25,
}

DEFAULT_UNKNOWN_PRIOR = 0.10


def _logsumexp(values: list[float]) -> float:
    m = max(values)
    return m + math.log(sum(math.exp(v - m) for v in values))


def factor_for_label(label: str, *, factor_table: dict[str, float] | None = None) -> float:
    table = factor_table or HEURISTIC_FACTORS
    val = table.get(label.strip().upper(), 1.0)
    if val <= 0.0:
        raise ValueError(f"Likelihood factor must be strictly positive, got {val}.")
    return val


@dataclass(frozen=True)
class BeliefResult:
    probabilities: dict[UUID, float]
    raw_probabilities: dict[UUID, float]
    log_scores: dict[UUID, float]
    entropy: float
    calibration_status: CalibrationStatus
    calibration_version: str | None
    temperature: float


def score_beliefs(
    *,
    priors: dict[UUID, float],
    groups: list[EvidenceGroup],
    claims: list[EvidenceClaim],
    factor_table: dict[str, float] | None = None,
    calibration_temperature: float | None = None,
    calibration_version: str | None = None,
) -> BeliefResult:
    """Compute stabilized posterior probabilities over mutually exclusive hypothesis IDs."""
    if not priors:
        raise ValueError("priors must contain at least one hypothesis.")
    hyp_ids = sorted(priors.keys(), key=str)
    for hid in hyp_ids:
        if priors[hid] <= 0.0:
            raise ValueError(f"Prior for hypothesis {hid} must be > 0.")

    # Index claims deterministically by (evidence_id, hypothesis_id).
    # Only canonical root evidence IDs enter scoring so exact/derived echoes add zero weight.
    claim_by_ev_hyp: dict[tuple[UUID, UUID], EvidenceClaim] = {}
    for claim in sorted(claims, key=lambda c: str(c.id)):
        if claim.evidence_id is None:
            continue
        if claim.polarity == EvidencePolarity.MISSING:
            continue
        key = (claim.evidence_id, claim.hypothesis_id)
        # Preserve earliest deterministic claim if duplicate tag exists for same pair.
        claim_by_ev_hyp.setdefault(key, claim)

    log_scores: dict[UUID, float] = {hid: math.log(priors[hid]) for hid in hyp_ids}

    for grp in sorted(groups, key=lambda g: str(g.canonical_id)):
        cid = grp.canonical_id
        w = grp.weight
        if w <= 0.0:
            continue
        for hid in hyp_ids:
            matched_claim = claim_by_ev_hyp.get((cid, hid))
            if matched_claim is None:
                continue
            factor = factor_for_label(matched_claim.likelihood_label, factor_table=factor_table)
            log_scores[hid] += w * math.log(factor)

    score_vec = [log_scores[hid] for hid in hyp_ids]
    lse_raw = _logsumexp(score_vec)
    raw_probs = {hid: math.exp(log_scores[hid] - lse_raw) for hid in hyp_ids}

    if calibration_temperature is not None and calibration_temperature > 0.0:
        scaled_vec = [s / calibration_temperature for s in score_vec]
        lse_cal = _logsumexp(scaled_vec)
        probs = {
            hid: math.exp((log_scores[hid] / calibration_temperature) - lse_cal) for hid in hyp_ids
        }
        cal_status = CalibrationStatus.CALIBRATED
        temp_used = calibration_temperature
    else:
        probs = dict(raw_probs)
        cal_status = CalibrationStatus.UNCALIBRATED
        temp_used = 1.0

    entropy = -sum(p * math.log(p) for p in probs.values() if p > 0.0)
    return BeliefResult(
        probabilities=probs,
        raw_probabilities=raw_probs,
        log_scores=log_scores,
        entropy=entropy,
        calibration_status=cal_status,
        calibration_version=calibration_version
        if cal_status == CalibrationStatus.CALIBRATED
        else None,
        temperature=temp_used,
    )


def score_factors_matrix(
    *,
    priors: list[float],
    observations: list[tuple[list[float], float]],
) -> list[float]:
    """Direct vectorized-style helper for exact fixture verification.

    Each observation is ``(factors_for_each_hypothesis, weight)``.
    """
    n = len(priors)
    if n == 0 or any(p <= 0.0 for p in priors):
        raise ValueError("priors must be non-empty and strictly positive.")
    scores = [math.log(p) for p in priors]
    for factors, weight in observations:
        if len(factors) != n:
            raise ValueError("Factor vector length must match priors length.")
        for i, f in enumerate(factors):
            if f <= 0.0:
                raise ValueError("Likelihood factor must be strictly positive.")
            scores[i] += weight * math.log(f)
    lse = _logsumexp(scores)
    return [math.exp(s - lse) for s in scores]


def build_default_priors(
    substantive_ids: list[UUID],
    unknown_id: UUID,
    *,
    unknown_prior: float = DEFAULT_UNKNOWN_PRIOR,
) -> dict[UUID, float]:
    """Allocate uniform priors across substantive states plus explicit UNKNOWN prior."""
    if not substantive_ids:
        return {unknown_id: 1.0}
    if not (0.0 < unknown_prior < 1.0):
        raise ValueError("unknown_prior must lie strictly in (0, 1).")
    per_sub = (1.0 - unknown_prior) / len(substantive_ids)
    priors = dict.fromkeys(substantive_ids, per_sub)
    priors[unknown_id] = unknown_prior
    return priors
