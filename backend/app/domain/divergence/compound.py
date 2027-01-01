"""Compatible compound state builder, soft-dependence detector, and OOD assessor (pure domain).

Invariants:
- Compound states are explicit mutually exclusive hypotheses with joint predictions;
  probabilities are NEVER computed by summing P(H1) + P(H2).
- Same exporter/source within a short window across *distinct* signals creates a
  ``PROBABLE_DEPENDENCE`` hint only — never an exact-copy collapse.
- Out-of-domain flags honestly when real non-missing observations fail to support any
  substantive hypothesis.
"""

from __future__ import annotations

from uuid import UUID, uuid5

from app.domain.contracts import (
    CausalClass,
    EvidenceClaim,
    EvidencePolarity,
    EvidenceRecord,
    HypothesisRecord,
    HypothesisStatus,
)

_COMPOUND_NAMESPACE = UUID("6e2b7a91-4d8e-4c11-9c5f-22a1b4d8c901")


def _support_counts(
    hyp_ids: list[UUID],
    claims: list[EvidenceClaim],
) -> tuple[dict[UUID, int], dict[UUID, int]]:
    sup = dict.fromkeys(hyp_ids, 0)
    strong_contra = dict.fromkeys(hyp_ids, 0)
    for c in claims:
        if c.hypothesis_id not in sup or c.polarity == EvidencePolarity.MISSING:
            continue
        if c.polarity == EvidencePolarity.SUPPORT:
            sup[c.hypothesis_id] += 1
        elif c.likelihood_label == "STRONG_CONTRADICT":
            strong_contra[c.hypothesis_id] += 1
    return sup, strong_contra


def propose_compatible_compound(
    *,
    active_substantive: list[HypothesisRecord],
    claims: list[EvidenceClaim],
    revision: int,
    max_substantive: int = 5,
) -> tuple[list[HypothesisRecord], HypothesisRecord | None]:
    """Build at most one explicit compound state when two distinct causes both have support.

    Returns ``(updated_active_list, compound_or_none)`` while respecting ``max_substantive``.
    """
    singles = [
        h
        for h in active_substantive
        if not h.is_unknown
        and h.status != HypothesisStatus.REJECTED
        and len(h.compound_of_ids) == 0
    ]
    if len(singles) < 2:
        return active_substantive, None

    sup, strong_contra = _support_counts([h.id for h in singles], claims)
    supported = [h for h in singles if sup[h.id] >= 1 and strong_contra[h.id] == 0]
    supported.sort(key=lambda h: (-sup[h.id], h.causal_class.value, str(h.id)))

    chosen_pair: tuple[HypothesisRecord, HypothesisRecord] | None = None
    for i in range(len(supported)):
        for j in range(i + 1, len(supported)):
            if supported[i].causal_class != supported[j].causal_class:
                chosen_pair = (supported[i], supported[j])
                break
        if chosen_pair is not None:
            break

    if chosen_pair is None:
        return active_substantive, None

    h1, h2 = chosen_pair
    pair_ids = tuple(sorted((h1.id, h2.id), key=str))
    comp_id = uuid5(_COMPOUND_NAMESPACE, f"{revision}:{pair_ids[0]}:{pair_ids[1]}")

    # Avoid duplicating an existing identical compound state.
    if any(h.id == comp_id for h in active_substantive):
        return active_substantive, None

    # Enforce bounded cap: only add if room remains or an unsupported single can be displaced.
    updated = list(active_substantive)
    if len(updated) >= max_substantive:
        unsupported = [
            h
            for h in updated
            if h.id not in pair_ids
            and len(h.compound_of_ids) == 0
            and sup.get(h.id, 0) == 0
        ]
        if not unsupported:
            return active_substantive, None
        unsupported.sort(key=lambda h: (-strong_contra.get(h.id, 0), str(h.id)))
        updated.remove(unsupported[0])

    # Merge unique predictions and falsifiers cleanly.
    merged_preds = {p.signal + "|" + p.scope: p for p in (*h1.predictions, *h2.predictions)}
    merged_atoms = tuple(dict.fromkeys((*h1.mechanism_atoms, *h2.mechanism_atoms)))[:10]
    merged_assume = tuple(dict.fromkeys((*h1.assumptions, *h2.assumptions)))[:8]
    merged_req = tuple(dict.fromkeys((*h1.required_evidence, *h2.required_evidence)))[:8]
    merged_fals = tuple(dict.fromkeys((*h1.falsifiers, *h2.falsifiers)))[:8]
    merged_tests = tuple(dict.fromkeys((*h1.related_test_ids, *h2.related_test_ids)))[:6]

    compound = HypothesisRecord(
        id=comp_id,
        revision=revision,
        causal_class=h1.causal_class,
        component=f"{h1.component}+{h2.component}"[:128],
        mechanism=f"Joint cause: ({h1.mechanism}) + ({h2.mechanism})"[:256],
        mechanism_atoms=merged_atoms,
        assumptions=merged_assume,
        required_evidence=merged_req,
        predictions=tuple(merged_preds.values())[:8],
        falsifiers=merged_fals,
        related_test_ids=merged_tests,
        status=HypothesisStatus.ACTIVE,
        is_unknown=False,
        compound_of_ids=pair_ids,
    )
    updated.append(compound)
    return updated, compound


def detect_soft_dependence_pairs(
    evidence_items: list[EvidenceRecord],
    *,
    window_seconds: int = 60,
    max_pairs: int = 30,
) -> list[tuple[UUID, UUID, str]]:
    """Detect probable dependence between distinct signals sharing source_id & close window.

    Never equates distinct signals as exact copies; returns hint pairs for soft correlation
    weighting ``1 / (1 + rho * (n - 1))`` applied once after exact collapse.
    """
    sorted_items = sorted(evidence_items, key=lambda e: (e.observed_at, str(e.id)))
    pairs: list[tuple[UUID, UUID, str]] = []
    for i in range(len(sorted_items)):
        a = sorted_items[i]
        if a.is_missing:
            continue
        for j in range(i + 1, len(sorted_items)):
            b = sorted_items[j]
            if b.is_missing:
                continue
            dt = (b.observed_at - a.observed_at).total_seconds()
            if dt > window_seconds:
                break
            if a.canonical_hash == b.canonical_hash:
                continue
            if a.source_id == b.source_id and a.provider == b.provider:
                pairs.append(
                    (
                        a.id,
                        b.id,
                        f"Shared source '{a.source_id}' within {int(abs(dt))}s window.",
                    )
                )
                if len(pairs) >= max_pairs:
                    return pairs
    return pairs


def assess_out_of_domain(
    *,
    substantive_ids: list[UUID],
    claims: list[EvidenceClaim],
    non_missing_group_count: int,
) -> tuple[bool, str | None]:
    """Flag out-of-domain honestly when real evidence supports zero substantive hypotheses."""
    if non_missing_group_count < 2 or not substantive_ids:
        return False, None
    sup, _ = _support_counts(substantive_ids, claims)
    if sum(sup.values()) == 0:
        return True, "NO_SUBSTANTIVE_SUPPORT_DESPITE_EVIDENCE"
    return False, None


def compound_causal_label(
    compound: HypothesisRecord,
    base_map: dict[UUID, HypothesisRecord],
) -> str:
    classes = [
        base_map[cid].causal_class.value
        for cid in compound.compound_of_ids
        if cid in base_map
    ]
    return "+".join(classes) if classes else CausalClass.UNKNOWN.value
