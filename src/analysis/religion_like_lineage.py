"""Evidence-qualified religion-like lineage over adjacent windows.

Pure analysis. Links require an exact qualified native witness in a profile's
declared anchor lane; shared ritual or norm support, owner overlap, signature
equality, transmitted roots, location, or similarity never establish a link.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import TYPE_CHECKING, Final

from analysis.religion_like_systems import ReligionLikeReportError
from simulation.religion_like_evidence import (
    CodedEvidenceRow,
    NativeSourceRef,
)

if TYPE_CHECKING:
    from analysis.religion_like_systems import PatternVariant, ProfileWindow
    from simulation.religion_like_evidence import ReligionLikeStudy

__all__ = [
    "MAX_LINEAGE_UNITS",
    "LineageEdge",
    "LineagePanel",
    "LineageWitness",
    "SymbolRevisionChange",
    "WindowComparison",
    "build_religion_like_lineage",
]

MAX_LINEAGE_UNITS: Final[int] = 32_768

_WITNESS_KINDS: Final[frozenset[str]] = frozenset(
    {"same_native_row", "narrative_parent_child"}
)


class _BudgetExceeded(Exception):
    pass


@dataclass(frozen=True, slots=True)
class LineageWitness:
    """One exact same-owner native witness supporting an analytical edge."""

    lane: str
    owner_id: str
    kind: str
    source_ref: NativeSourceRef
    child_ref: NativeSourceRef | None = None

    def __post_init__(self) -> None:
        if self.kind not in _WITNESS_KINDS:
            raise ValueError("religion_like_lineage_invalid_witness")
        if type(self.source_ref) is not NativeSourceRef:
            raise ValueError("religion_like_lineage_invalid_witness")
        if self.source_ref.owner_id != self.owner_id:
            raise ValueError("religion_like_lineage_invalid_witness")
        if self.kind == "same_native_row" and self.child_ref is not None:
            raise ValueError("religion_like_lineage_invalid_witness")
        if self.kind == "narrative_parent_child":
            if type(self.child_ref) is not NativeSourceRef:
                raise ValueError("religion_like_lineage_invalid_witness")
            if self.child_ref.owner_id != self.owner_id:
                raise ValueError("religion_like_lineage_invalid_witness")
            if self.child_ref.native_id == self.source_ref.native_id:
                raise ValueError("religion_like_lineage_invalid_witness")

    def sort_key(self) -> tuple[str, str, str, str, str]:
        return (
            self.lane,
            self.owner_id,
            self.kind,
            "|".join(self.source_ref.sort_key()),
            ""
            if self.child_ref is None
            else "|".join(self.child_ref.sort_key()),
        )
    def __repr__(self) -> str:
        return (
            f"LineageWitness(lane={self.lane!r}, owner_id={self.owner_id!r}, "
            f"kind={self.kind!r})"
        )


@dataclass(frozen=True, slots=True)
class SymbolRevisionChange:
    """One same-owner symbol reference whose native sense revision moved."""

    owner_id: str
    selector_id: str
    source_ref: NativeSourceRef
    previous_revision: int
    current_revision: int

    def __post_init__(self) -> None:
        if self.previous_revision == self.current_revision:
            raise ValueError("religion_like_lineage_invalid_revision")

    def sort_key(self) -> tuple[str, str, str, int, int]:
        return (
            self.owner_id,
            self.selector_id,
            self.source_ref.native_id,
            self.previous_revision,
            self.current_revision,
        )


@dataclass(frozen=True, slots=True)
class LineageEdge:
    """One analytical edge between adjacent window-local variants."""

    source_node_id: str
    target_node_id: str
    change_kind: str
    split_like: bool | None
    merge_like: bool | None
    witnesses: tuple[LineageWitness, ...]
    shared_atoms: tuple[tuple[str, str], ...]
    added_atoms: tuple[tuple[str, str], ...]
    removed_atoms: tuple[tuple[str, str], ...]
    symbol_revision_changes: tuple[SymbolRevisionChange, ...]

    def __post_init__(self) -> None:
        if self.change_kind not in {"continued", "varied"}:
            raise ValueError("religion_like_lineage_invalid_edge")
        for name in ("split_like", "merge_like"):
            value = getattr(self, name)
            if value is not None and type(value) is not bool:
                raise ValueError("religion_like_lineage_invalid_edge")
        if not self.witnesses:
            raise ValueError("religion_like_lineage_invalid_edge")
        object.__setattr__(
            self,
            "witnesses",
            tuple(sorted(self.witnesses, key=lambda item: item.sort_key())),
        )
        object.__setattr__(self, "shared_atoms", tuple(sorted(self.shared_atoms)))
        object.__setattr__(self, "added_atoms", tuple(sorted(self.added_atoms)))
        object.__setattr__(
            self, "removed_atoms", tuple(sorted(self.removed_atoms))
        )
        object.__setattr__(
            self,
            "symbol_revision_changes",
            tuple(
                sorted(
                    self.symbol_revision_changes,
                    key=lambda item: item.sort_key(),
                )
            ),
        )

    def sort_key(self) -> tuple[str, str]:
        return (self.source_node_id, self.target_node_id)

    def __repr__(self) -> str:
        return (
            f"LineageEdge(source={self.source_node_id[:12]!r}, "
            f"target={self.target_node_id[:12]!r}, "
            f"change={self.change_kind!r})"
        )


@dataclass(frozen=True, slots=True)
class WindowComparison:
    """One adjacent-window pair for one profile and study."""

    profile_id: str
    prior_start_tick: int
    prior_end_tick: int
    current_start_tick: int
    current_end_tick: int
    pair_status: str
    edges: tuple[LineageEdge, ...]
    unmatched_prior_node_ids: tuple[str, ...]
    unmatched_current_node_ids: tuple[str, ...]
    no_observed_successor: tuple[str, ...] | None
    no_observed_predecessor: tuple[str, ...] | None

    def __post_init__(self) -> None:
        if self.pair_status not in {"comparable", "partial_coverage"}:
            raise ValueError("religion_like_lineage_invalid_comparison")
        if self.prior_end_tick != self.current_start_tick:
            raise ValueError("religion_like_lineage_nonadjacent")
        edges = tuple(sorted(self.edges, key=lambda item: item.sort_key()))
        object.__setattr__(self, "edges", edges)
        object.__setattr__(
            self,
            "unmatched_prior_node_ids",
            tuple(sorted(self.unmatched_prior_node_ids)),
        )
        object.__setattr__(
            self,
            "unmatched_current_node_ids",
            tuple(sorted(self.unmatched_current_node_ids)),
        )
        for name in ("no_observed_successor", "no_observed_predecessor"):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(self, name, tuple(sorted(value)))

    def __repr__(self) -> str:
        return (
            f"WindowComparison(profile_id={self.profile_id!r}, "
            f"windows=({self.prior_start_tick}->{self.current_end_tick}), "
            f"pair={self.pair_status!r}, edges={len(self.edges)})"
        )


@dataclass(frozen=True, slots=True)
class LineagePanel:
    """Adjacent-window comparisons for one profile."""

    profile_id: str
    study_digest: str
    comparisons: tuple[WindowComparison, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "comparisons",
            tuple(
                sorted(
                    self.comparisons,
                    key=lambda item: (
                        item.prior_start_tick,
                        item.current_end_tick,
                    ),
                )
            ),
        )

    def __repr__(self) -> str:
        return (
            f"LineagePanel(profile_id={self.profile_id!r}, "
            f"comparisons={len(self.comparisons)})"
        )


def _qualifying_variants(
    window: ProfileWindow,
) -> tuple[PatternVariant, ...]:
    return tuple(
        variant
        for variant in window.variants
        if variant.status == "qualified"
    )


def _row_map(
    variant: PatternVariant,
    *,
    owner_id: str,
    lane: str,
) -> Mapping[NativeSourceRef, CodedEvidenceRow]:
    return {
        row.source_ref: row
        for row in variant.evidence
        if row.owner_id == owner_id and row.lane == lane
    }


def _pair_witnesses(
    prior: PatternVariant,
    current: PatternVariant,
    *,
    anchor_lanes: Sequence[str],
) -> tuple[LineageWitness, ...]:
    owners = sorted(set(prior.owner_ids) & set(current.owner_ids))
    if not owners:
        return ()
    witnesses: dict[tuple[str, str, str, str, str], LineageWitness] = {}
    for lane in anchor_lanes:
        for owner_id in owners:
            previous = _row_map(prior, owner_id=owner_id, lane=lane)
            following = _row_map(current, owner_id=owner_id, lane=lane)
            for source_ref in sorted(
                set(previous) & set(following), key=lambda item: item.sort_key()
            ):
                witness = LineageWitness(
                    lane=lane,
                    owner_id=owner_id,
                    kind="same_native_row",
                    source_ref=source_ref,
                )
                witnesses[witness.sort_key()] = witness
            if lane not in {"myths", "historical_narratives"}:
                continue
            for child_ref, row in sorted(
                following.items(), key=lambda item: item[0].sort_key()
            ):
                first_tick = row.first_tick
                if first_tick is None:
                    continue
                if not (
                    prior.end_tick <= first_tick < current.end_tick
                ):
                    continue
                for parent_ref in row.narrative_parents:
                    if parent_ref not in previous:
                        continue
                    witness = LineageWitness(
                        lane=lane,
                        owner_id=owner_id,
                        kind="narrative_parent_child",
                        source_ref=parent_ref,
                        child_ref=child_ref,
                    )
                    witnesses[witness.sort_key()] = witness
    return tuple(witnesses[key] for key in sorted(witnesses))


def _symbol_changes(
    prior: PatternVariant,
    current: PatternVariant,
) -> tuple[SymbolRevisionChange, ...]:
    owners = sorted(set(prior.owner_ids) & set(current.owner_ids))
    changes: dict[tuple[str, str, str, int, int], SymbolRevisionChange] = {}
    for owner_id in owners:
        previous = _row_map(prior, owner_id=owner_id, lane="symbols")
        following = _row_map(current, owner_id=owner_id, lane="symbols")
        for source_ref in sorted(
            set(previous) & set(following), key=lambda item: item.sort_key()
        ):
            before = previous[source_ref]
            after = following[source_ref]
            if (
                before.sense_revision is None
                or after.sense_revision is None
                or before.sense_revision == after.sense_revision
            ):
                continue
            change = SymbolRevisionChange(
                owner_id=owner_id,
                selector_id=after.selector_id,
                source_ref=source_ref,
                previous_revision=before.sense_revision,
                current_revision=after.sense_revision,
            )
            changes[change.sort_key()] = change
    return tuple(changes[key] for key in sorted(changes))


def _build_comparison(
    prior: ProfileWindow,
    current: ProfileWindow,
    *,
    anchor_lanes: Sequence[str],
    budget: list[int],
) -> WindowComparison:
    comparable = prior.coverage_complete and current.coverage_complete
    prior_nodes = _qualifying_variants(prior)
    current_nodes = _qualifying_variants(current)
    edges: list[LineageEdge] = []
    for source in prior_nodes:
        for target in current_nodes:
            witnesses = _pair_witnesses(
                source, target, anchor_lanes=anchor_lanes
            )
            if not witnesses:
                continue
            changes = _symbol_changes(source, target)
            charge = 1 + len(witnesses) + len(changes)
            if budget[0] + charge > MAX_LINEAGE_UNITS:
                raise _BudgetExceeded
            budget[0] += charge
            source_atoms = set(source.signature)
            target_atoms = set(target.signature)
            shared = tuple(sorted(source_atoms & target_atoms))
            added = tuple(sorted(target_atoms - source_atoms))
            removed = tuple(sorted(source_atoms - target_atoms))
            edges.append(
                LineageEdge(
                    source_node_id=source.node_id,
                    target_node_id=target.node_id,
                    change_kind=(
                        "continued"
                        if source_atoms == target_atoms
                        else "varied"
                    ),
                    split_like=None,
                    merge_like=None,
                    witnesses=witnesses,
                    shared_atoms=shared,
                    added_atoms=added,
                    removed_atoms=removed,
                    symbol_revision_changes=changes,
                )
            )
    out_degree: dict[str, int] = {}
    in_degree: dict[str, int] = {}
    for edge in edges:
        out_degree[edge.source_node_id] = out_degree.get(edge.source_node_id, 0) + 1
        in_degree[edge.target_node_id] = in_degree.get(edge.target_node_id, 0) + 1
    if comparable:
        edges = [
            LineageEdge(
                source_node_id=edge.source_node_id,
                target_node_id=edge.target_node_id,
                change_kind=edge.change_kind,
                split_like=out_degree.get(edge.source_node_id, 0) > 1,
                merge_like=in_degree.get(edge.target_node_id, 0) > 1,
                witnesses=edge.witnesses,
                shared_atoms=edge.shared_atoms,
                added_atoms=edge.added_atoms,
                removed_atoms=edge.removed_atoms,
                symbol_revision_changes=edge.symbol_revision_changes,
            )
            for edge in edges
        ]
        unmatched_prior = tuple(
            sorted(
                node.node_id
                for node in prior_nodes
                if node.node_id not in out_degree
            )
        )
        unmatched_current = tuple(
            sorted(
                node.node_id
                for node in current_nodes
                if node.node_id not in in_degree
            )
        )
        no_successor: tuple[str, ...] | None = unmatched_prior
        no_predecessor: tuple[str, ...] | None = unmatched_current
    else:
        unmatched_prior = ()
        unmatched_current = ()
        no_successor = None
        no_predecessor = None
    return WindowComparison(
        profile_id=prior.profile_id,
        prior_start_tick=prior.start_tick,
        prior_end_tick=prior.end_tick,
        current_start_tick=current.start_tick,
        current_end_tick=current.end_tick,
        pair_status="comparable" if comparable else "partial_coverage",
        edges=tuple(edges),
        unmatched_prior_node_ids=unmatched_prior,
        unmatched_current_node_ids=unmatched_current,
        no_observed_successor=no_successor,
        no_observed_predecessor=no_predecessor,
    )


def build_religion_like_lineage(
    windows: Sequence[ProfileWindow],
    *,
    study: ReligionLikeStudy,
) -> tuple[LineagePanel, ...]:
    """Build adjacent-window lineage panels for each declared profile."""

    by_profile: dict[str, list[ProfileWindow]] = {}
    for window in windows:
        by_profile.setdefault(window.profile_id, []).append(window)
    budget = [0]
    panels: list[LineagePanel] = []
    for profile_id in sorted(by_profile):
        profile = study.profile(profile_id)
        if profile is None:
            raise ValueError("religion_like_lineage_unknown_profile")
        ordered = sorted(
            by_profile[profile_id], key=lambda item: item.start_tick
        )
        comparisons: list[WindowComparison] = []
        for prior, current in pairwise(ordered):
            if prior.end_tick != current.start_tick:
                continue
            try:
                comparisons.append(
                    _build_comparison(
                        prior,
                        current,
                        anchor_lanes=profile.lineage_anchor_lanes,
                        budget=budget,
                    )
                )
            except _BudgetExceeded as exc:
                raise ReligionLikeReportError(
                    "religion_like_analysis_budget"
                ) from exc
        panels.append(
            LineagePanel(
                profile_id=profile_id,
                study_digest=study.digest,
                comparisons=tuple(comparisons),
            )
        )
    return tuple(panels)
