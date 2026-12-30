"""Four-axis distinctness scoring and bounded candidate selection (pure domain).

Preserves challenge weights (configurable starting hypotheses):
    D = 0.35 * d_cause + 0.15 * d_assume + 0.20 * d_evidence + 0.30 * d_predict
Default starting threshold: 0.40.

Invariants:
- Max 10 total proposals across initial + at most 1 regeneration.
- Max 5 active substantive states (incl. compound) + explicit UNKNOWN always retained.
- Both-empty atom sets have Jaccard distance 0.0 (never inflate diversity).
- Comparable predictions match on (signal, scope); non-overlapping pairs are marked
  unassessed (not automatically treated as different).
- Distinct causal mechanisms that are currently observationally equivalent are NOT merged;
  they are kept as EQUIVALENT_GROUP so a distinguishing test can separate them.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.contracts import (
    HypothesisRecord,
    HypothesisStatus,
    ObservablePrediction,
)

WEIGHT_CAUSE = 0.35
WEIGHT_ASSUME = 0.15
WEIGHT_EVIDENCE = 0.20
WEIGHT_PREDICT = 0.30
DEFAULT_DISTINCTNESS_THRESHOLD = 0.40
MAX_TOTAL_PROPOSALS = 10
MAX_SUBSTANTIVE_ACTIVE = 5


def _norm_atoms(values: tuple[str, ...]) -> frozenset[str]:
    return frozenset(v.strip().lower().replace(" ", "_") for v in values if v.strip())


def jaccard_distance(a: frozenset[str], b: frozenset[str]) -> float:
    """Jaccard distance on normalized atoms. Both empty -> 0.0."""
    if not a and not b:
        return 0.0
    union = a | b
    return 1.0 - (len(a & b) / len(union))


def prediction_distance(
    preds_a: tuple[ObservablePrediction, ...],
    preds_b: tuple[ObservablePrediction, ...],
) -> tuple[float | None, int]:
    """Compare predictions strictly on matching (signal, scope) pairs.

    Returns ``(distance_or_none, comparable_count)``.
    If zero comparable pairs exist, returns ``(None, 0)`` (unassessed).
    """
    map_a: dict[tuple[str, str], ObservablePrediction] = {
        (p.signal.strip().lower(), p.scope.strip().lower()): p for p in preds_a
    }
    map_b: dict[tuple[str, str], ObservablePrediction] = {
        (p.signal.strip().lower(), p.scope.strip().lower()): p for p in preds_b
    }
    common = sorted(set(map_a.keys()) & set(map_b.keys()))
    if not common:
        return None, 0

    diff_sum = 0.0
    for key in common:
        pa, pb = map_a[key], map_b[key]
        dir_a = pa.direction.strip().lower()
        dir_b = pb.direction.strip().lower()
        cmp_a = pa.comparator.strip().lower()
        cmp_b = pb.comparator.strip().lower()
        if dir_a != dir_b or cmp_a != cmp_b:
            diff_sum += 1.0
    return diff_sum / len(common), len(common)


@dataclass(frozen=True)
class DistinctnessResult:
    score: float
    d_cause: float
    d_assume: float
    d_evidence: float
    d_predict: float | None
    comparable_predictions: int
    prediction_unassessed: bool
    is_rewording: bool


def compute_distinctness(a: HypothesisRecord, b: HypothesisRecord) -> DistinctnessResult:
    """Compute weighted four-axis distinctness between two substantive hypotheses."""
    class_diff = 0.0 if a.causal_class == b.causal_class else 1.0
    comp_diff = 0.0 if a.component.strip().lower() == b.component.strip().lower() else 1.0
    mech_diff = jaccard_distance(_norm_atoms(a.mechanism_atoms), _norm_atoms(b.mechanism_atoms))
    # Cause axis blends class, component, and normalized mechanism atoms equally.
    d_cause = (class_diff + comp_diff + mech_diff) / 3.0

    d_assume = jaccard_distance(_norm_atoms(a.assumptions), _norm_atoms(b.assumptions))
    d_evidence = jaccard_distance(
        _norm_atoms(a.required_evidence), _norm_atoms(b.required_evidence)
    )
    d_pred, comparable_count = prediction_distance(a.predictions, b.predictions)

    if d_pred is None:
        # Unassessed prediction axis does NOT artificially inflate distinctness.
        score = WEIGHT_CAUSE * d_cause + WEIGHT_ASSUME * d_assume + WEIGHT_EVIDENCE * d_evidence
        unassessed = True
    else:
        score = (
            WEIGHT_CAUSE * d_cause
            + WEIGHT_ASSUME * d_assume
            + WEIGHT_EVIDENCE * d_evidence
            + WEIGHT_PREDICT * d_pred
        )
        unassessed = False

    is_rewording = (
        a.causal_class == b.causal_class
        and a.component.strip().lower() == b.component.strip().lower()
        and mech_diff <= 0.25
        and d_assume <= 0.25
    )
    return DistinctnessResult(
        score=round(score, 6),
        d_cause=round(d_cause, 6),
        d_assume=round(d_assume, 6),
        d_evidence=round(d_evidence, 6),
        d_predict=round(d_pred, 6) if d_pred is not None else None,
        comparable_predictions=comparable_count,
        prediction_unassessed=unassessed,
        is_rewording=is_rewording,
    )


@dataclass(frozen=True)
class DivergenceResult:
    active: tuple[HypothesisRecord, ...]
    rejected: tuple[HypothesisRecord, ...]
    unknown: HypothesisRecord
    total_proposed_count: int
    equivalence_pairs: tuple[tuple[str, str], ...]


def select_diverse_hypotheses(
    proposals: list[HypothesisRecord],
    *,
    unknown_hypothesis: HypothesisRecord,
    threshold: float = DEFAULT_DISTINCTNESS_THRESHOLD,
    max_substantive: int = MAX_SUBSTANTIVE_ACTIVE,
    max_proposals: int = MAX_TOTAL_PROPOSALS,
) -> DivergenceResult:
    """Filter bounded proposals into distinct substantive states + explicit UNKNOWN."""
    capped = proposals[:max_proposals]
    active: list[HypothesisRecord] = []
    rejected: list[HypothesisRecord] = []
    equiv_pairs: list[tuple[str, str]] = []

    for cand in capped:
        if cand.is_unknown:
            continue

        if not active:
            active.append(
                cand.model_copy(
                    update={"distinctness_score": 1.0, "status": HypothesisStatus.ACTIVE}
                )
            )
            continue

        comparisons = [compute_distinctness(cand, kept) for kept in active]
        min_cmp = min(comparisons, key=lambda c: c.score)
        nearest_idx = comparisons.index(min_cmp)
        nearest = active[nearest_idx]

        if min_cmp.is_rewording:
            rejected.append(
                cand.model_copy(
                    update={
                        "distinctness_score": min_cmp.score,
                        "status": HypothesisStatus.REJECTED,
                        "rejection_reason": (
                            f"Merged as rewording of '{nearest.mechanism}' "
                            f"(D={min_cmp.score:.3f}, d_cause={min_cmp.d_cause:.3f})."
                        ),
                    }
                )
            )
            continue

        if len(active) >= max_substantive:
            rejected.append(
                cand.model_copy(
                    update={
                        "distinctness_score": min_cmp.score,
                        "status": HypothesisStatus.REJECTED,
                        "rejection_reason": (
                            f"Substantive hypothesis cap ({max_substantive}) reached "
                            f"(nearest='{nearest.mechanism}', D={min_cmp.score:.3f})."
                        ),
                    }
                )
            )
            continue

        if min_cmp.score < threshold:
            # Genuinely different mechanism (not a rewording) but low current separation:
            # preserve as EQUIVALENT_GROUP so a distinguishing test is sought.
            equiv_pairs.append((str(nearest.id), str(cand.id)))
            active.append(
                cand.model_copy(
                    update={
                        "distinctness_score": min_cmp.score,
                        "status": HypothesisStatus.EQUIVALENT_GROUP,
                        "rejection_reason": (
                            f"Retained as observationally close to '{nearest.mechanism}' "
                            f"(D={min_cmp.score:.3f} < {threshold:.2f}); needs distinguishing test."
                        ),
                    }
                )
            )
            continue

        active.append(
            cand.model_copy(
                update={
                    "distinctness_score": min_cmp.score,
                    "status": HypothesisStatus.ACTIVE,
                }
            )
        )

    # UNKNOWN is always reserved even when substantive cap is full.
    unknown_final = unknown_hypothesis.model_copy(
        update={"is_unknown": True, "status": HypothesisStatus.ACTIVE}
    )
    return DivergenceResult(
        active=tuple(active),
        rejected=tuple(rejected),
        unknown=unknown_final,
        total_proposed_count=len(capped),
        equivalence_pairs=tuple(equiv_pairs),
    )
