"""Transactional reasoning orchestration: divergence -> lineage -> beliefs -> gate."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.adapters.llm import get_llm_adapter
from app.adapters.monitoring import (
    CollectedObservation,
    JaegerAdapter,
    LokiAdapter,
    PrometheusAdapter,
)
from app.adapters.ssrf import SafeHTTPClient
from app.config import Settings
from app.db.models import (
    AuditEvent,
    BeliefSnapshot,
    Evidence,
    Hypothesis,
    HypothesisRevision,
    Incident,
    Integration,
    InvestigationRun,
    TestRun,
)
from app.db.models import EvidenceClaim as EvidenceClaimORM
from app.db.models import EvidenceEdge as EvidenceEdgeORM
from app.domain.belief.scorer import build_default_priors, score_beliefs
from app.domain.contracts import (
    EvidenceClaim,
    EvidencePolarity,
    EvidenceRecord,
    GenerationMode,
    HypothesisRecord,
    HypothesisStatus,
    IntegrationType,
)
from app.domain.decision.gate import (
    BudgetState,
    evaluate_gate,
)
from app.domain.divergence.compound import (
    assess_out_of_domain,
    detect_soft_dependence_pairs,
    propose_compatible_compound,
)
from app.domain.divergence.distinctness import select_diverse_hypotheses
from app.domain.lineage.graph import build_lineage_groups
from app.domain.planner.expected_value import estimate_test_values
from app.domain.planner.registry import get_test_definition
from app.services.evidence_collector import append_run_event

SCORER_VERSION = "lineage-logodds-v1.1"
POLICY_VERSION = "eprr-gate-v1.1"
DEFAULT_SOFT_RHO = 0.25


def _load_derived_from_map(
    db: Session,
    workspace_id: UUID,
    evidence_ids: list[UUID],
) -> dict[UUID, tuple[UUID, ...]]:
    """Round-trip persisted DERIVED_FROM / EXACT_COPY edges back into domain records."""
    if not evidence_ids:
        return {}
    rows = (
        db.execute(
            select(EvidenceEdgeORM).where(
                EvidenceEdgeORM.workspace_id == workspace_id,
                EvidenceEdgeORM.target_evidence_id.in_(evidence_ids),
                EvidenceEdgeORM.edge_type.in_(["DERIVED_FROM", "EXACT_COPY"]),
            )
        )
        .scalars()
        .all()
    )
    grouped: dict[UUID, list[UUID]] = {}
    for edge in rows:
        grouped.setdefault(edge.target_evidence_id, []).append(edge.source_evidence_id)
    return {k: tuple(sorted(set(v), key=str)) for k, v in grouped.items()}


def _orm_to_evidence_record(
    row: Evidence,
    derived_from_ids: tuple[UUID, ...] = (),
) -> EvidenceRecord:
    return EvidenceRecord(
        id=row.id,
        workspace_id=row.workspace_id,
        incident_id=row.incident_id,
        provider=row.provider,
        integration_id=row.integration_id,
        source_id=row.source_id,
        origin_observation_id=row.origin_observation_id,
        canonical_hash=row.canonical_hash,
        observed_at=row.observed_at.astimezone(UTC)
        if row.observed_at.tzinfo
        else row.observed_at.replace(tzinfo=UTC),
        ingested_at=row.ingested_at.astimezone(UTC)
        if row.ingested_at.tzinfo
        else row.ingested_at.replace(tzinfo=UTC),
        window_start=row.window_start.astimezone(UTC) if row.window_start else None,
        window_end=row.window_end.astimezone(UTC) if row.window_end else None,
        service_id=row.service_id,
        trace_id=row.trace_id,
        span_id=row.span_id,
        rule_id=None,
        signal_type=row.signal_type,
        measurement_value=row.measurement_value,
        unit=row.unit,
        redacted_snippet=row.redacted_snippet,
        query_ref=row.query_ref,
        derived_from_ids=derived_from_ids,
        reliability=row.reliability,
        provenance_confidence=row.provenance_confidence,
        provenance_reason=row.provenance_reason,
        is_missing=row.is_missing,
        is_stale=row.is_stale,
    )


def _budget_from_json(raw: dict[str, object]) -> BudgetState:
    return BudgetState(
        max_substantive_hypotheses=int(str(raw.get("max_substantive_hypotheses", 5))),
        max_proposals=int(str(raw.get("max_proposals", 10))),
        max_regenerations=int(str(raw.get("max_regenerations", 1))),
        max_tests=int(str(raw.get("max_tests", 6))),
        max_llm_calls=int(str(raw.get("max_llm_calls", 12))),
        max_step_seconds=int(str(raw.get("max_step_seconds", 60))),
        max_wall_clock_seconds=int(str(raw.get("max_wall_clock_seconds", 600))),
        max_cost_units=float(str(raw.get("max_cost_units", 10.0))),
        proposals_used=int(str(raw.get("proposals_used", 0))),
        regenerations_used=int(str(raw.get("regenerations_used", 0))),
        tests_used=int(str(raw.get("tests_used", 0))),
        llm_calls_used=int(str(raw.get("llm_calls_used", 0))),
        cost_used=float(str(raw.get("cost_used", 0.0))),
    )


def _budget_to_json(b: BudgetState) -> dict[str, object]:
    return {
        "max_substantive_hypotheses": b.max_substantive_hypotheses,
        "max_proposals": b.max_proposals,
        "max_regenerations": b.max_regenerations,
        "max_tests": b.max_tests,
        "max_llm_calls": b.max_llm_calls,
        "max_step_seconds": b.max_step_seconds,
        "max_wall_clock_seconds": b.max_wall_clock_seconds,
        "max_cost_units": b.max_cost_units,
        "proposals_used": b.proposals_used,
        "regenerations_used": b.regenerations_used,
        "tests_used": b.tests_used,
        "llm_calls_used": b.llm_calls_used,
        "cost_used": b.cost_used,
    }


def _persist_test_observations(
    db: Session,
    *,
    workspace_id: UUID,
    incident_id: UUID,
    integration_id: UUID,
    test_id: str,
    observations: list[CollectedObservation],
) -> tuple[int, int]:
    """Persist read-only test observations as redacted Evidence rows with canonical dedup."""
    if not observations:
        return 0, 0
    now = datetime.now(UTC)
    existing_hashes = set(
        db.execute(
            select(Evidence.canonical_hash).where(
                Evidence.workspace_id == workspace_id,
                Evidence.incident_id == incident_id,
            )
        )
        .scalars()
        .all()
    )
    added = 0
    skipped = 0
    for obs in observations:
        chash = obs.canonical_hash
        if chash in existing_hashes:
            skipped += 1
            continue
        existing_hashes.add(chash)
        db.add(
            Evidence(
                workspace_id=workspace_id,
                incident_id=incident_id,
                integration_id=integration_id,
                provider=obs.provider,
                source_id=obs.source_id,
                origin_observation_id=None,
                canonical_hash=chash,
                signal_type=obs.signal_type,
                service_id=obs.service_id,
                trace_id=obs.trace_id,
                span_id=obs.span_id,
                measurement_value=obs.measurement_value,
                unit=obs.unit,
                redacted_snippet=obs.redacted_snippet,
                query_ref=obs.query_ref,
                reliability=obs.reliability,
                provenance_confidence=obs.provenance_confidence,
                provenance_reason=f"Allowlisted test '{test_id}': {obs.provenance_reason}",
                is_missing=obs.is_missing,
                is_stale=obs.is_stale,
                observed_at=obs.observed_at,
                ingested_at=now,
                window_start=obs.window_start,
                window_end=obs.window_end,
            )
        )
        added += 1
    db.flush()
    return added, skipped


def run_reasoning_for_investigation(
    db: Session,
    *,
    workspace_id: UUID,
    run_id: UUID,
    settings: Settings,
    soft_rho: float | None = None,
    rescore_only: bool = False,
) -> dict[str, object]:
    """Execute bounded divergence -> lineage -> scoring -> gate pipeline and persist atomically."""
    run = db.execute(
        select(InvestigationRun)
        .where(InvestigationRun.id == run_id, InvestigationRun.workspace_id == workspace_id)
        .with_for_update()
    ).scalar_one_or_none()
    if run is None:
        raise ValueError("Investigation run not found.")

    incident = db.execute(
        select(Incident).where(
            Incident.id == run.incident_id, Incident.workspace_id == workspace_id
        )
    ).scalar_one()
    service = incident.primary_service or "gateway"
    budget = _budget_from_json(run.budget_state)
    now = datetime.now(UTC)
    started_at = (
        run.started_at.astimezone(UTC)
        if run.started_at.tzinfo
        else run.started_at.replace(tzinfo=UTC)
    )
    elapsed_seconds = (now - started_at).total_seconds()
    budget_blockers: list[str] = []
    if elapsed_seconds > budget.max_wall_clock_seconds:
        budget_blockers.append("WALL_CLOCK_BUDGET_EXHAUSTED")

    ev_rows = (
        db.execute(
            select(Evidence)
            .where(Evidence.workspace_id == workspace_id, Evidence.incident_id == incident.id)
            .order_by(Evidence.observed_at.asc(), Evidence.id.asc())
        )
        .scalars()
        .all()
    )
    derived_map = _load_derived_from_map(db, workspace_id, [r.id for r in ev_rows])
    ev_records = [
        _orm_to_evidence_record(r, derived_from_ids=derived_map.get(r.id, ()))
        for r in ev_rows
    ]

    latest_rev = db.execute(
        select(HypothesisRevision)
        .where(HypothesisRevision.workspace_id == workspace_id, HypothesisRevision.run_id == run.id)
        .order_by(HypothesisRevision.revision.desc())
        .limit(1)
    ).scalar_one_or_none()

    # Decide whether to generate new proposals or re-score existing active hypotheses.
    adapter = get_llm_adapter(settings)
    should_rescore_existing = rescore_only and latest_rev is not None
    if not should_rescore_existing and latest_rev is not None:
        if budget.regenerations_used >= budget.max_regenerations:
            should_rescore_existing = True
            budget_blockers.append("REGENERATION_BUDGET_EXHAUSTED")
        elif budget.proposals_used >= budget.max_proposals:
            should_rescore_existing = True
            budget_blockers.append("PROPOSAL_BUDGET_EXHAUSTED")
        elif budget.llm_calls_used >= budget.max_llm_calls:
            should_rescore_existing = True
            budget_blockers.append("LLM_CALL_BUDGET_EXHAUSTED")

    if budget_blockers and "WALL_CLOCK_BUDGET_EXHAUSTED" in budget_blockers:
        run.status = "DECIDED_ABSTAIN"
        append_run_event(
            db,
            run=run,
            outcome="ABSTAIN",
            payload={
                "reason_codes": budget_blockers,
                "selected_hypothesis_ids": [],
                "recommended_test_id": None,
                "top_probability": 0.0,
                "margin": 0.0,
                "generation_mode": run.generation_mode,
                "policy_version": POLICY_VERSION,
                "scorer_version": SCORER_VERSION,
                "revision": run.revision,
            },
        )
        db.flush()
        return {
            "run_id": str(run.id),
            "revision": run.revision,
            "outcome": "ABSTAIN",
            "reason_codes": budget_blockers,
            "recommended_test_id": None,
            "generation_mode": run.generation_mode,
        }

    fallback_reason: str | None = None
    if should_rescore_existing and latest_rev is not None:
        rev_row = latest_rev
        rev_num = latest_rev.revision
        hyp_rows = (
            db.execute(
                select(Hypothesis).where(
                    Hypothesis.workspace_id == workspace_id,
                    Hypothesis.revision_id == latest_rev.id,
                )
            )
            .scalars()
            .all()
        )
        all_records = [HypothesisRecord.model_validate(h.record_json) for h in hyp_rows]
        active_substantive = [
            h for h in all_records if not h.is_unknown and h.status != HypothesisStatus.REJECTED
        ]
        unknown_hyp = next(h for h in all_records if h.is_unknown)
        rejected_hyps = [h for h in all_records if h.status == HypothesisStatus.REJECTED]
        all_active = active_substantive + [unknown_hyp]
        generation_mode = GenerationMode(
            run.generation_mode
            if run.generation_mode in {m.value for m in GenerationMode}
            else GenerationMode.DEGRADED_TEMPLATE.value
        )
    else:
        rev_num = run.revision if latest_rev is None else latest_rev.revision + 1
        run.revision = rev_num
        proposal_batch = adapter.generate_hypotheses(
            incident_title=incident.title,
            service=service,
            evidence=ev_records,
            revision=rev_num,
        )
        generation_mode = proposal_batch.generation_mode
        fallback_reason = proposal_batch.fallback_reason
        run.generation_mode = generation_mode.value

        # Atomically account proposal, regeneration, and LLM call budgets.
        remaining_proposals = max(0, budget.max_proposals - budget.proposals_used)
        bounded_proposals = list(proposal_batch.proposals[:remaining_proposals])
        if not bounded_proposals:
            bounded_proposals = list(proposal_batch.proposals[:budget.max_proposals])
        new_proposals_used = min(
            budget.max_proposals, budget.proposals_used + len(bounded_proposals)
        )
        new_regen_used = (
            budget.regenerations_used
            if latest_rev is None
            else min(budget.max_regenerations, budget.regenerations_used + 1)
        )
        new_llm_used = (
            min(budget.max_llm_calls, budget.llm_calls_used + 1)
            if generation_mode == GenerationMode.LLM
            else budget.llm_calls_used
        )
        budget = BudgetState(
            max_substantive_hypotheses=budget.max_substantive_hypotheses,
            max_proposals=budget.max_proposals,
            max_regenerations=budget.max_regenerations,
            max_tests=budget.max_tests,
            max_llm_calls=budget.max_llm_calls,
            max_step_seconds=budget.max_step_seconds,
            max_wall_clock_seconds=budget.max_wall_clock_seconds,
            max_cost_units=budget.max_cost_units,
            proposals_used=new_proposals_used,
            regenerations_used=new_regen_used,
            tests_used=budget.tests_used,
            llm_calls_used=new_llm_used,
            cost_used=budget.cost_used,
        )
        run.budget_state = _budget_to_json(budget)

        divergence = select_diverse_hypotheses(
            bounded_proposals,
            unknown_hypothesis=proposal_batch.unknown,
        )
        active_substantive = list(divergence.active)
        rejected_hyps = list(divergence.rejected)
        unknown_hyp = divergence.unknown
        all_active = active_substantive + [unknown_hyp]

        rev_row = HypothesisRevision(
            id=uuid4(),
            workspace_id=workspace_id,
            run_id=run.id,
            revision=rev_num,
            reason=f"phase2_reasoning:{generation_mode.value}",
            created_at=now,
        )
        db.add(rev_row)
        db.flush()

        for hyp in active_substantive + rejected_hyps + [unknown_hyp]:
            db.add(
                Hypothesis(
                    id=hyp.id,
                    workspace_id=workspace_id,
                    revision_id=rev_row.id,
                    causal_class=hyp.causal_class.value,
                    component=hyp.component,
                    mechanism=hyp.mechanism,
                    status=hyp.status.value,
                    is_unknown=hyp.is_unknown,
                    distinctness_score=hyp.distinctness_score,
                    rejection_reason=hyp.rejection_reason,
                    record_json=hyp.model_dump(mode="json"),
                )
            )
        db.flush()

    # Build acyclic lineage DAG, detect soft-dependence pairs, and collapse exact echoes.
    soft_pairs = detect_soft_dependence_pairs(ev_records)
    effective_rho = DEFAULT_SOFT_RHO if soft_rho is None else soft_rho
    groups, edges = build_lineage_groups(
        ev_records,
        soft_dependence_pairs=soft_pairs,
        soft_rho=effective_rho,
    )
    for edge in edges:
        exists_edge = db.execute(
            select(EvidenceEdgeORM.id).where(
                EvidenceEdgeORM.workspace_id == workspace_id,
                EvidenceEdgeORM.source_evidence_id == edge.source_id,
                EvidenceEdgeORM.target_evidence_id == edge.target_id,
                EvidenceEdgeORM.edge_type == edge.edge_type,
            )
        ).scalar_one_or_none()
        if exists_edge is None:
            db.add(
                EvidenceEdgeORM(
                    workspace_id=workspace_id,
                    source_evidence_id=edge.source_id,
                    target_evidence_id=edge.target_id,
                    edge_type=edge.edge_type,
                    rationale=edge.rationale,
                )
            )
    db.flush()

    # Label evidence claims citing ONLY real persisted evidence IDs (deduplicated per H+E).
    existing_claim_pairs: set[tuple[UUID, UUID | None]] = {
        (row[0], row[1])
        for row in db.execute(
            select(EvidenceClaimORM.hypothesis_id, EvidenceClaimORM.evidence_id).where(
                EvidenceClaimORM.workspace_id == workspace_id,
                EvidenceClaimORM.hypothesis_id.in_([h.id for h in all_active]),
            )
        ).all()
    }
    claim_batch = adapter.label_evidence_claims(hypotheses=all_active, evidence=ev_records)
    all_claims = list(claim_batch.claims)

    # Explicit compound state synthesis (when two distinct substantive causes both have support).
    if not should_rescore_existing:
        updated_active, compound_hyp = propose_compatible_compound(
            active_substantive=active_substantive,
            claims=all_claims,
            revision=rev_num,
            max_substantive=budget.max_substantive_hypotheses,
        )
        if compound_hyp is not None:
            active_substantive = updated_active
            all_active = active_substantive + [unknown_hyp]
            db.add(
                Hypothesis(
                    id=compound_hyp.id,
                    workspace_id=workspace_id,
                    revision_id=rev_row.id,
                    causal_class=compound_hyp.causal_class.value,
                    component=compound_hyp.component,
                    mechanism=compound_hyp.mechanism,
                    status=compound_hyp.status.value,
                    is_unknown=False,
                    distinctness_score=None,
                    rejection_reason=None,
                    record_json=compound_hyp.model_dump(mode="json"),
                )
            )
            db.flush()
            comp_claims = adapter.label_evidence_claims(
                hypotheses=[compound_hyp], evidence=ev_records
            )
            all_claims.extend(comp_claims.claims)

    for c in all_claims:
        if (c.hypothesis_id, c.evidence_id) in existing_claim_pairs:
            continue
        existing_claim_pairs.add((c.hypothesis_id, c.evidence_id))
        db.add(
            EvidenceClaimORM(
                id=c.id,
                workspace_id=workspace_id,
                hypothesis_id=c.hypothesis_id,
                evidence_id=c.evidence_id,
                polarity=c.polarity.value,
                observed_value_or_quote=c.observed_value_or_quote,
                likelihood_label=c.likelihood_label,
                rationale=c.rationale,
                tagger_version=c.tagger_version,
            )
        )
    db.flush()

    # Deterministic belief scoring (explicitly UNCALIBRATED until validated calibration exists)
    priors = build_default_priors(
        [h.id for h in active_substantive],
        unknown_hyp.id,
    )
    belief = score_beliefs(
        priors=priors,
        groups=groups,
        claims=all_claims,
    )

    non_missing_groups = [
        g for g in groups if not any(e.id == g.canonical_id and e.is_missing for e in ev_records)
    ]
    coverage = min(1.0, len(non_missing_groups) / 5.0) if ev_records else 0.0
    ranked_top = max(belief.probabilities.items(), key=lambda kv: kv[1])[0]
    has_crit_contra = any(
        c.hypothesis_id == ranked_top and c.likelihood_label == "STRONG_CONTRADICT"
        for c in all_claims
    )
    is_ood, ood_reason = assess_out_of_domain(
        substantive_ids=[h.id for h in active_substantive],
        claims=all_claims,
        non_missing_group_count=len(non_missing_groups),
    )

    already_tests = set(
        db.execute(
            select(TestRun.test_id).where(
                TestRun.workspace_id == workspace_id,
                TestRun.run_id == run.id,
                TestRun.status.in_(["COMPLETED", "RESERVED", "NO_DATA"]),
            )
        )
        .scalars()
        .all()
    )
    has_prov_uncertainty = any(g.exact_copy_count > 0 or g.soft_group_id for g in groups)
    test_estimates = estimate_test_values(
        hypotheses=all_active,
        probabilities=belief.probabilities,
        already_run_ids=already_tests,
        service=service,
        has_provenance_uncertainty=has_prov_uncertainty,
    )
    gate = evaluate_gate(
        probabilities=belief.probabilities,
        unknown_id=unknown_hyp.id,
        compound_ids={h.id for h in active_substantive if len(h.compound_of_ids) >= 2},
        evidence_coverage=coverage,
        independent_evidence_count=len(non_missing_groups),
        has_critical_contradiction=has_crit_contra,
        is_out_of_domain=is_ood,
        calibration_status=belief.calibration_status,
        budget=budget,
        candidate_tests=[est.option for est in test_estimates],
    )

    prob_map_str = {str(k): round(v, 8) for k, v in belief.probabilities.items()}
    raw_map_str = {str(k): round(v, 8) for k, v in belief.raw_probabilities.items()}
    seq = run.next_sequence
    db.add(
        BeliefSnapshot(
            workspace_id=workspace_id,
            run_id=run.id,
            sequence=seq,
            calibration_status=belief.calibration_status.value,
            calibration_version=belief.calibration_version,
            probabilities_json={
                "probabilities": prob_map_str,
                "raw_probabilities": raw_map_str,
                "entropy": round(belief.entropy, 6),
                "independent_groups": len(groups),
                "exact_echoes_collapsed": sum(g.exact_copy_count for g in groups),
                "soft_dependence_pairs": len(soft_pairs),
                "soft_rho": effective_rho,
            },
            scorer_version=SCORER_VERSION,
            created_at=now,
        )
    )

    run.status = f"DECIDED_{gate.outcome.value}"
    extra_codes = [ood_reason] if ood_reason else []
    all_reason_codes = list(dict.fromkeys(list(gate.reason_codes) + budget_blockers + extra_codes))
    append_run_event(
        db,
        run=run,
        outcome=gate.outcome.value,
        payload={
            "reason_codes": all_reason_codes,
            "selected_hypothesis_ids": [str(u) for u in gate.selected_ids],
            "recommended_test_id": gate.recommended_test_id,
            "top_probability": round(gate.top_probability, 6),
            "margin": round(gate.margin, 6),
            "evidence_coverage": round(coverage, 4),
            "calibration_status": belief.calibration_status.value,
            "generation_mode": generation_mode.value,
            "fallback_reason": fallback_reason,
            "rescore_only": should_rescore_existing,
            "is_out_of_domain": is_ood,
            "planner_mode": "expected_posterior_risk_v1",
            "test_value_estimates": {
                est.option.test_id: {
                    "eprr": est.option.expected_risk_reduction,
                    "eig_nats": est.expected_info_gain_nats,
                    "net_value": est.net_value,
                    "cost": est.option.cost_units,
                }
                for est in test_estimates
            },
            "policy_version": POLICY_VERSION,
            "scorer_version": SCORER_VERSION,
            "revision": rev_num,
        },
    )
    db.flush()
    return {
        "run_id": str(run.id),
        "revision": rev_num,
        "outcome": gate.outcome.value,
        "reason_codes": all_reason_codes,
        "recommended_test_id": gate.recommended_test_id,
        "top_probability": round(gate.top_probability, 6),
        "margin": round(gate.margin, 6),
        "calibration_status": belief.calibration_status.value,
        "generation_mode": generation_mode.value,
        "rescore_only": should_rescore_existing,
        "active_hypotheses": len(all_active),
        "rejected_hypotheses": len(rejected_hyps),
        "lineage_groups": len(groups),
    }


def replay_what_if(
    db: Session,
    *,
    workspace_id: UUID,
    run_id: UUID,
    exclude_evidence_ids: set[UUID],
    soft_rho: float = 0.0,
) -> dict[str, object]:
    """Read-only deterministic replay excluding selected evidence IDs (no mutation)."""
    run = db.execute(
        select(InvestigationRun).where(
            InvestigationRun.id == run_id,
            InvestigationRun.workspace_id == workspace_id,
        )
    ).scalar_one_or_none()
    if run is None:
        raise ValueError("Investigation run not found.")

    latest_rev = db.execute(
        select(HypothesisRevision)
        .where(HypothesisRevision.workspace_id == workspace_id, HypothesisRevision.run_id == run.id)
        .order_by(HypothesisRevision.revision.desc())
        .limit(1)
    ).scalar_one_or_none()
    if latest_rev is None:
        raise ValueError("No hypothesis revision found for replay.")

    hyps = (
        db.execute(
            select(Hypothesis).where(
                Hypothesis.workspace_id == workspace_id,
                Hypothesis.revision_id == latest_rev.id,
                Hypothesis.status != HypothesisStatus.REJECTED.value,
            )
        )
        .scalars()
        .all()
    )
    sub_ids = [h.id for h in hyps if not h.is_unknown]
    unk_id = next((h.id for h in hyps if h.is_unknown), None)
    if unk_id is None:
        raise ValueError("Missing UNKNOWN hypothesis in revision.")

    ev_rows = (
        db.execute(
            select(Evidence).where(
                Evidence.workspace_id == workspace_id,
                Evidence.incident_id == run.incident_id,
            )
        )
        .scalars()
        .all()
    )
    derived_map = _load_derived_from_map(db, workspace_id, [r.id for r in ev_rows])
    kept_ev = [
        _orm_to_evidence_record(r, derived_from_ids=derived_map.get(r.id, ()))
        for r in ev_rows
        if r.id not in exclude_evidence_ids
    ]
    groups, _ = build_lineage_groups(kept_ev, soft_rho=soft_rho)

    claim_rows = (
        db.execute(
            select(EvidenceClaimORM).where(
                EvidenceClaimORM.workspace_id == workspace_id,
                EvidenceClaimORM.hypothesis_id.in_([h.id for h in hyps]),
            )
        )
        .scalars()
        .all()
    )
    claims = [
        EvidenceClaim(
            id=c.id,
            hypothesis_id=c.hypothesis_id,
            evidence_id=c.evidence_id,
            polarity=EvidencePolarity(c.polarity),
            observed_value_or_quote=c.observed_value_or_quote,
            likelihood_label=c.likelihood_label,
            rationale=c.rationale,
            tagger_version=c.tagger_version,
        )
        for c in claim_rows
        if c.evidence_id is None or c.evidence_id not in exclude_evidence_ids
    ]

    priors = build_default_priors(sub_ids, unk_id)
    result = score_beliefs(priors=priors, groups=groups, claims=claims)
    return {
        "run_id": str(run.id),
        "revision": latest_rev.revision,
        "excluded_evidence_count": len(exclude_evidence_ids),
        "independent_groups": len(groups),
        "calibration_status": result.calibration_status.value,
        "probabilities": {str(k): round(v, 8) for k, v in result.probabilities.items()},
        "entropy": round(result.entropy, 6),
        "mutated": False,
    }


def execute_allowlisted_test(
    db: Session,
    *,
    workspace_id: UUID,
    run_id: UUID,
    test_id: str,
    service: str,
    idempotency_key: str,
    requested_by_user_id: UUID,
    settings: Settings,
) -> dict[str, object]:
    """Atomically reserve test budget, enforce eligibility/idempotency, run read-only test,
    persist redacted observations with provenance, and re-score beliefs."""
    spec = get_test_definition(test_id)
    if service not in spec.applicable_components:
        raise ValueError(
            f"Test '{test_id}' is not applicable to component '{service}'."
        )

    run = db.execute(
        select(InvestigationRun)
        .where(InvestigationRun.id == run_id, InvestigationRun.workspace_id == workspace_id)
        .with_for_update()
    ).scalar_one_or_none()
    if run is None:
        raise ValueError("Investigation run not found.")

    existing = db.execute(
        select(TestRun).where(
            TestRun.workspace_id == workspace_id,
            TestRun.run_id == run_id,
            TestRun.idempotency_key == idempotency_key,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return {
            "test_run_id": str(existing.id),
            "test_id": existing.test_id,
            "status": existing.status,
            "cost_units": existing.cost_units,
            "idempotent_replay": True,
            "rescored": False,
            "result": existing.result_json,
        }

    already_completed = db.execute(
        select(TestRun.id).where(
            TestRun.workspace_id == workspace_id,
            TestRun.run_id == run_id,
            TestRun.test_id == test_id,
            TestRun.status.in_(["COMPLETED", "NO_DATA"]),
        )
    ).scalar_one_or_none()
    if already_completed is not None:
        raise ValueError(f"Test '{test_id}' has already been executed for this investigation run.")

    budget = _budget_from_json(run.budget_state)
    updated_budget = budget.reserve_test(spec.cost_units)
    run.budget_state = _budget_to_json(updated_budget)

    tr = TestRun(
        id=uuid4(),
        workspace_id=workspace_id,
        run_id=run_id,
        test_id=test_id,
        idempotency_key=idempotency_key,
        args_json={"service": service},
        status="RESERVED",
        cost_units=spec.cost_units,
        requested_by_user_id=requested_by_user_id,
        created_at=datetime.now(UTC),
    )
    db.add(tr)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ValueError("Duplicate test execution race rejected.") from exc

    # Execute strictly allowlisted read-only adapter call
    integrations = (
        db.execute(
            select(Integration).where(
                Integration.workspace_id == workspace_id,
                Integration.is_enabled.is_(True),
            )
        )
        .scalars()
        .all()
    )
    client = SafeHTTPClient(
        allowed_hosts=settings.allowed_monitoring_hosts_list,
        allowed_ports=settings.allowed_monitoring_ports_set,
        timeout_seconds=float(spec.timeout_seconds),
        max_response_bytes=1024 * 1024,
        resolve_dns=True,
    )
    result_summary: dict[str, object] = {"status": "no_matching_integration"}
    evidence_added = 0
    evidence_skipped = 0
    try:
        if spec.action_type == "prometheus_template":
            prom_int = next(
                (
                    i
                    for i in integrations
                    if i.integration_type == IntegrationType.PROMETHEUS.value and i.base_url
                ),
                None,
            )
            if prom_int and prom_int.base_url:
                obs = PrometheusAdapter(prom_int.base_url, client).query_template(
                    template_id=str(spec.arg_schema["template_id"]),
                    service=service,
                )
                evidence_added, evidence_skipped = _persist_test_observations(
                    db,
                    workspace_id=workspace_id,
                    incident_id=run.incident_id,
                    integration_id=prom_int.id,
                    test_id=test_id,
                    observations=[obs],
                )
                tr.status = "NO_DATA" if obs.is_missing else "COMPLETED"
                result_summary = {
                    "signal": obs.signal_type,
                    "value": obs.measurement_value,
                    "unit": obs.unit,
                    "is_missing": obs.is_missing,
                    "evidence_added": evidence_added,
                    "duplicates_skipped": evidence_skipped,
                }
            else:
                tr.status = "UNAVAILABLE"
                result_summary = {"status": "no_matching_integration", "required": "PROMETHEUS"}
        elif spec.action_type == "loki_recent_logs":
            loki_int = next(
                (
                    i
                    for i in integrations
                    if i.integration_type == IntegrationType.LOKI.value and i.base_url
                ),
                None,
            )
            if loki_int and loki_int.base_url:
                logs = LokiAdapter(loki_int.base_url, client).fetch_recent_error_logs(
                    service=service, limit=5
                )
                evidence_added, evidence_skipped = _persist_test_observations(
                    db,
                    workspace_id=workspace_id,
                    incident_id=run.incident_id,
                    integration_id=loki_int.id,
                    test_id=test_id,
                    observations=logs,
                )
                tr.status = "COMPLETED" if logs else "NO_DATA"
                result_summary = {
                    "log_count": len(logs),
                    "evidence_added": evidence_added,
                    "duplicates_skipped": evidence_skipped,
                }
            else:
                tr.status = "UNAVAILABLE"
                result_summary = {"status": "no_matching_integration", "required": "LOKI"}
        elif spec.action_type == "jaeger_recent_traces":
            jg_int = next(
                (
                    i
                    for i in integrations
                    if i.integration_type == IntegrationType.JAEGER.value and i.base_url
                ),
                None,
            )
            if jg_int and jg_int.base_url:
                traces = JaegerAdapter(jg_int.base_url, client).fetch_recent_traces(
                    service=service, limit=5
                )
                evidence_added, evidence_skipped = _persist_test_observations(
                    db,
                    workspace_id=workspace_id,
                    incident_id=run.incident_id,
                    integration_id=jg_int.id,
                    test_id=test_id,
                    observations=traces,
                )
                tr.status = "COMPLETED" if traces else "NO_DATA"
                result_summary = {
                    "trace_count": len(traces),
                    "evidence_added": evidence_added,
                    "duplicates_skipped": evidence_skipped,
                }
            else:
                tr.status = "UNAVAILABLE"
                result_summary = {"status": "no_matching_integration", "required": "JAEGER"}
        elif spec.action_type == "lineage_audit":
            ev_count = len(
                db.execute(
                    select(Evidence.id).where(
                        Evidence.workspace_id == workspace_id,
                        Evidence.incident_id == run.incident_id,
                    )
                )
                .scalars()
                .all()
            )
            tr.status = "COMPLETED"
            result_summary = {
                "evidence_rows_audited": ev_count,
                "service": service,
                "evidence_added": 0,
            }
        else:
            tr.status = "UNAVAILABLE"
            result_summary = {"status": "unsupported_action_type"}
    except Exception as exc:
        tr.status = "FAILED"
        result_summary = {"error": f"{type(exc).__name__}: {str(exc)[:180]}"}

    tr.result_json = result_summary
    tr.completed_at = datetime.now(UTC)
    db.add(
        AuditEvent(
            workspace_id=workspace_id,
            actor_user_id=requested_by_user_id,
            event_type="TEST_EXECUTED",
            resource_type="test_run",
            resource_id=str(tr.id),
            details_json={
                "test_id": test_id,
                "cost_units": spec.cost_units,
                "status": tr.status,
                "evidence_added": evidence_added,
            },
        )
    )
    event_outcome = {
        "COMPLETED": "TEST_COMPLETED",
        "NO_DATA": "TEST_NO_DATA",
        "UNAVAILABLE": "TEST_UNAVAILABLE",
        "FAILED": "TEST_FAILED",
    }.get(tr.status, "TEST_FAILED")
    append_run_event(
        db,
        run=run,
        outcome=event_outcome,
        payload={
            "test_id": test_id,
            "service": service,
            "cost_units": spec.cost_units,
            "status": tr.status,
            "result": result_summary,
        },
    )

    rescored = False
    if evidence_added > 0 and tr.status in {"COMPLETED", "NO_DATA"}:
        run_reasoning_for_investigation(
            db,
            workspace_id=workspace_id,
            run_id=run_id,
            settings=settings,
            rescore_only=True,
        )
        rescored = True

    db.commit()
    return {
        "test_run_id": str(tr.id),
        "test_id": tr.test_id,
        "status": tr.status,
        "cost_units": tr.cost_units,
        "budget_remaining_units": round(
            updated_budget.max_cost_units - updated_budget.cost_used, 4
        ),
        "tests_used": updated_budget.tests_used,
        "evidence_added": evidence_added,
        "rescored": rescored,
        "idempotent_replay": False,
        "result": result_summary,
    }


def load_active_hypotheses_dto(
    db: Session, workspace_id: UUID, run_id: UUID
) -> list[HypothesisRecord]:
    rev = db.execute(
        select(HypothesisRevision)
        .where(HypothesisRevision.workspace_id == workspace_id, HypothesisRevision.run_id == run_id)
        .order_by(HypothesisRevision.revision.desc())
        .limit(1)
    ).scalar_one_or_none()
    if rev is None:
        return []
    rows = (
        db.execute(
            select(Hypothesis)
            .where(Hypothesis.workspace_id == workspace_id, Hypothesis.revision_id == rev.id)
            .order_by(Hypothesis.is_unknown.asc(), Hypothesis.causal_class.asc())
        )
        .scalars()
        .all()
    )
    return [HypothesisRecord.model_validate(r.record_json) for r in rows]
