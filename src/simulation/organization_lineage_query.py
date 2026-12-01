"""Pure as-of selectors over an organization-lineage snapshot."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Literal, NoReturn

from simulation.organization_lineage_models import (
    ORGANIZATION_LINEAGE_NODE_PREFIX,
    OrganizationLineageCoverageDelta,
    OrganizationLineageEvidenceChange,
    OrganizationLineageNode,
    OrganizationLineageObjectiveFact,
    OrganizationLineageSnapshot,
    OrganizationLineageSnapshotError,
    OrganizationLineageTransition,
)
from world.identifiers import require_exact_nonneg_int, require_stable_id

__all__ = [
    "MAX_ORGANIZATION_LINEAGE_QUERY_EXAMINATIONS",
    "OrganizationLineageQueryError",
    "OrganizationLineageQueryPage",
    "organization_lineage_publication_id",
    "select_organization_lineage_node_history",
    "select_organization_lineage_nodes",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "simulation.organization_lineage_query"
)

MAX_ORGANIZATION_LINEAGE_QUERY_EXAMINATIONS: Final[int] = 4_096
_TRAVERSABLE: Final[frozenset[str]] = frozenset({"owner_observed", "evidenced"})
_ROOT_ONLY: Final[frozenset[str]] = frozenset({"declared", "unresolved"})
HistoryView = Literal[
    "transitions",
    "records",
    "resources",
    "roles",
    "membership_claims",
    "physical_facts",
]
Direction = Literal["predecessors", "successors"]


class OrganizationLineageQueryError(OrganizationLineageSnapshotError):
    """Fail-closed historical query error."""


def _fail(code: str) -> NoReturn:
    raise OrganizationLineageQueryError(code)


def organization_lineage_publication_id(snapshot_digest: str) -> str:
    """Derive the cursor-bound ``org-edge-`` id from a full snapshot digest."""

    require_stable_id("snapshot_digest", snapshot_digest)
    if len(snapshot_digest) != 64:
        _fail("organization_lineage_query_invalid")
    if any(character not in "0123456789abcdef" for character in snapshot_digest):
        _fail("organization_lineage_query_invalid")
    return f"org-edge-{snapshot_digest[:16]}"


@dataclass(frozen=True, slots=True)
class OrganizationLineageQueryPage:
    """One bounded page of opaque historical rows."""

    items: tuple[object, ...]
    next_offset: int | None
    truncated: bool
    as_of: int
    coverage: tuple[tuple[str, int], ...]


def _require_as_of(snapshot: OrganizationLineageSnapshot, as_of: int | None) -> int:
    if as_of is None:
        return snapshot.last_covered_boundary
    value = require_exact_nonneg_int("as_of", as_of)
    if value > snapshot.last_covered_boundary:
        _fail("organization_lineage_boundary_unavailable")
    return value


def _fold_coverage(
    deltas: Sequence[OrganizationLineageCoverageDelta], *, as_of: int
) -> dict[str, str]:
    status_by_owner: dict[str, str] = {}
    for row in deltas:
        if row.observed_boundary > as_of:
            continue
        status_by_owner[row.owner_agent_id] = row.status
    return status_by_owner


def _coverage_counts(
    status_by_owner: dict[str, str],
) -> tuple[tuple[str, int], ...]:
    counts: dict[str, int] = {}
    for status in status_by_owner.values():
        counts[status] = counts.get(status, 0) + 1
    return tuple(sorted(counts.items()))


def _page(
    rows: Sequence[object],
    *,
    offset: int,
    limit: int,
    as_of: int,
    coverage: tuple[tuple[str, int], ...],
) -> OrganizationLineageQueryPage:
    if type(offset) is not int or offset < 0:
        _fail("organization_lineage_query_invalid")
    if type(limit) is not int or limit < 1:
        _fail("organization_lineage_query_invalid")
    sliced = tuple(rows[offset : offset + limit])
    next_offset = offset + limit if offset + limit < len(rows) else None
    return OrganizationLineageQueryPage(
        items=sliced,
        next_offset=next_offset,
        truncated=next_offset is not None,
        as_of=as_of,
        coverage=coverage,
    )


def select_organization_lineage_nodes(
    snapshot: OrganizationLineageSnapshot,
    *,
    as_of: int | None = None,
    first_seen_boundary: int | None = None,
    offset: int = 0,
    limit: int = 50,
) -> OrganizationLineageQueryPage:
    """List node IDs observed at or before ``as_of`` in canonical order."""

    if type(snapshot) is not OrganizationLineageSnapshot:
        _fail("organization_lineage_query_invalid")
    boundary = _require_as_of(snapshot, as_of)
    if first_seen_boundary is not None:
        if type(first_seen_boundary) is not int or first_seen_boundary < 0:
            _fail("organization_lineage_first_seen_invalid")
        if first_seen_boundary > boundary:
            _fail("organization_lineage_first_seen_invalid")
    nodes = tuple(
        sorted(
            (
                node
                for node in snapshot.nodes
                if node.first_seen_boundary <= boundary
                and (
                    first_seen_boundary is None
                    or node.first_seen_boundary == first_seen_boundary
                )
            ),
            key=lambda row: row.node_id,
        )
    )
    coverage = _coverage_counts(
        _fold_coverage(snapshot.coverage_deltas, as_of=boundary)
    )
    return _page(
        nodes, offset=offset, limit=limit, as_of=boundary, coverage=coverage
    )


def _node_by_id(
    snapshot: OrganizationLineageSnapshot, node_id: str, *, as_of: int
) -> OrganizationLineageNode:
    require_stable_id("node_id", node_id)
    if not node_id.startswith(ORGANIZATION_LINEAGE_NODE_PREFIX):
        _fail("organization_lineage_node_missing")
    for node in snapshot.nodes:
        if node.node_id != node_id:
            continue
        if node.first_seen_boundary > as_of:
            _fail("organization_lineage_node_missing")
        return node
    _fail("organization_lineage_node_missing")


def _transition_sort_key(row: OrganizationLineageTransition) -> tuple[int, str]:
    return (row.observed_boundary, row.transition_id)


def _claim_sort_key(
    row: OrganizationLineageEvidenceChange,
) -> tuple[int, str, str, str]:
    return (row.observed_boundary, row.reference, row.change, row.node_id)


def _fact_sort_key(
    row: OrganizationLineageObjectiveFact,
) -> tuple[int, str, str, str]:
    return (row.observed_boundary, row.reference, row.fact_kind, row.node_id)


def _traverse_transitions(
    *,
    snapshot: OrganizationLineageSnapshot,
    root: OrganizationLineageNode,
    as_of: int,
    direction: Direction,
    kind: str | None,
    depth: int,
) -> tuple[OrganizationLineageTransition, ...]:
    visible = tuple(
        row for row in snapshot.transitions if row.observed_boundary <= as_of
    )
    adjacency: dict[str, list[OrganizationLineageTransition]] = {}
    for row in visible:
        if direction == "successors":
            for predecessor in row.predecessor_node_ids:
                adjacency.setdefault(predecessor, []).append(row)
        else:
            for successor in row.successor_node_ids:
                adjacency.setdefault(successor, []).append(row)

    for key, rows in adjacency.items():
        rows.sort(
            key=lambda row: (
                row.effective_tick if row.effective_tick is not None else -1,
                row.transition_id,
            ),
            reverse=(direction == "predecessors"),
        )
        adjacency[key] = rows

    collected: dict[str, OrganizationLineageTransition] = {}
    examinations = 0
    stack: list[tuple[str, int | None, int]] = [(root.node_id, None, depth)]
    visited: set[tuple[str, int | None, int]] = set()

    while stack:
        node_id, prior_tick, remaining = stack.pop()
        state = (node_id, prior_tick, remaining)
        if state in visited:
            continue
        visited.add(state)
        for edge in adjacency.get(node_id, ()):
            examinations += 1
            if examinations > MAX_ORGANIZATION_LINEAGE_QUERY_EXAMINATIONS:
                _fail("organization_lineage_query_budget")
            if not edge.predecessor_node_ids and not edge.successor_node_ids:
                continue
            if edge.status in _ROOT_ONLY:
                if node_id == root.node_id and (
                    root.node_id in edge.predecessor_node_ids
                    or root.node_id in edge.successor_node_ids
                ):
                    collected[edge.transition_id] = edge
                continue
            if edge.status not in _TRAVERSABLE:
                continue
            collected[edge.transition_id] = edge
            if remaining <= 0:
                continue
            next_nodes = (
                edge.successor_node_ids
                if direction == "successors"
                else edge.predecessor_node_ids
            )
            if edge.kind == "dissolve" and direction == "successors":
                continue
            for nxt in next_nodes:
                stack.append((nxt, edge.effective_tick, remaining - 1))

    rows = list(collected.values())
    if kind is not None:
        rows = [row for row in rows if row.kind == kind]
    rows.sort(key=_transition_sort_key)
    return tuple(rows)


def select_organization_lineage_node_history(
    snapshot: OrganizationLineageSnapshot,
    *,
    node_id: str,
    as_of: int | None = None,
    view: HistoryView = "transitions",
    direction: Direction = "successors",
    kind: str | None = None,
    depth: int = 1,
    offset: int = 0,
    limit: int = 50,
) -> OrganizationLineageQueryPage:
    """Return one node's as-of historical page for the selected view."""

    if type(snapshot) is not OrganizationLineageSnapshot:
        _fail("organization_lineage_query_invalid")
    if view not in {
        "transitions",
        "records",
        "resources",
        "roles",
        "membership_claims",
        "physical_facts",
    }:
        _fail("organization_lineage_query_invalid")
    if type(depth) is not int or depth < 1 or depth > 4:
        _fail("organization_lineage_query_invalid")
    if direction not in {"predecessors", "successors"}:
        _fail("organization_lineage_query_invalid")
    if kind is not None:
        require_stable_id("kind", kind)

    boundary = _require_as_of(snapshot, as_of)
    node = _node_by_id(snapshot, node_id, as_of=boundary)
    owner_coverage = _fold_coverage(snapshot.coverage_deltas, as_of=boundary)
    owner_status = owner_coverage.get(node.owner_agent_id)
    coverage = ((owner_status, 1),) if owner_status is not None else ()

    if view == "transitions":
        rows: Sequence[object] = _traverse_transitions(
            snapshot=snapshot,
            root=node,
            as_of=boundary,
            direction=direction,
            kind=kind,
            depth=depth,
        )
    elif view == "physical_facts":
        fact_rows = [
            row
            for row in snapshot.objective_facts
            if row.node_id == node.node_id and row.observed_boundary <= boundary
        ]
        fact_rows.sort(key=_fact_sort_key)
        rows = tuple(fact_rows)
    else:
        lane = {
            "records": "record",
            "resources": "resource",
            "roles": "role",
            "membership_claims": "membership",
        }[view]
        claim_rows = [
            row
            for row in snapshot.evidence_changes
            if row.node_id == node.node_id
            and row.lane == lane
            and row.observed_boundary <= boundary
        ]
        claim_rows.sort(key=_claim_sort_key)
        rows = tuple(claim_rows)

    _LOG.debug(
        "organization_lineage_query_page view=%s node=%s as_of=%s rows=%s",
        view,
        node.node_id,
        boundary,
        len(rows),
    )
    return _page(
        rows, offset=offset, limit=limit, as_of=boundary, coverage=coverage
    )
