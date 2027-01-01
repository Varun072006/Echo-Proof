"""P1 pure-domain tests: test-specific EPRR planner, compatible compound states,
soft-dependence detection, and out-of-domain flagging."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.domain.contracts import (
    CausalClass,
    EvidenceClaim,
    EvidencePolarity,
    EvidenceRecord,
    HypothesisRecord,
)
from app.domain.divergence.compound import (
    assess_out_of_domain,
    detect_soft_dependence_pairs,
    propose_compatible_compound,
)
from app.domain.planner.expected_value import estimate_test_values


def _hyp(cls: CausalClass, comp: str, mech: str) -> HypothesisRecord:
    return HypothesisRecord(
        id=uuid4(),
        revision=1,
        causal_class=cls,
        component=comp,
        mechanism=mech,
    )


def test_eprr_planner_produces_test_specific_discriminating_values() -> None:
    h_res = _hyp(CausalClass.RESOURCE, "checkout", "DB pool exhausted")
    h_dep = _hyp(CausalClass.DEPENDENCY, "payment", "Payment 5xx")
    h_unk = HypothesisRecord(
        id=uuid4(),
        revision=1,
        causal_class=CausalClass.UNKNOWN,
        component="unlisted",
        mechanism="Unknown",
        is_unknown=True,
    )
    probs = {h_res.id: 0.48, h_dep.id: 0.47, h_unk.id: 0.05}

    ests = estimate_test_values(
        hypotheses=[h_res, h_dep, h_unk],
        probabilities=probs,
        already_run_ids=set(),
        service="checkout",
        has_provenance_uncertainty=False,
    )
    by_id = {e.option.test_id: e for e in ests}
    assert "check_db_pool_usage" in by_id
    # Targeted DB pool check strongly separates RESOURCE vs DEPENDENCY -> higher EIG
    # than preparatory check_provenance_source (0 EIG).
    assert by_id["check_db_pool_usage"].expected_info_gain_nats > 0.1
    assert by_id["check_provenance_source"].expected_info_gain_nats == 0.0
    assert by_id["check_provenance_source"].option.is_preparatory is False
    # All non-preparatory tests do NOT share the exact same flat value!
    eprr_vals = {
        by_id[k].option.expected_risk_reduction
        for k in ("check_db_pool_usage", "check_service_error_rate", "check_recent_traces")
    }
    assert len(eprr_vals) >= 2


def test_compound_builder_enforces_cap_and_requires_mutual_support() -> None:
    h_dep = _hyp(CausalClass.DEPENDENCY, "payment", "Payment 5xx")
    h_res = _hyp(CausalClass.RESOURCE, "checkout", "DB pool full")
    h_net = _hyp(CausalClass.NETWORK, "gateway", "Ingress drop")
    h_code = _hyp(CausalClass.CODE_CONFIG, "checkout", "Slow deploy")
    h_ext = _hyp(CausalClass.EXTERNAL, "client", "Traffic spike")
    active = [h_dep, h_res, h_net, h_code, h_ext]

    claims = [
        EvidenceClaim(
            id=uuid4(),
            hypothesis_id=h_dep.id,
            evidence_id=uuid4(),
            polarity=EvidencePolarity.SUPPORT,
            observed_value_or_quote="5xx",
            likelihood_label="STRONG_SUPPORT",
            rationale="r",
            tagger_version="v1",
        ),
        EvidenceClaim(
            id=uuid4(),
            hypothesis_id=h_res.id,
            evidence_id=uuid4(),
            polarity=EvidencePolarity.SUPPORT,
            observed_value_or_quote="pool=15",
            likelihood_label="STRONG_SUPPORT",
            rationale="r",
            tagger_version="v1",
        ),
    ]
    updated, comp = propose_compatible_compound(
        active_substantive=active,
        claims=claims,
        revision=1,
        max_substantive=5,
    )
    assert comp is not None
    assert len(comp.compound_of_ids) == 2
    assert len(updated) == 5  # Displaced an unsupported single rather than exceeding cap!
    assert comp in updated

    # Zero support -> NO compound generated
    updated_none, comp_none = propose_compatible_compound(
        active_substantive=active, claims=[], revision=1, max_substantive=5
    )
    assert comp_none is None
    assert len(updated_none) == 5


def test_soft_dependence_detection_and_ood_assessment() -> None:
    base = datetime(2027, 1, 1, 12, 0, 0, tzinfo=UTC)
    ev1 = EvidenceRecord(
        id=uuid4(),
        workspace_id=uuid4(),
        incident_id=uuid4(),
        provider="prometheus",
        source_id="exporter-a",
        canonical_hash="h-1",
        observed_at=base,
        ingested_at=base,
        service_id="gateway",
        signal_type="metric:error_rate_5m",
        measurement_value=0.5,
        reliability=0.9,
        provenance_confidence=0.9,
    )
    ev2 = EvidenceRecord(
        id=uuid4(),
        workspace_id=uuid4(),
        incident_id=uuid4(),
        provider="prometheus",
        source_id="exporter-a",
        canonical_hash="h-2",
        observed_at=base + timedelta(seconds=15),
        ingested_at=base + timedelta(seconds=15),
        service_id="gateway",
        signal_type="metric:latency_p95_seconds_5m",
        measurement_value=1.2,
        reliability=0.9,
        provenance_confidence=0.9,
    )
    ev_far = EvidenceRecord(
        id=uuid4(),
        workspace_id=uuid4(),
        incident_id=uuid4(),
        provider="prometheus",
        source_id="exporter-a",
        canonical_hash="h-3",
        observed_at=base + timedelta(seconds=300),
        ingested_at=base + timedelta(seconds=300),
        service_id="gateway",
        signal_type="metric:service_up",
        measurement_value=1.0,
        reliability=0.9,
        provenance_confidence=0.9,
    )
    pairs = detect_soft_dependence_pairs([ev1, ev2, ev_far], window_seconds=60)
    assert len(pairs) == 1
    assert {pairs[0][0], pairs[0][1]} == {ev1.id, ev2.id}

    is_ood, reason = assess_out_of_domain(
        substantive_ids=[uuid4(), uuid4()],
        claims=[],
        non_missing_group_count=3,
    )
    assert is_ood is True
    assert reason == "NO_SUBSTANTIVE_SUPPORT_DESPITE_EVIDENCE"
