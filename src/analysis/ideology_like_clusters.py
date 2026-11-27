"""Detached cluster detection and within-window belief coherence metrics.

Pure analysis over :mod:`simulation.ideology_belief_evidence` DTOs. No world
authority, owner services, registries, or behavior feedback.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass
from typing import Final

from simulation.ideology_belief_evidence import (
    BeliefAtom,
    BeliefThemeCodebook,
    CodedBeliefRow,
    CompleteBeliefWindow,
    IdeologyBeliefBoundary,
    OwnerBeliefPortfolio,
)
from world.identifiers import require_exact_nonneg_int, require_stable_id

__all__ = [
    "CLUSTER_WINDOW_TICKS",
    "MAX_CLUSTER_OBSERVATIONS",
    "MAX_OWNER_ATOM_REFERENCES",
    "BeliefCluster",
    "ClusterAtomEvidence",
    "SocialClusteringPanel",
    "WindowClusters",
    "count_cluster_source_references",
    "detect_window_clusters",
]

CLUSTER_WINDOW_TICKS: Final[int] = 32
MAX_CLUSTER_OBSERVATIONS: Final[int] = 4_096
MAX_OWNER_ATOM_REFERENCES: Final[int] = 65_536


class IdeologyLikeClusterError(ValueError):
    """Fail-closed analysis input error with a stable reason code."""

    @property
    def reason_code(self) -> str:
        if not self.args:
            return "ideology_like_cluster_invalid_input"
        return str(self.args[0])


def _canonical_json(payload: object) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _nonneg(name: str, value: object) -> int:
    try:
        return require_exact_nonneg_int(name, value)
    except ValueError as exc:
        raise IdeologyLikeClusterError(
            "ideology_like_cluster_invalid_input"
        ) from exc


def _ratio_milli(numerator: int, denominator: int) -> int | None:
    if denominator == 0:
        return None
    return (2000 * numerator + denominator) // (2 * denominator)


def _signed_ratio_milli(
    left_numerator: int, left_denominator: int, right_numerator: int,
    right_denominator: int,
) -> int | None:
    if left_denominator == 0 or right_denominator == 0:
        return None
    numerator = (
        left_numerator * right_denominator
        - right_numerator * left_denominator
    )
    denominator = left_denominator * right_denominator
    if numerator == 0:
        return 0
    sign = 1 if numerator > 0 else -1
    magnitude = (2000 * abs(numerator) + denominator) // (2 * denominator)
    return sign * magnitude


@dataclass(frozen=True, slots=True)
class ClusterAtomEvidence:
    """Source rows for one retained core atom, including both sources."""

    atom: BeliefAtom
    rows: tuple[CodedBeliefRow, ...]

    def __post_init__(self) -> None:
        if type(self.atom) is not BeliefAtom:
            raise IdeologyLikeClusterError("ideology_like_cluster_invalid_input")
        from collections.abc import Mapping as _Mapping

        if isinstance(self.rows, (set, frozenset, _Mapping)) or not isinstance(
            self.rows, Sequence
        ):
            raise IdeologyLikeClusterError(
                "ideology_like_cluster_invalid_input"
            )
        rows = tuple(self.rows)
        for row in rows:
            if type(row) is not CodedBeliefRow:
                raise IdeologyLikeClusterError(
                    "ideology_like_cluster_invalid_input"
                )
            if row.atom != self.atom:
                raise IdeologyLikeClusterError(
                    "ideology_like_cluster_atom_mismatch"
                )
        object.__setattr__(
            self, "rows", tuple(sorted(rows, key=lambda row: row.sort_key()))
        )

    def __repr__(self) -> str:
        return (
            f"ClusterAtomEvidence(atom={self.atom!r}, "
            f"row_count={len(self.rows)})"
        )


@dataclass(frozen=True, slots=True)
class SocialClusteringPanel:
    """Structured contact concentration for a complete-case cohort."""

    cohort_size: int
    member_count: int
    nonmember_count: int
    within_observed: int
    cross_observed: int
    within_denominator: int
    cross_denominator: int
    contrast_milli: int | None

    def __post_init__(self) -> None:
        for name in (
            "cohort_size",
            "member_count",
            "nonmember_count",
            "within_observed",
            "cross_observed",
            "within_denominator",
            "cross_denominator",
        ):
            object.__setattr__(self, name, _nonneg(name, getattr(self, name)))
        if self.member_count + self.nonmember_count != self.cohort_size:
            raise IdeologyLikeClusterError("ideology_like_cluster_invalid_input")
        if self.within_denominator != (
            self.member_count * (self.member_count - 1) // 2
        ):
            raise IdeologyLikeClusterError("ideology_like_cluster_invalid_input")
        if self.cross_denominator != self.member_count * self.nonmember_count:
            raise IdeologyLikeClusterError("ideology_like_cluster_invalid_input")
        if self.contrast_milli is not None and not isinstance(
            self.contrast_milli, int
        ):
            raise IdeologyLikeClusterError("ideology_like_cluster_invalid_input")
        if self.contrast_milli is not None and (
            self.contrast_milli < -1000 or self.contrast_milli > 1000
        ):
            raise IdeologyLikeClusterError("ideology_like_cluster_invalid_input")

    def __repr__(self) -> str:
        return (
            f"SocialClusteringPanel(cohort={self.cohort_size}, "
            f"members={self.member_count}, "
            f"within={self.within_observed}, cross={self.cross_observed}, "
            f"contrast_milli={self.contrast_milli})"
        )


@dataclass(frozen=True, slots=True)
class BeliefCluster:
    """One exact overlapping cross-theme core observed at a window end."""

    cluster_id: str
    window_start: int
    window_end: int
    core: tuple[BeliefAtom, ...]
    evidence: tuple[ClusterAtomEvidence, ...]
    owner_ids: tuple[str, ...]
    atom_count: int
    theme_count: int
    owner_count: int
    coherence_numerator: int
    coherence_denominator: int
    coherence_milli: int | None
    social: SocialClusteringPanel

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "cluster_id", require_stable_id("cluster_id", self.cluster_id)
        )
        for name in ("window_start", "window_end"):
            object.__setattr__(self, name, _nonneg(name, getattr(self, name)))
        if self.window_end - self.window_start != CLUSTER_WINDOW_TICKS:
            raise IdeologyLikeClusterError(
                "ideology_like_cluster_invalid_window"
            )
        if isinstance(self.core, (set, frozenset, Mapping)) or not isinstance(
            self.core, Sequence
        ):
            raise IdeologyLikeClusterError("ideology_like_cluster_invalid_input")
        core = tuple(self.core)
        if not core or any(type(atom) is not BeliefAtom for atom in core):
            raise IdeologyLikeClusterError("ideology_like_cluster_invalid_input")
        if core != tuple(sorted(core, key=lambda atom: atom.sort_key())):
            raise IdeologyLikeClusterError("ideology_like_cluster_not_sorted")
        if len({atom.sort_key() for atom in core}) != len(core):
            raise IdeologyLikeClusterError("ideology_like_cluster_duplicate_atom")
        evidence = tuple(self.evidence)
        if len(evidence) != len(core):
            raise IdeologyLikeClusterError("ideology_like_cluster_invalid_input")
        if tuple(item.atom for item in evidence) != core:
            raise IdeologyLikeClusterError("ideology_like_cluster_atom_mismatch")
        owners = tuple(
            require_stable_id("owner_id", owner) for owner in self.owner_ids
        )
        if len(set(owners)) != len(owners):
            raise IdeologyLikeClusterError("ideology_like_cluster_duplicate_owner")
        if owners != tuple(sorted(owners)):
            raise IdeologyLikeClusterError("ideology_like_cluster_not_sorted")
        if self.atom_count != len(core):
            raise IdeologyLikeClusterError("ideology_like_cluster_invalid_input")
        if self.theme_count != len({atom.theme for atom in core}):
            raise IdeologyLikeClusterError("ideology_like_cluster_invalid_input")
        if self.owner_count != len(owners):
            raise IdeologyLikeClusterError("ideology_like_cluster_invalid_input")
        for name in (
            "coherence_numerator",
            "coherence_denominator",
        ):
            object.__setattr__(self, name, _nonneg(name, getattr(self, name)))
        expected = _ratio_milli(
            self.coherence_numerator, self.coherence_denominator
        )
        if self.coherence_milli != expected and not (
            self.coherence_milli is None and expected is None
        ):
            raise IdeologyLikeClusterError(
                "ideology_like_cluster_invalid_coherence"
            )
        if type(self.social) is not SocialClusteringPanel:
            raise IdeologyLikeClusterError("ideology_like_cluster_invalid_input")
        object.__setattr__(self, "core", core)
        object.__setattr__(self, "evidence", evidence)
        object.__setattr__(self, "owner_ids", owners)

    def __repr__(self) -> str:
        return (
            f"BeliefCluster(cluster_id={self.cluster_id!r}, "
            f"window=[{self.window_start},{self.window_end}), "
            f"atoms={self.atom_count}, themes={self.theme_count}, "
            f"owners={self.owner_count}, coherence_milli={self.coherence_milli})"
        )


@dataclass(frozen=True, slots=True)
class WindowClusters:
    """Detected clusters plus structure coverage for one complete window."""

    window_start: int
    window_end: int
    living_count: int
    observed_count: int
    structure_coverage: str
    contested_issue_count: int
    clusters: tuple[BeliefCluster, ...]

    def __post_init__(self) -> None:
        for name in (
            "window_start",
            "window_end",
            "living_count",
            "observed_count",
            "contested_issue_count",
        ):
            object.__setattr__(self, name, _nonneg(name, getattr(self, name)))
        if self.window_end - self.window_start != CLUSTER_WINDOW_TICKS:
            raise IdeologyLikeClusterError(
                "ideology_like_cluster_invalid_window"
            )
        if self.structure_coverage not in {"complete", "partial", "unavailable"}:
            raise IdeologyLikeClusterError("ideology_like_cluster_invalid_input")
        clusters = tuple(self.clusters)
        if any(type(cluster) is not BeliefCluster for cluster in clusters):
            raise IdeologyLikeClusterError("ideology_like_cluster_invalid_input")
        if tuple(
            sorted(clusters, key=lambda cluster: cluster.cluster_id)
        ) != clusters:
            raise IdeologyLikeClusterError("ideology_like_cluster_not_sorted")
        if len({cluster.cluster_id for cluster in clusters}) != len(clusters):
            raise IdeologyLikeClusterError("ideology_like_cluster_duplicate_key")
        object.__setattr__(self, "clusters", clusters)

    def __repr__(self) -> str:
        return (
            f"WindowClusters(window=[{self.window_start},{self.window_end}), "
            f"coverage={self.structure_coverage!r}, "
            f"clusters={len(self.clusters)})"
        )


def _coverage(
    living: Sequence[str], observed: Sequence[str]
) -> str:
    if not living:
        return "complete"
    if not observed:
        return "unavailable"
    if len(observed) < len(living):
        return "partial"
    return "complete"


def _window_end_portfolios(
    window: CompleteBeliefWindow,
) -> tuple[IdeologyBeliefBoundary, dict[str, OwnerBeliefPortfolio]]:
    end = window.boundaries[-1]
    return end, {
        portfolio.owner_id: portfolio for portfolio in end.portfolios
    }


def _cohort_owners(
    window: CompleteBeliefWindow,
) -> frozenset[str]:
    cohort: set[str] | None = None
    for boundary in window.boundaries:
        observed = {portfolio.owner_id for portfolio in boundary.portfolios}
        alive_and_observed = set(boundary.living_owners) & observed
        cohort = (
            alive_and_observed
            if cohort is None
            else cohort & alive_and_observed
        )
    return frozenset(cohort or ())


def _contact_dyads(
    window: CompleteBeliefWindow, cohort: frozenset[str]
) -> set[tuple[str, str]]:
    dyads: set[tuple[str, str]] = set()
    for boundary in window.boundaries:
        if boundary.boundary_tick <= window.start_tick:
            continue
        for delivery in boundary.deliveries:
            sender = delivery.sender_id
            recipient = delivery.recipient_id
            if sender == recipient:
                continue
            if sender not in cohort or recipient not in cohort:
                continue
            if sender < recipient:
                dyads.add((sender, recipient))
            else:
                dyads.add((recipient, sender))
    return dyads


def _social_panel(
    *,
    window: CompleteBeliefWindow,
    extent: frozenset[str],
) -> SocialClusteringPanel:
    cohort = _cohort_owners(window)
    members = extent & cohort
    nonmembers = cohort - members
    dyads = _contact_dyads(window, cohort)
    within = 0
    cross = 0
    for sender, recipient in dyads:
        if sender in members and recipient in members:
            within += 1
        elif (sender in members) != (recipient in members):
            cross += 1
    within_denominator = len(members) * (len(members) - 1) // 2
    cross_denominator = len(members) * len(nonmembers)
    return SocialClusteringPanel(
        cohort_size=len(cohort),
        member_count=len(members),
        nonmember_count=len(nonmembers),
        within_observed=within,
        cross_observed=cross,
        within_denominator=within_denominator,
        cross_denominator=cross_denominator,
        contrast_milli=_signed_ratio_milli(
            within, within_denominator, cross, cross_denominator
        ),
    )


def _cluster_id(
    *, run_id: str, codebook_digest: str, end_tick: int,
    core: Sequence[BeliefAtom],
) -> str:
    payload = [
        run_id,
        codebook_digest,
        end_tick,
        [atom.canonical_payload() for atom in core],
    ]
    digest = hashlib.sha256(
        _canonical_json(payload).encode("utf-8")
    ).hexdigest()
    return f"ilc-{digest[:32]}"


def _intersect_sets[T](sets: Sequence[Set[T]]) -> frozenset[T]:
    if not sets:
        return frozenset()
    result: set[T] = set(sets[0])
    for item in sets[1:]:
        result &= item
        if not result:
            break
    return frozenset(result)


def _cluster_from_core(
    *,
    window: CompleteBeliefWindow,
    end: IdeologyBeliefBoundary,
    portfolios: Mapping[str, OwnerBeliefPortfolio],
    codebook_digest: str,
    core: tuple[BeliefAtom, ...],
    extent: frozenset[str],
) -> BeliefCluster:
    evidence: list[ClusterAtomEvidence] = []
    for atom in core:
        rows = [
            row
            for owner in sorted(extent)
            for row in portfolios[owner].rows
            if row.atom == atom
        ]
        evidence.append(ClusterAtomEvidence(atom=atom, rows=tuple(rows)))
    numerator = len(core) * len(extent)
    denominator = sum(
        len(portfolios[owner].unambiguous_atoms()) for owner in extent
    )
    return BeliefCluster(
        cluster_id=_cluster_id(
            run_id=end.run_id,
            codebook_digest=codebook_digest,
            end_tick=window.end_tick,
            core=core,
        ),
        window_start=window.start_tick,
        window_end=window.end_tick,
        core=core,
        evidence=tuple(evidence),
        owner_ids=tuple(sorted(extent)),
        atom_count=len(core),
        theme_count=len({atom.theme for atom in core}),
        owner_count=len(extent),
        coherence_numerator=numerator,
        coherence_denominator=denominator,
        coherence_milli=_ratio_milli(numerator, denominator),
        social=_social_panel(window=window, extent=extent),
    )


def detect_window_clusters(
    window: CompleteBeliefWindow,
) -> WindowClusters:
    """Detect exact overlapping cross-theme cores for one complete window.

    Pure and deterministic. Returns a known-empty result for a complete-empty
    window and an explicit coverage code for unobserved owners.
    """

    if type(window) is not CompleteBeliefWindow:
        raise IdeologyLikeClusterError("ideology_like_cluster_invalid_input")
    end, portfolios = _window_end_portfolios(window)
    living = end.living_owners
    observed = tuple(sorted(portfolios))
    coverage = _coverage(living, observed)
    contested_issue_count = sum(
        len(portfolio.contested_issues()) for portfolio in portfolios.values()
    )

    unambiguous = {
        owner: portfolio.unambiguous_atoms()
        for owner, portfolio in portfolios.items()
    }
    posting: dict[BeliefAtom, set[str]] = {}
    for owner, owner_atoms in unambiguous.items():
        for atom in owner_atoms:
            posting.setdefault(atom, set()).add(owner)
    atom_list = sorted(posting, key=lambda atom: atom.sort_key())

    seed_extents: dict[tuple[BeliefAtom, ...], frozenset[str]] = {}
    for index, first in enumerate(atom_list):
        first_themes = first.theme
        for second in atom_list[index + 1 :]:
            if second.theme == first_themes:
                continue
            shared = posting[first] & posting[second]
            if len(shared) < 2:
                continue
            extent = frozenset(shared)
            candidate_core = _intersect_sets(
                [unambiguous[owner] for owner in extent]
            )
            core = tuple(sorted(candidate_core, key=lambda atom: atom.sort_key()))
            if len(core) < 2 or len({atom.theme for atom in core}) < 2:
                continue
            seed_extents.setdefault(core, extent)

    clusters: list[BeliefCluster] = []
    for core, seed_extent in seed_extents.items():
        actual_extent: frozenset[str] = _intersect_sets(
            [posting[atom] for atom in core]
        )
        extent = actual_extent if actual_extent else seed_extent
        if len(extent) < 2:
            continue
        clusters.append(
            _cluster_from_core(
                window=window,
                end=end,
                portfolios=portfolios,
                codebook_digest=end.codebook_digest,
                core=core,
                extent=frozenset(extent),
            )
        )
    clusters.sort(key=lambda cluster: cluster.cluster_id)
    return WindowClusters(
        window_start=window.start_tick,
        window_end=window.end_tick,
        living_count=len(living),
        observed_count=len(observed),
        structure_coverage=coverage,
        contested_issue_count=contested_issue_count,
        clusters=tuple(clusters),
    )


def count_cluster_source_references(cluster: BeliefCluster) -> int:
    """Count owner-atom source references charged to report quotas."""
    if type(cluster) is not BeliefCluster:
        raise IdeologyLikeClusterError("ideology_like_cluster_invalid_input")
    return sum(len(item.rows) for item in cluster.evidence)


def validate_codebook_identity(
    window: CompleteBeliefWindow, codebook: BeliefThemeCodebook
) -> None:
    """Reject a window captured under a different codebook."""
    if type(codebook) is not BeliefThemeCodebook:
        raise IdeologyLikeClusterError("ideology_like_cluster_invalid_codebook")
    if any(
        boundary.codebook_digest != codebook.digest
        for boundary in window.boundaries
    ):
        raise IdeologyLikeClusterError(
            "ideology_like_cluster_codebook_mismatch"
        )
