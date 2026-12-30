"""Phase 2 pure reasoning tests: worked echo fixture, permutation invariance,
DAG cycles, soft correlation, missing/neutral, divergence, gate, budgets, and LLM outage.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.adapters.llm import DegradedTemplateAdapter, GeminiAdapter
from app.config import Settings
from app.domain.belief.scorer import build_default_priors, score_beliefs, score_factors_matrix
from app.domain.contracts import (
    CalibrationStatus,
    CausalClass,
    DecisionOutcome,
    EvidenceClaim,
    EvidencePolarity,
    EvidenceRecord,
    GenerationMode,
    HypothesisRecord,
    HypothesisStatus,
    ObservablePrediction,
)
from app.domain.decision.gate import BudgetState, CandidateTestOption, evaluate_gate
from app.domain.divergence.distinctness import (
    compute_distinctness,
    select_diverse_hypotheses,
)
from app.domain.lineage.graph import (
    LineageCycleError,
    LineageEdge,
    build_lineage_groups,
    validate_dag,
)
from app.domain.planner.registry import get_test_definition


def _make_ev(
    *,
    ev_id: UUID | None = None,
    chash: str = "hash-1",
    signal: str = "metric:error_rate_5m",
    value: float = 0.5,
    observed_at: datetime | None = None,
    origin_id: UUID | None = None,
    derived_from: tuple[UUID, ...] = (),
    is_missing: bool = False,
) -> EvidenceRecord:
    ts = observed_at or datetime(2026, 12, 30, 12, 0, 0, tzinfo=UTC)
    return EvidenceRecord(
        id=ev_id or uuid4(),
        workspace_id=uuid4(),
        incident_id=uuid4(),
        provider="prometheus",
        source_id="prom-main",
        origin_observation_id=origin_id,
        canonical_hash=chash,
        observed_at=ts,
        ingested_at=ts,
        service_id="gateway",
        signal_type=signal,
        measurement_value=value,
        unit="ratio",
        reliability=0.9,
        provenance_confidence=0.9,
        derived_from_ids=derived_from,
        is_missing=is_missing,
    )


def test_deck_worked_echo_fixture_exact_math() -> None:
    """Deck fixture: priors [.225,.225,.225,.225,.1], factors [4,1.6,1.6,1,1]."""
    priors = [0.225, 0.225, 0.225, 0.225, 0.1]
    factors = [4.0, 1.6, 1.6, 1.0, 1.0]

    one = score_factors_matrix(priors=priors, observations=[(factors, 1.0)])
    naive_five = score_factors_matrix(priors=priors, observations=[(factors, 1.0)] * 5)

    assert math.isclose(one[0], 0.4627249357, abs_tol=1e-9)
    assert math.isclose(naive_five[0], 0.9785783425, abs_tol=1e-9)

    # Full lineage-aware pipeline with 5 exact echo copies -> ZERO drift!
    h_ids = [uuid4() for _ in range(5)]
    prior_map = dict(zip(h_ids, priors, strict=True))
    origin = _make_ev(chash="obs-origin")
    copies = [
        _make_ev(
            chash="obs-origin",
            observed_at=origin.observed_at + timedelta(seconds=i + 1),
            origin_id=origin.id,
        )
        for i in range(4)
    ]
    all_ev = [origin, *copies]
    labels = ["STRONG_SUPPORT", "WEAK_SUPPORT", "WEAK_SUPPORT", "NEUTRAL", "NEUTRAL"]
    claims = [
        EvidenceClaim(
            id=uuid4(),
            hypothesis_id=hid,
            evidence_id=ev.id,
            polarity=EvidencePolarity.SUPPORT if lbl != "NEUTRAL" else EvidencePolarity.NEUTRAL,
            observed_value_or_quote="0.5",
            likelihood_label=lbl,
            rationale="fixture",
            tagger_version="fixture",
        )
        for ev in all_ev
        for hid, lbl in zip(h_ids, labels, strict=True)
    ]

    groups, _ = build_lineage_groups(all_ev)
    assert len(groups) == 1
    assert groups[0].exact_copy_count == 4

    res = score_beliefs(priors=prior_map, groups=groups, claims=claims)
    assert math.isclose(res.probabilities[h_ids[0]], 0.4627249357, abs_tol=1e-9)
    assert abs(res.probabilities[h_ids[0]] - one[0]) < 1e-12  # zero exact-echo drift!


@given(perm=st.permutations([0, 1, 2, 3, 4]))
@settings(max_examples=40)
def test_arrival_permutation_invariance_including_copy_before_parent(perm: list[int]) -> None:
    """Order of arrival (even copies arriving before origin) must yield identical beliefs."""
    base_ts = datetime(2026, 12, 30, 12, 0, 0, tzinfo=UTC)
    origin = _make_ev(chash="dup-hash", observed_at=base_ts)
    echo1 = _make_ev(
        chash="dup-hash", observed_at=base_ts + timedelta(seconds=2), origin_id=origin.id
    )
    echo2 = _make_ev(
        chash="dup-hash", observed_at=base_ts + timedelta(seconds=4), derived_from=(origin.id,)
    )
    indep1 = _make_ev(
        chash="indep-hash-1",
        signal="metric:db_pool_in_use",
        observed_at=base_ts + timedelta(seconds=6),
    )
    indep2 = _make_ev(
        chash="indep-hash-2", signal="log", observed_at=base_ts + timedelta(seconds=8)
    )
    items = [origin, echo1, echo2, indep1, indep2]
    shuffled = [items[i] for i in perm]

    h1, h2, hu = uuid4(), uuid4(), uuid4()
    priors = build_default_priors([h1, h2], hu)
    claims = [
        EvidenceClaim(
            id=uuid4(),
            hypothesis_id=h1,
            evidence_id=origin.id,
            polarity=EvidencePolarity.SUPPORT,
            observed_value_or_quote="x",
            likelihood_label="STRONG_SUPPORT",
            rationale="r",
            tagger_version="v1",
        ),
        EvidenceClaim(
            id=uuid4(),
            hypothesis_id=h2,
            evidence_id=indep1.id,
            polarity=EvidencePolarity.SUPPORT,
            observed_value_or_quote="y",
            likelihood_label="WEAK_SUPPORT",
            rationale="r",
            tagger_version="v1",
        ),
    ]
    g_base, _ = build_lineage_groups(items)
    g_shuf, _ = build_lineage_groups(shuffled)
    p_base = score_beliefs(priors=priors, groups=g_base, claims=claims).probabilities
    p_shuf = score_beliefs(priors=priors, groups=g_shuf, claims=claims).probabilities
    for hid in priors:
        assert math.isclose(p_base[hid], p_shuf[hid], abs_tol=1e-12)


def test_soft_correlation_applied_once_after_exact_collapse_and_same_exporter_independent() -> None:
    # Two DISTINCT observations from same exporter (`prom-main`) stay separate!
    o1 = _make_ev(chash="diff-a", signal="metric:error_rate_5m", value=0.6)
    o1_copy = _make_ev(chash="diff-a", origin_id=o1.id)
    o2 = _make_ev(chash="diff-b", signal="metric:latency_p95_seconds_5m", value=1.8)
    groups, edges = build_lineage_groups(
        [o1, o1_copy, o2],
        soft_dependence_pairs=[(o1.id, o2.id, "shared_exporter_window")],
        soft_rho=0.5,
    )
    assert len(groups) == 2
    # Exact copy collapsed FIRST; n_soft=2 (NOT 3!), so weight = 1 / (1 + 0.5*(2-1)) = 2/3
    for g in groups:
        assert math.isclose(g.weight, 2.0 / 3.0, abs_tol=1e-9)
    assert any(e.edge_type == "PROBABLE_DEPENDENCE" for e in edges)


def test_lineage_cycle_detection_rejects_cycles() -> None:
    a, b = uuid4(), uuid4()
    with pytest.raises(LineageCycleError):
        validate_dag(
            {a, b},
            [
                LineageEdge(source_id=a, target_id=b, edge_type="DERIVED_FROM", rationale="1"),
                LineageEdge(source_id=b, target_id=a, edge_type="DERIVED_FROM", rationale="2"),
            ],
        )


def test_missing_and_neutral_equal_factor_do_not_change_ranking() -> None:
    h1, h2, hu = uuid4(), uuid4(), uuid4()
    priors = {h1: 0.5, h2: 0.4, hu: 0.1}
    ev_miss = _make_ev(chash="m1", is_missing=True)
    ev_eq = _make_ev(chash="e1")
    groups, _ = build_lineage_groups([ev_miss, ev_eq])
    claims = [
        EvidenceClaim(
            id=uuid4(),
            hypothesis_id=h1,
            evidence_id=ev_miss.id,
            polarity=EvidencePolarity.MISSING,
            observed_value_or_quote="missing",
            likelihood_label="STRONG_CONTRADICT",
            rationale="must be ignored",
            tagger_version="v1",
        ),
        *[
            EvidenceClaim(
                id=uuid4(),
                hypothesis_id=hid,
                evidence_id=ev_eq.id,
                polarity=EvidencePolarity.SUPPORT,
                observed_value_or_quote="eq",
                likelihood_label="WEAK_SUPPORT",
                rationale="same for all H",
                tagger_version="v1",
            )
            for hid in (h1, h2, hu)
        ],
    ]
    res = score_beliefs(priors=priors, groups=groups, claims=claims)
    for hid, p0 in priors.items():
        assert math.isclose(res.probabilities[hid], p0, abs_tol=1e-12)


def test_divergence_four_axis_rewording_and_unknown_cap() -> None:
    def _hyp(
        cls: CausalClass,
        comp: str,
        mech: str,
        atoms: tuple[str, ...],
        pred_dir: str = "up",
    ) -> HypothesisRecord:
        return HypothesisRecord(
            id=uuid4(),
            revision=1,
            causal_class=cls,
            component=comp,
            mechanism=mech,
            mechanism_atoms=atoms,
            assumptions=(),
            required_evidence=(),
            predictions=(
                ObservablePrediction(
                    signal="metric:error_rate_5m",
                    scope="gateway",
                    comparator=">",
                    direction=pred_dir,
                    window_seconds=300,
                ),
            ),
        )

    h_a = _hyp(CausalClass.DEPENDENCY, "payment", "Payment 5xx errors", ("payment_5xx", "timeout"))
    h_reword = _hyp(
        CausalClass.DEPENDENCY, "payment", "Payment returning HTTP 5xx", ("payment_5xx", "timeout")
    )
    assert compute_distinctness(h_a, h_reword).is_rewording is True

    # Both empty assumptions/evidence -> 0 distance, unassessed prediction does not inflate
    h_empty1 = HypothesisRecord(
        id=uuid4(),
        revision=1,
        causal_class=CausalClass.RESOURCE,
        component="checkout",
        mechanism="Pool full",
        mechanism_atoms=("pool_full",),
    )
    h_empty2 = HypothesisRecord(
        id=uuid4(),
        revision=1,
        causal_class=CausalClass.RESOURCE,
        component="checkout",
        mechanism="CPU high",
        mechanism_atoms=("cpu_high",),
    )
    d_un = compute_distinctness(h_empty1, h_empty2)
    assert d_un.d_assume == 0.0
    assert d_un.d_evidence == 0.0
    assert d_un.prediction_unassessed is True

    # Cap of 5 substantive + UNKNOWN always preserved
    many = [
        _hyp(
            CausalClass.RESOURCE,
            f"svc-{i}",
            f"Mech {i}",
            (f"atom_{i}",),
            "up" if i % 2 == 0 else "down",
        )
        for i in range(8)
    ]
    many.insert(1, h_reword)
    unknown = HypothesisRecord(
        id=uuid4(),
        revision=1,
        causal_class=CausalClass.UNKNOWN,
        component="unlisted",
        mechanism="Unknown",
        is_unknown=True,
    )
    div = select_diverse_hypotheses([h_a, *many], unknown_hypothesis=unknown)
    assert len(div.active) == 5
    assert div.unknown.is_unknown is True
    assert any(
        r.status == HypothesisStatus.REJECTED and "rewording" in (r.rejection_reason or "")
        for r in div.rejected
    )


def test_decision_gate_tie_compound_unknown_budget_and_uncalibrated() -> None:
    h1, h2, h_joint, hu = uuid4(), uuid4(), uuid4(), uuid4()
    budget = BudgetState()

    # Tie NEVER SELECT
    tie = evaluate_gate(
        probabilities={h1: 0.45, h2: 0.45, hu: 0.10},
        unknown_id=hu,
        compound_ids=set(),
        evidence_coverage=1.0,
        independent_evidence_count=5,
        has_critical_contradiction=False,
        is_out_of_domain=False,
        calibration_status=CalibrationStatus.CALIBRATED,
        budget=budget,
        candidate_tests=[],
    )
    assert tie.outcome == DecisionOutcome.ABSTAIN
    assert "TIE_NO_SELECT" in tie.reason_codes

    # Uncalibrated blocks SELECT
    uncal = evaluate_gate(
        probabilities={h1: 0.92, h2: 0.05, hu: 0.03},
        unknown_id=hu,
        compound_ids=set(),
        evidence_coverage=1.0,
        independent_evidence_count=5,
        has_critical_contradiction=False,
        is_out_of_domain=False,
        calibration_status=CalibrationStatus.UNCALIBRATED,
        budget=budget,
        candidate_tests=[],
    )
    assert uncal.outcome == DecisionOutcome.ABSTAIN
    assert "UNCALIBRATED_BELIEF" in uncal.reason_codes

    # Explicit compound state >= 0.85 -> SYNTHESIZE
    syn = evaluate_gate(
        probabilities={h_joint: 0.88, h1: 0.06, h2: 0.04, hu: 0.02},
        unknown_id=hu,
        compound_ids={h_joint},
        evidence_coverage=0.9,
        independent_evidence_count=4,
        has_critical_contradiction=False,
        is_out_of_domain=False,
        calibration_status=CalibrationStatus.CALIBRATED,
        budget=budget,
        candidate_tests=[],
    )
    assert syn.outcome == DecisionOutcome.SYNTHESIZE
    assert syn.selected_ids == (h_joint,)

    # UNKNOWN leading + feasible test -> TEST; exhausted budget -> ABSTAIN
    t_opt = CandidateTestOption(
        test_id="check_recent_traces", cost_units=1.0, expected_risk_reduction=2.5
    )
    unk_test = evaluate_gate(
        probabilities={hu: 0.55, h1: 0.30, h2: 0.15},
        unknown_id=hu,
        compound_ids=set(),
        evidence_coverage=0.4,
        independent_evidence_count=1,
        has_critical_contradiction=False,
        is_out_of_domain=False,
        calibration_status=CalibrationStatus.CALIBRATED,
        budget=budget,
        candidate_tests=[t_opt],
    )
    assert unk_test.outcome == DecisionOutcome.TEST
    assert unk_test.recommended_test_id == "check_recent_traces"

    exhausted = BudgetState(tests_used=6, max_tests=6)
    unk_abs = evaluate_gate(
        probabilities={hu: 0.55, h1: 0.30, h2: 0.15},
        unknown_id=hu,
        compound_ids=set(),
        evidence_coverage=0.4,
        independent_evidence_count=1,
        has_critical_contradiction=False,
        is_out_of_domain=False,
        calibration_status=CalibrationStatus.CALIBRATED,
        budget=exhausted,
        candidate_tests=[t_opt],
    )
    assert unk_abs.outcome == DecisionOutcome.ABSTAIN
    assert "BUDGET_EXHAUSTED" in unk_abs.reason_codes

    # Atomic reserve rejects overspend
    with pytest.raises(ValueError, match="exhausted"):
        BudgetState(cost_used=9.5, max_cost_units=10.0).reserve_test(1.0)


def test_llm_outage_falls_back_to_degraded_and_registry_rejects_arbitrary_actions() -> None:
    from cryptography.fernet import Fernet

    s = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="test",
        database_url="postgresql+psycopg://u:p@127.0.0.1:15432/t",  # type: ignore[arg-type]
        session_pepper="a" * 64,  # type: ignore[arg-type]
        csrf_secret="b" * 64,  # type: ignore[arg-type]
        encryption_keys=f"v1:{Fernet.generate_key().decode()}",  # type: ignore[arg-type]
        encryption_active_key_id="v1",
        llm_provider="gemini",
        llm_allow_external_egress=True,
        gemini_api_key="",  # type: ignore[arg-type]
    )
    adapter = GeminiAdapter(s)
    batch = adapter.generate_hypotheses(
        incident_title="Gateway 5xx", service="gateway", evidence=[]
    )
    assert batch.generation_mode == GenerationMode.DEGRADED_TEMPLATE
    assert len(batch.proposals) == 5

    # Degraded template claim tagger cites ONLY real evidence IDs
    ev = _make_ev(chash="real-1", signal="metric:db_pool_in_use", value=2.0)
    claims_batch = DegradedTemplateAdapter().label_evidence_claims(
        hypotheses=batch.proposals + [batch.unknown],
        evidence=[ev],
    )
    assert all(c.evidence_id == ev.id for c in claims_batch.claims)

    with pytest.raises(ValueError, match="allowlisted"):
        get_test_definition("rm -rf /")
