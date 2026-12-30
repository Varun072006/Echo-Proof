"""Evidence lineage DAG, exact-echo collapse, and soft correlation weighting (pure domain).

Invariants:
- ``DERIVED_FROM`` edges form a strict DAG; cycles raise ``LineageCycleError``.
- Exact/derived echo copies collapse to a single canonical root representative across
  ALL hypotheses (no strongest-LR cherry-picking per hypothesis).
- Exact/derived copies contribute ZERO additional likelihood weight.
- Soft correlation discount ``w = 1 / (1 + rho * (n - 1))`` applies ONCE per coherent
  soft-dependence group *after* exact collapse.
- Same host/exporter alone or shared trace alone does NOT equate distinct observations.
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from uuid import UUID

from app.domain.contracts import EvidenceRecord


class LineageCycleError(ValueError):
    """Raised when DERIVED_FROM edges contain a cycle."""


@dataclass(frozen=True)
class LineageEdge:
    source_id: UUID  # upstream / origin observation
    target_id: UUID  # derived copy / dependent observation
    edge_type: str  # "DERIVED_FROM" | "EXACT_COPY" | "PROBABLE_DEPENDENCE"
    rationale: str


@dataclass(frozen=True)
class EvidenceGroup:
    """Canonical independent/soft-grouped observation unit used by the belief scorer."""

    canonical_id: UUID
    member_ids: tuple[UUID, ...]
    exact_copy_count: int
    soft_group_id: str | None
    weight: float
    reason: str


def validate_dag(node_ids: set[UUID], directed_edges: list[LineageEdge]) -> None:
    """Verify DERIVED_FROM / EXACT_COPY edges form an acyclic DAG via Kahn's algorithm."""
    adj: dict[UUID, list[UUID]] = {nid: [] for nid in node_ids}
    indeg: dict[UUID, int] = dict.fromkeys(node_ids, 0)

    for edge in directed_edges:
        if edge.edge_type not in {"DERIVED_FROM", "EXACT_COPY"}:
            continue
        if edge.source_id not in adj:
            adj[edge.source_id] = []
            indeg[edge.source_id] = 0
        if edge.target_id not in adj:
            adj[edge.target_id] = []
            indeg[edge.target_id] = 0
        adj[edge.source_id].append(edge.target_id)
        indeg[edge.target_id] += 1

    queue = deque(sorted((nid for nid, deg in indeg.items() if deg == 0), key=str))
    visited = 0
    while queue:
        cur = queue.popleft()
        visited += 1
        for nxt in adj[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)

    if visited != len(adj):
        raise LineageCycleError("DERIVED_FROM lineage graph contains a cycle.")


def _find_canonical_root(
    ev_id: UUID,
    parent_map: dict[UUID, UUID],
) -> UUID:
    cur = ev_id
    seen: set[UUID] = set()
    while cur in parent_map:
        if cur in seen:
            raise LineageCycleError(f"Cycle detected tracing canonical root from {ev_id}.")
        seen.add(cur)
        cur = parent_map[cur]
    return cur


def build_lineage_groups(
    evidence_items: list[EvidenceRecord],
    *,
    explicit_edges: list[LineageEdge] | None = None,
    soft_dependence_pairs: list[tuple[UUID, UUID, str]] | None = None,
    soft_rho: float = 0.0,
) -> tuple[list[EvidenceGroup], list[LineageEdge]]:
    """Collapse exact/derived echoes into canonical groups and apply soft rho discount once.

    Order-invariant: arrival permutation of ``evidence_items`` yields identical canonical
    representatives, group weights, and edge sets.
    """
    if not (0.0 <= soft_rho <= 1.0):
        raise ValueError("soft_rho must lie in [0.0, 1.0].")

    # Sort deterministically so arrival order never affects canonical selection or weights.
    sorted_items = sorted(
        evidence_items, key=lambda e: (e.observed_at, e.canonical_hash, str(e.id))
    )
    by_id: dict[UUID, EvidenceRecord] = {e.id: e for e in sorted_items}
    node_ids = set(by_id.keys())

    edges: list[LineageEdge] = list(explicit_edges or [])
    parent_map: dict[UUID, UUID] = {}

    # 1. Explicit DERIVED_FROM / EXACT_COPY edges (validate DAG before trusting).
    for edge in edges:
        if edge.edge_type in {"DERIVED_FROM", "EXACT_COPY"}:
            parent_map.setdefault(edge.target_id, edge.source_id)

    # 2. Item-level ``origin_observation_id`` and ``derived_from_ids``.
    for item in sorted_items:
        if item.origin_observation_id is not None and item.origin_observation_id in by_id:
            if item.origin_observation_id == item.id:
                raise LineageCycleError(f"Self-referential origin_observation_id on {item.id}.")
            edges.append(
                LineageEdge(
                    source_id=item.origin_observation_id,
                    target_id=item.id,
                    edge_type="EXACT_COPY",
                    rationale="Shares origin_observation_id with upstream observation.",
                )
            )
            parent_map.setdefault(item.id, item.origin_observation_id)
        elif item.derived_from_ids:
            upstream = sorted(item.derived_from_ids, key=str)[0]
            if upstream in by_id:
                if upstream == item.id:
                    raise LineageCycleError(f"Self-referential derived_from_ids on {item.id}.")
                edges.append(
                    LineageEdge(
                        source_id=upstream,
                        target_id=item.id,
                        edge_type="DERIVED_FROM",
                        rationale="Derived from upstream observation ID.",
                    )
                )
                parent_map.setdefault(item.id, upstream)

    # 3. Exact canonical_hash duplicates.
    # Seed roots (items not already marked as derived/copies) FIRST so a copy whose
    # timestamp/UUID sorts before its origin never creates a spurious origin<->copy cycle.
    first_by_hash: dict[str, UUID] = {}
    for item in sorted_items:
        if item.id not in parent_map and item.canonical_hash not in first_by_hash:
            first_by_hash[item.canonical_hash] = item.id
    for item in sorted_items:
        first_id = first_by_hash.get(item.canonical_hash)
        if first_id is not None and item.id not in parent_map and first_id != item.id:
            edges.append(
                LineageEdge(
                    source_id=first_id,
                    target_id=item.id,
                    edge_type="EXACT_COPY",
                    rationale="Identical semantic canonical_hash.",
                )
            )
            parent_map[item.id] = first_id

    # Strictly enforce acyclicity across all directed lineage edges.
    validate_dag(node_ids, edges)

    # 4. Collapse exact & derived copies onto their canonical root observation.
    clusters: dict[UUID, list[UUID]] = defaultdict(list)
    for item in sorted_items:
        root = _find_canonical_root(item.id, parent_map)
        clusters[root].append(item.id)

    # 5. Soft-dependence connected components (applied ONLY AFTER exact collapse!).
    soft_parent: dict[UUID, UUID] = {rid: rid for rid in clusters}

    def _find(x: UUID) -> UUID:
        while soft_parent[x] != x:
            soft_parent[x] = soft_parent[soft_parent[x]]
            x = soft_parent[x]
        return x

    def _union(x: UUID, y: UUID) -> None:
        rx, ry = _find(x), _find(y)
        if rx == ry:
            return
        if str(rx) < str(ry):
            soft_parent[ry] = rx
        else:
            soft_parent[rx] = ry

    for src, dst, rationale in soft_dependence_pairs or []:
        if src in by_id and dst in by_id:
            edges.append(
                LineageEdge(
                    source_id=src,
                    target_id=dst,
                    edge_type="PROBABLE_DEPENDENCE",
                    rationale=rationale,
                )
            )
            r_src = _find_canonical_root(src, parent_map)
            r_dst = _find_canonical_root(dst, parent_map)
            if r_src in soft_parent and r_dst in soft_parent:
                _union(r_src, r_dst)

    soft_sizes: dict[UUID, int] = defaultdict(int)
    for root in clusters:
        soft_sizes[_find(root)] += 1

    groups: list[EvidenceGroup] = []
    for root in sorted(clusters.keys(), key=lambda u: (by_id[u].observed_at, str(u))):
        members = tuple(sorted(clusters[root], key=str))
        comp_root = _find(root)
        n_soft = soft_sizes[comp_root]
        weight = 1.0 / (1.0 + soft_rho * (n_soft - 1)) if n_soft > 1 and soft_rho > 0.0 else 1.0
        reason = f"Collapsed {len(members) - 1} exact/derived copy(ies)" + (
            f"; soft discount 1/(1+{soft_rho:.2f}*({n_soft}-1))={weight:.4f}"
            if n_soft > 1 and soft_rho > 0.0
            else ""
        )
        groups.append(
            EvidenceGroup(
                canonical_id=root,
                member_ids=members,
                exact_copy_count=max(0, len(members) - 1),
                soft_group_id=str(comp_root) if n_soft > 1 else None,
                weight=weight,
                reason=reason,
            )
        )

    return groups, edges
