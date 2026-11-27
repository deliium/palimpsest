"""Detached ideology-like systems report assembly.

Combines exact shared-core detection with delivery/uptake evidence, adjacent
window lineage, persistence, and change panels. Pure analysis over detached
DTOs; never feeds cognition, admission, or stop selectors.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import Final

from analysis.ideology_like_clusters import (
    CLUSTER_WINDOW_TICKS,
    MAX_CLUSTER_OBSERVATIONS,
    MAX_OWNER_ATOM_REFERENCES,
    BeliefCluster,
    WindowClusters,
    count_cluster_source_references,
    detect_window_clusters,
)
from simulation.ideology_belief_evidence import (
    BeliefAtom,
    CompleteBeliefWindow,
    DeliveryRow,
    IdeologyBeliefBoundary,
    IdeologyBeliefSeries,
    OwnerBeliefPortfolio,
)
from world.identifiers import require_exact_nonneg_int, require_stable_id

__all__ = [
    "IDEOLOGY_LIKE_SYSTEMS_FORMAT_VERSION",
    "ClusterReport",
    "IdeologyLikeSystemsError",
    "IdeologyLikeSystemsReport",
    "IssueValueReplacement",
    "PersistenceEpisode",
    "TransitionCensorRow",
    "TransitionRow",
    "TransmissionTotals",
    "WindowReport",
    "build_ideology_like_systems_report",
]

IDEOLOGY_LIKE_SYSTEMS_FORMAT_VERSION: Final[str] = (
    "ideology-like-systems-report-v1"
)

_PRECEDENCE: Final[Mapping[str, int]] = {
    "uptake_supported": 0,
    "unknown": 1,
    "right_censored": 2,
    "delivery_only": 3,
    "already_held": 4,
}
_OUT_OF_SCOPE: Final[str] = "out_of_scope"


class IdeologyLikeSystemsError(ValueError):
    """Fail-closed report input error with a stable reason code."""

    @property
    def reason_code(self) -> str:
        if not self.args:
            return "ideology_like_systems_invalid_input"
        return str(self.args[0])


def _canonical_json(payload: object) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _nonneg(name: str, value: object) -> int:
    try:
        return require_exact_nonneg_int(name, value)
    except ValueError as exc:
        raise IdeologyLikeSystemsError(
            "ideology_like_systems_invalid_input"
        ) from exc


def _milli(numerator: int, denominator: int) -> int | None:
    if denominator == 0:
        return None
    return (2000 * numerator + denominator) // (2 * denominator)


def _atom_key(atom: BeliefAtom) -> tuple[str, str, str]:
    return atom.sort_key()


@dataclass(frozen=True, slots=True)
class TransmissionTotals:
    """Window-local delivery/uptake counts after root-level deduplication."""

    supported: int
    delivery_only: int
    already_held: int
    unknown: int
    right_censored: int
    repeats: int
    relay_count: int
    uptake_rate_milli: int | None

    def __post_init__(self) -> None:
        for name in (
            "supported",
            "delivery_only",
            "already_held",
            "unknown",
            "right_censored",
            "repeats",
            "relay_count",
        ):
            object.__setattr__(self, name, _nonneg(name, getattr(self, name)))
        denominator = self.supported + self.delivery_only
        expected = _milli(self.supported, denominator)
        if self.uptake_rate_milli != expected and not (
            self.uptake_rate_milli is None and expected is None
        ):
            raise IdeologyLikeSystemsError(
                "ideology_like_systems_invalid_uptake"
            )

    @property
    def representatives(self) -> int:
        return (
            self.supported
            + self.delivery_only
            + self.already_held
            + self.unknown
            + self.right_censored
        )

    def __repr__(self) -> str:
        return (
            f"TransmissionTotals(supported={self.supported}, "
            f"delivery_only={self.delivery_only}, already_held={self.already_held}, "
            f"unknown={self.unknown}, right_censored={self.right_censored}, "
            f"repeats={self.repeats})"
        )


@dataclass(frozen=True, slots=True)
class ClusterReport:
    """One cluster with its window-local transmission interpretation."""

    cluster: BeliefCluster
    transmission: TransmissionTotals
    transmission_status: str
    episode_id: str | None = None
    persistence_count: int = 0
    persistence_span_ticks: int = 0
    start_censored: bool = False
    end_censored: bool = False

    def __post_init__(self) -> None:
        if type(self.cluster) is not BeliefCluster:
            raise IdeologyLikeSystemsError("ideology_like_systems_invalid_input")
        if type(self.transmission) is not TransmissionTotals:
            raise IdeologyLikeSystemsError("ideology_like_systems_invalid_input")
        if self.transmission_status not in {
            "transmission_observed",
            "unknown",
            "not_observed",
        }:
            raise IdeologyLikeSystemsError("ideology_like_systems_invalid_input")
        if self.episode_id is not None:
            object.__setattr__(
                self,
                "episode_id",
                require_stable_id("episode_id", self.episode_id),
            )
        for name in ("persistence_count", "persistence_span_ticks"):
            object.__setattr__(self, name, _nonneg(name, getattr(self, name)))
        if type(self.start_censored) is not bool or type(self.end_censored) is not bool:
            raise IdeologyLikeSystemsError("ideology_like_systems_invalid_input")
        if self.episode_id is None and (
            self.persistence_count != 0
            or self.persistence_span_ticks != 0
            or self.start_censored
            or self.end_censored
        ):
            raise IdeologyLikeSystemsError("ideology_like_systems_invalid_input")
        if self.episode_id is not None:
            if self.persistence_count < 1:
                raise IdeologyLikeSystemsError(
                    "ideology_like_systems_invalid_input"
                )
            if self.persistence_span_ticks != (
                CLUSTER_WINDOW_TICKS * self.persistence_count
            ):
                raise IdeologyLikeSystemsError(
                    "ideology_like_systems_invalid_input"
                )

    def __repr__(self) -> str:
        return (
            f"ClusterReport(cluster_id={self.cluster.cluster_id!r}, "
            f"status={self.transmission_status!r}, "
            f"episode_id={self.episode_id!r})"
        )


@dataclass(frozen=True, slots=True)
class IssueValueReplacement:
    """One same-issue value replacement between linked cores."""

    issue_id: str
    from_value_id: str
    to_value_id: str

    def __post_init__(self) -> None:
        for name in ("issue_id", "from_value_id", "to_value_id"):
            object.__setattr__(
                self, name, require_stable_id(name, getattr(self, name))
            )


@dataclass(frozen=True, slots=True)
class TransitionRow:
    """Adjacent-window core comparison or an explicit non-link reason."""

    from_window_end: int
    to_window_end: int
    from_cluster_id: str | None
    to_cluster_id: str | None
    kind: str
    common_atom_count: int
    union_atom_count: int
    jaccard_milli: int | None
    retained_atoms: tuple[BeliefAtom, ...] = ()
    added_atoms: tuple[BeliefAtom, ...] = ()
    dropped_atoms: tuple[BeliefAtom, ...] = ()
    issue_replacements: tuple[IssueValueReplacement, ...] = ()
    member_jaccard_numerator: int = 0
    member_jaccard_denominator: int = 0
    member_jaccard_milli: int | None = None
    joined_holders: tuple[str, ...] = ()
    left_holders: tuple[str, ...] = ()
    left_observed_population: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in (
            "from_window_end",
            "to_window_end",
            "common_atom_count",
            "union_atom_count",
            "member_jaccard_numerator",
            "member_jaccard_denominator",
        ):
            object.__setattr__(self, name, _nonneg(name, getattr(self, name)))
        if self.to_window_end - self.from_window_end != CLUSTER_WINDOW_TICKS:
            raise IdeologyLikeSystemsError(
                "ideology_like_systems_invalid_window"
            )
        if self.kind not in {
            "linked",
            "ambiguous",
            "no_matching_core",
            "newly_observed",
        }:
            raise IdeologyLikeSystemsError("ideology_like_systems_invalid_input")
        for name in ("from_cluster_id", "to_cluster_id"):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(
                    self, name, require_stable_id(name, value)
                )
        if self.kind == "linked":
            if self.from_cluster_id is None or self.to_cluster_id is None:
                raise IdeologyLikeSystemsError(
                    "ideology_like_systems_invalid_input"
                )
        expected = _milli(self.common_atom_count, self.union_atom_count)
        if self.jaccard_milli != expected and not (
            self.jaccard_milli is None and expected is None
        ):
            raise IdeologyLikeSystemsError(
                "ideology_like_systems_invalid_jaccard"
            )
        for name in ("retained_atoms", "added_atoms", "dropped_atoms"):
            value = tuple(getattr(self, name))
            if any(type(atom) is not BeliefAtom for atom in value):
                raise IdeologyLikeSystemsError(
                    "ideology_like_systems_invalid_input"
                )
            if value != tuple(
                sorted(value, key=lambda atom: atom.sort_key())
            ):
                raise IdeologyLikeSystemsError(
                    "ideology_like_systems_not_sorted"
                )
            object.__setattr__(self, name, value)
        replacements = tuple(self.issue_replacements)
        if any(not isinstance(item, IssueValueReplacement) for item in replacements):
            raise IdeologyLikeSystemsError("ideology_like_systems_invalid_input")
        object.__setattr__(
            self,
            "issue_replacements",
            tuple(
                sorted(
                    replacements,
                    key=lambda item: (
                        item.issue_id,
                        item.from_value_id,
                        item.to_value_id,
                    ),
                )
            ),
        )
        expected_member = _milli(
            self.member_jaccard_numerator, self.member_jaccard_denominator
        )
        if self.member_jaccard_milli != expected_member and not (
            self.member_jaccard_milli is None and expected_member is None
        ):
            raise IdeologyLikeSystemsError(
                "ideology_like_systems_invalid_jaccard"
            )
        for name in ("joined_holders", "left_holders", "left_observed_population"):
            value = tuple(getattr(self, name))
            if any(not isinstance(item, str) or not item for item in value):
                raise IdeologyLikeSystemsError(
                    "ideology_like_systems_invalid_input"
                )
            object.__setattr__(
                self, name, tuple(sorted(set(value)))
            )

    def __repr__(self) -> str:
        return (
            f"TransitionRow({self.from_window_end}->{self.to_window_end}, "
            f"kind={self.kind!r})"
        )


@dataclass(frozen=True, slots=True)
class TransitionCensorRow:
    """Explicit censoring instead of a fabricated lineage edge."""

    from_window_end: int
    to_window_end: int
    reason_code: str

    def __post_init__(self) -> None:
        for name in ("from_window_end", "to_window_end"):
            object.__setattr__(self, name, _nonneg(name, getattr(self, name)))
        object.__setattr__(
            self,
            "reason_code",
            require_stable_id("reason_code", self.reason_code),
        )


@dataclass(frozen=True, slots=True)
class PersistenceEpisode:
    """Forward-only chain of linked cluster observations."""

    episode_id: str
    cluster_ids: tuple[str, ...]
    start_window_end: int
    end_window_end: int
    count: int
    span_ticks: int
    start_censored: bool
    end_censored: bool

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "episode_id", require_stable_id("episode_id", self.episode_id)
        )
        cluster_ids = tuple(
            require_stable_id("cluster_id", item) for item in self.cluster_ids
        )
        if not cluster_ids:
            raise IdeologyLikeSystemsError("ideology_like_systems_invalid_input")
        if len(set(cluster_ids)) != len(cluster_ids):
            raise IdeologyLikeSystemsError(
                "ideology_like_systems_duplicate_key"
            )
        object.__setattr__(self, "cluster_ids", cluster_ids)
        for name in (
            "start_window_end",
            "end_window_end",
            "count",
            "span_ticks",
        ):
            object.__setattr__(self, name, _nonneg(name, getattr(self, name)))
        if self.count != len(cluster_ids):
            raise IdeologyLikeSystemsError("ideology_like_systems_invalid_input")
        if self.span_ticks != CLUSTER_WINDOW_TICKS * self.count:
            raise IdeologyLikeSystemsError("ideology_like_systems_invalid_input")
        if type(self.start_censored) is not bool or type(self.end_censored) is not bool:
            raise IdeologyLikeSystemsError("ideology_like_systems_invalid_input")


@dataclass(frozen=True, slots=True)
class WindowReport:
    """One analyzed window with clusters and window-level delivery totals."""

    window_start: int
    window_end: int
    structure_coverage: str
    living_count: int
    observed_count: int
    contested_issue_count: int
    totals: TransmissionTotals
    clusters: tuple[ClusterReport, ...]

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
            raise IdeologyLikeSystemsError(
                "ideology_like_systems_invalid_window"
            )
        if self.structure_coverage not in {"complete", "partial", "unavailable"}:
            raise IdeologyLikeSystemsError("ideology_like_systems_invalid_input")
        if type(self.totals) is not TransmissionTotals:
            raise IdeologyLikeSystemsError("ideology_like_systems_invalid_input")
        clusters = tuple(self.clusters)
        if any(type(cluster) is not ClusterReport for cluster in clusters):
            raise IdeologyLikeSystemsError("ideology_like_systems_invalid_input")
        if tuple(
            sorted(clusters, key=lambda item: item.cluster.cluster_id)
        ) != clusters:
            raise IdeologyLikeSystemsError("ideology_like_systems_not_sorted")
        object.__setattr__(self, "clusters", clusters)

    def __repr__(self) -> str:
        return (
            f"WindowReport([{self.window_start},{self.window_end}), "
            f"coverage={self.structure_coverage!r}, "
            f"clusters={len(self.clusters)})"
        )


@dataclass(frozen=True, slots=True)
class IdeologyLikeSystemsReport:
    """Typed in-process ideology-like systems report (no persistence)."""

    format_version: str
    run_id: str
    codebook_digest: str
    captured_prefix_ticks: int
    analyzed_prefix_ticks: int
    uncovered_tail_ticks: int
    coverage_status: str
    coverage_reason_codes: tuple[str, ...]
    windows: tuple[WindowReport, ...]
    transitions: tuple[TransitionRow, ...]
    censored_transitions: tuple[TransitionCensorRow, ...]
    persistence_episodes: tuple[PersistenceEpisode, ...]

    def __post_init__(self) -> None:
        if self.format_version != IDEOLOGY_LIKE_SYSTEMS_FORMAT_VERSION:
            raise IdeologyLikeSystemsError(
                "ideology_like_systems_invalid_version"
            )
        object.__setattr__(self, "run_id", require_stable_id("run_id", self.run_id))
        object.__setattr__(
            self,
            "codebook_digest",
            require_stable_id("codebook_digest", self.codebook_digest),
        )
        for name in (
            "captured_prefix_ticks",
            "analyzed_prefix_ticks",
            "uncovered_tail_ticks",
        ):
            object.__setattr__(self, name, _nonneg(name, getattr(self, name)))
        if self.coverage_status not in {"complete", "partial", "unavailable"}:
            raise IdeologyLikeSystemsError("ideology_like_systems_invalid_input")
        codes = tuple(
            require_stable_id("coverage_reason_code", code)
            for code in self.coverage_reason_codes
        )
        if len(set(codes)) != len(codes):
            raise IdeologyLikeSystemsError(
                "ideology_like_systems_duplicate_key"
            )
        windows = tuple(self.windows)
        if any(type(window) is not WindowReport for window in windows):
            raise IdeologyLikeSystemsError("ideology_like_systems_invalid_input")
        if tuple(sorted(windows, key=lambda item: item.window_start)) != windows:
            raise IdeologyLikeSystemsError("ideology_like_systems_not_sorted")
        transitions = tuple(self.transitions)
        if any(type(row) is not TransitionRow for row in transitions):
            raise IdeologyLikeSystemsError("ideology_like_systems_invalid_input")
        censored = tuple(self.censored_transitions)
        if any(type(row) is not TransitionCensorRow for row in censored):
            raise IdeologyLikeSystemsError("ideology_like_systems_invalid_input")
        episodes = tuple(self.persistence_episodes)
        if any(type(row) is not PersistenceEpisode for row in episodes):
            raise IdeologyLikeSystemsError("ideology_like_systems_invalid_input")
        object.__setattr__(self, "coverage_reason_codes", tuple(sorted(codes)))
        object.__setattr__(self, "windows", windows)
        object.__setattr__(
            self,
            "transitions",
            tuple(
                sorted(
                    transitions,
                    key=lambda row: (
                        row.from_window_end,
                        row.from_cluster_id or "",
                        row.to_cluster_id or "",
                        row.kind,
                    ),
                )
            ),
        )
        object.__setattr__(
            self,
            "censored_transitions",
            tuple(
                sorted(
                    censored,
                    key=lambda row: (row.from_window_end, row.to_window_end),
                )
            ),
        )
        object.__setattr__(
            self,
            "persistence_episodes",
            tuple(
                sorted(episodes, key=lambda row: (
                    row.start_window_end, row.episode_id
                ))
            ),
        )

    def __repr__(self) -> str:
        return (
            f"IdeologyLikeSystemsReport(run_id={self.run_id!r}, "
            f"windows={len(self.windows)}, transitions={len(self.transitions)}, "
            f"coverage={self.coverage_status!r})"
        )


@dataclass(frozen=True, slots=True)
class _Outcome:
    delivery: DeliveryRow
    atom: BeliefAtom
    status: str


def _portfolio(
    boundary: IdeologyBeliefBoundary, owner: str
) -> OwnerBeliefPortfolio | None:
    return boundary.portfolio(owner)


def _holds(portfolio: OwnerBeliefPortfolio, atom: BeliefAtom) -> bool:
    return any(row.atom == atom for row in portfolio.rows)


def _semantic_holds(portfolio: OwnerBeliefPortfolio, atom: BeliefAtom) -> bool:
    return any(
        row.atom == atom and row.source_kind == "semantic"
        for row in portfolio.rows
    )


def _contested(portfolio: OwnerBeliefPortfolio, atom: BeliefAtom) -> bool:
    return atom.issue_id in portfolio.contested_issues()


def _observed_owners(boundary: IdeologyBeliefBoundary) -> frozenset[str]:
    return frozenset(portfolio.owner_id for portfolio in boundary.portfolios)


def _is_living(boundary: IdeologyBeliefBoundary, owner: str) -> bool:
    return owner in boundary.living_owners


def _deliveries_by_event(
    series: IdeologyBeliefSeries,
) -> dict[str, DeliveryRow]:
    return {
        delivery.event_id: delivery
        for boundary in series.boundaries
        for delivery in boundary.deliveries
    }


def _witness_key(
    boundary_tick: int, owner: str, atom: BeliefAtom
) -> tuple[int, str, str, str, str]:
    return (boundary_tick, owner, *atom.sort_key())


def _witness_ambiguity(
    series: IdeologyBeliefSeries,
    deliveries: Mapping[str, DeliveryRow],
) -> dict[tuple[int, str, str, str, str], bool]:
    ambiguous: dict[tuple[int, str, str, str, str], bool] = {}
    for boundary in series.boundaries:
        for witness in boundary.activation_witnesses:
            key = _witness_key(
                boundary.boundary_tick, witness.owner_id, witness.atom
            )
            flag = witness.unresolved_support_count > 0
            roots: set[str] = set()
            for support in witness.supports:
                delivery = deliveries.get(support.event_id)
                if (
                    delivery is None
                    or delivery.sender_id != support.speaker_id
                    or delivery.recipient_id != witness.owner_id
                    or delivery.communication_id != support.communication_id
                    or delivery.declared_root != support.declared_root
                    or delivery.tick != support.source_tick
                ):
                    flag = True
                    continue
                roots.add(delivery.declared_root)
            if len(roots) > 1:
                flag = True
            ambiguous[key] = ambiguous.get(key, False) or flag
    return ambiguous


def _score_delivery(
    *,
    series: IdeologyBeliefSeries,
    delivery: DeliveryRow,
    atom: BeliefAtom,
    ambiguity: Mapping[tuple[int, str, str, str, str], bool],
) -> str:
    pre = series.boundary(delivery.tick)
    receiving = series.boundary(delivery.tick + 1)
    if pre is None or receiving is None:
        return "unknown"
    sender = delivery.sender_id
    recipient = delivery.recipient_id
    if (
        not _is_living(pre, sender)
        or not _is_living(pre, recipient)
        or not _is_living(receiving, recipient)
    ):
        return "unknown"
    sender_portfolio = _portfolio(pre, sender)
    if sender_portfolio is None:
        return "unknown"
    if _contested(sender_portfolio, atom):
        return "unknown"
    if not _semantic_holds(sender_portfolio, atom):
        if _holds(sender_portfolio, atom):
            return "unknown"
        return _OUT_OF_SCOPE
    pre_recipient = _portfolio(pre, recipient)
    receive_recipient = _portfolio(receiving, recipient)
    if pre_recipient is None or receive_recipient is None:
        return "unknown"
    if _contested(pre_recipient, atom) or _contested(receive_recipient, atom):
        return "unknown"
    if _semantic_holds(pre_recipient, atom) or _semantic_holds(
        receive_recipient, atom
    ):
        return "already_held"
    final = series.boundary(delivery.tick + 2)
    if final is None:
        return "right_censored"
    final_recipient = _portfolio(final, recipient)
    if final_recipient is None or not _is_living(final, recipient):
        return "unknown"
    if _contested(final_recipient, atom):
        return "unknown"
    key = _witness_key(final.boundary_tick, recipient, atom)
    matching_witnesses = [
        candidate
        for candidate in final.activation_witnesses
        if candidate.owner_id == recipient and candidate.atom == atom
    ]
    if len(matching_witnesses) > 1:
        return "unknown"
    if not matching_witnesses:
        if _semantic_holds(final_recipient, atom):
            return "unknown"
        return "delivery_only"
    if ambiguity.get(key, False):
        return "unknown"
    for witness in matching_witnesses:
        for support in witness.supports:
            if (
                support.event_id == delivery.event_id
                and support.speaker_id == sender
                and support.communication_id == delivery.communication_id
                and support.declared_root == delivery.declared_root
                and support.source_tick == delivery.tick
            ):
                return "uptake_supported"
    return "delivery_only"


def _score_outcomes(
    series: IdeologyBeliefSeries,
) -> tuple[_Outcome, ...]:
    deliveries = _deliveries_by_event(series)
    ambiguity = _witness_ambiguity(series, deliveries)
    outcomes: list[_Outcome] = []
    for boundary in series.boundaries:
        for delivery in boundary.deliveries:
            for atom in delivery.atoms:
                status = _score_delivery(
                    series=series,
                    delivery=delivery,
                    atom=atom,
                    ambiguity=ambiguity,
                )
                outcomes.append(
                    _Outcome(delivery=delivery, atom=atom, status=status)
                )
    outcomes.sort(
        key=lambda item: (
            item.delivery.tick,
            item.delivery.sequence,
            item.delivery.event_id,
            item.atom.sort_key(),
        )
    )
    return tuple(outcomes)


def _outcome_key(outcome: _Outcome) -> tuple[str, str, str, str, str]:
    return (
        outcome.delivery.recipient_id,
        *outcome.atom.sort_key(),
        outcome.delivery.declared_root,
    )


def _summarize(outcomes: Sequence[_Outcome]) -> TransmissionTotals:
    groups: dict[tuple[str, str, str, str, str], list[_Outcome]] = {}
    total = 0
    for outcome in outcomes:
        if outcome.status == _OUT_OF_SCOPE:
            continue
        total += 1
        groups.setdefault(_outcome_key(outcome), []).append(outcome)
    counts = {
        "uptake_supported": 0,
        "delivery_only": 0,
        "already_held": 0,
        "unknown": 0,
        "right_censored": 0,
    }
    relay_count = 0
    for group in groups.values():
        representative = min(
            group,
            key=lambda item: (
                _PRECEDENCE[item.status],
                item.delivery.tick,
                item.delivery.sequence,
                item.delivery.event_id,
            ),
        )
        counts[representative.status] += 1
        if representative.delivery.hop_count > 0:
            relay_count += 1
    representatives = len(groups)
    return TransmissionTotals(
        supported=counts["uptake_supported"],
        delivery_only=counts["delivery_only"],
        already_held=counts["already_held"],
        unknown=counts["unknown"],
        right_censored=counts["right_censored"],
        repeats=total - representatives,
        relay_count=relay_count,
        uptake_rate_milli=_milli(
            counts["uptake_supported"],
            counts["uptake_supported"] + counts["delivery_only"],
        ),
    )


def _window_outcomes(
    outcomes: Sequence[_Outcome], window: WindowClusters
) -> tuple[_Outcome, ...]:
    return tuple(
        outcome
        for outcome in outcomes
        if window.window_start <= outcome.delivery.tick < window.window_end
    )


def _cluster_outcomes(
    outcomes: Sequence[_Outcome], cluster: BeliefCluster
) -> tuple[_Outcome, ...]:
    core = set(cluster.core)
    extent = set(cluster.owner_ids)
    return tuple(
        outcome
        for outcome in outcomes
        if outcome.atom in core
        and outcome.delivery.sender_id in extent
        and outcome.delivery.recipient_id in extent
    )


def _cluster_status(
    *,
    totals: TransmissionTotals,
    window: WindowClusters,
    cluster: BeliefCluster,
    end: IdeologyBeliefBoundary,
) -> str:
    if totals.supported > 0:
        return "transmission_observed"
    end_observed = _observed_owners(end)
    missing_member = any(owner not in end_observed for owner in cluster.owner_ids)
    legacy_only = any(
        all(row.source_kind == "legacy" for row in item.rows)
        for item in cluster.evidence
    )
    if (
        totals.unknown > 0
        or totals.right_censored > 0
        or window.structure_coverage != "complete"
        or missing_member
        or legacy_only
    ):
        return "unknown"
    return "not_observed"


def _jaccard(
    left: Sequence[BeliefAtom], right: Sequence[BeliefAtom]
) -> tuple[int, int, tuple[BeliefAtom, ...]]:
    left_set = set(left)
    right_set = set(right)
    common = left_set & right_set
    union = left_set | right_set
    return (
        len(common),
        len(union),
        tuple(sorted(common, key=lambda atom: atom.sort_key())),
    )


def _best_ratio(
    source: BeliefCluster, candidates: Sequence[BeliefCluster]
) -> tuple[int, list[tuple[BeliefCluster, int, int]]]:
    best_common = 0
    best_union = 0
    best: list[tuple[BeliefCluster, int, int]] = []
    for candidate in candidates:
        common, union, _ = _jaccard(source.core, candidate.core)
        if common == 0:
            continue
        if best_common == 0 or common * best_union > best_common * union:
            best_common, best_union = common, union
            best = [(candidate, common, union)]
        elif common * best_union == best_common * union:
            best.append((candidate, common, union))
    return best_common, best


def _is_reciprocal(
    *, source: BeliefCluster, target: BeliefCluster, sources: Sequence[BeliefCluster]
) -> bool:
    best_common, best = _best_ratio(target, sources)
    if best_common == 0 or len(best) != 1:
        return False
    return best[0][0].cluster_id == source.cluster_id


def _match_transitions(
    previous: WindowReport,
    current: WindowReport,
    *,
    previous_clusters: Sequence[BeliefCluster],
    current_clusters: Sequence[BeliefCluster],
    end: IdeologyBeliefBoundary,
) -> list[TransitionRow]:
    rows: list[TransitionRow] = []
    matched_targets: set[str] = set()
    for source in previous_clusters:
        best_common, best = _best_ratio(source, current_clusters)
        if not best or best_common * 2 < best[0][2]:
            rows.append(
                TransitionRow(
                    from_window_end=previous.window_end,
                    to_window_end=current.window_end,
                    from_cluster_id=source.cluster_id,
                    to_cluster_id=None,
                    kind="no_matching_core",
                    common_atom_count=0,
                    union_atom_count=len(set(source.core)),
                    jaccard_milli=_milli(0, len(set(source.core))),
                )
            )
            continue
        if len(best) > 1:
            rows.append(
                TransitionRow(
                    from_window_end=previous.window_end,
                    to_window_end=current.window_end,
                    from_cluster_id=source.cluster_id,
                    to_cluster_id=None,
                    kind="ambiguous",
                    common_atom_count=best_common,
                    union_atom_count=best[0][2],
                    jaccard_milli=_milli(best_common, best[0][2]),
                )
            )
            continue
        target, common, union = best[0]
        if not _is_reciprocal(
            source=source,
            target=target,
            sources=previous_clusters,
        ):
            rows.append(
                TransitionRow(
                    from_window_end=previous.window_end,
                    to_window_end=current.window_end,
                    from_cluster_id=source.cluster_id,
                    to_cluster_id=target.cluster_id,
                    kind="ambiguous",
                    common_atom_count=common,
                    union_atom_count=union,
                    jaccard_milli=_milli(common, union),
                )
            )
            continue
        matched_targets.add(target.cluster_id)
        source_core = set(source.core)
        target_core = set(target.core)
        retained = tuple(
            sorted(source_core & target_core, key=lambda atom: atom.sort_key())
        )
        added = tuple(
            sorted(target_core - source_core, key=lambda atom: atom.sort_key())
        )
        dropped = tuple(
            sorted(source_core - target_core, key=lambda atom: atom.sort_key())
        )
        replacements: list[IssueValueReplacement] = []
        source_by_issue = {atom.issue_id: atom.value_id for atom in source.core}
        target_by_issue = {atom.issue_id: atom.value_id for atom in target.core}
        for issue in sorted(source_by_issue.keys() & target_by_issue.keys()):
            if source_by_issue[issue] != target_by_issue[issue]:
                replacements.append(
                    IssueValueReplacement(
                        issue_id=issue,
                        from_value_id=source_by_issue[issue],
                        to_value_id=target_by_issue[issue],
                    )
                )
        source_members = set(source.owner_ids)
        target_members = set(target.owner_ids)
        joined = tuple(sorted(target_members - source_members))
        left = tuple(sorted(source_members - target_members))
        observed_end = _observed_owners(end)
        left_population = tuple(
            owner for owner in left if owner not in observed_end
        )
        member_common = len(source_members & target_members)
        member_union = len(source_members | target_members)
        rows.append(
            TransitionRow(
                from_window_end=previous.window_end,
                to_window_end=current.window_end,
                from_cluster_id=source.cluster_id,
                to_cluster_id=target.cluster_id,
                kind="linked",
                common_atom_count=common,
                union_atom_count=union,
                jaccard_milli=_milli(common, union),
                retained_atoms=retained,
                added_atoms=added,
                dropped_atoms=dropped,
                issue_replacements=tuple(replacements),
                member_jaccard_numerator=member_common,
                member_jaccard_denominator=member_union,
                member_jaccard_milli=_milli(member_common, member_union),
                joined_holders=joined,
                left_holders=left,
                left_observed_population=left_population,
            )
        )
    for cluster in current_clusters:
        if cluster.cluster_id in matched_targets:
            continue
        rows.append(
            TransitionRow(
                from_window_end=previous.window_end,
                to_window_end=current.window_end,
                from_cluster_id=None,
                to_cluster_id=cluster.cluster_id,
                kind="newly_observed",
                common_atom_count=0,
                union_atom_count=len(set(cluster.core)),
                jaccard_milli=_milli(0, len(set(cluster.core))),
            )
        )
    return rows


def _episode_id(
    *, run_id: str, codebook_digest: str, first_cluster_id: str,
    start_window_end: int,
) -> str:
    payload = [run_id, codebook_digest, first_cluster_id, start_window_end]
    digest = hashlib.sha256(
        _canonical_json(payload).encode("utf-8")
    ).hexdigest()
    return f"ile-{digest[:32]}"


def build_ideology_like_systems_report(
    inputs: IdeologyBeliefSeries,
) -> IdeologyLikeSystemsReport:
    """Build the detached report from one contiguous captured prefix."""

    if type(inputs) is not IdeologyBeliefSeries:
        raise IdeologyLikeSystemsError("ideology_like_systems_invalid_input")
    end_tick = inputs.end_tick
    starts = list(range(0, max(0, end_tick - 31), CLUSTER_WINDOW_TICKS))
    coverage_reasons: set[str] = set()
    if inputs.seal_reason is not None:
        coverage_reasons.add(inputs.seal_reason)
    windows: list[WindowReport] = []
    cluster_count = 0
    source_reference_count = 0
    analyzed_end = 0
    analyzed: list[WindowClusters] = []
    for start in starts:
        window = CompleteBeliefWindow(
            boundaries=tuple(inputs.boundaries[start : start + 33])
        )
        detected = detect_window_clusters(window)
        window_references = sum(
            count_cluster_source_references(cluster)
            for cluster in detected.clusters
        )
        if (
            cluster_count + len(detected.clusters) > MAX_CLUSTER_OBSERVATIONS
            or source_reference_count + window_references
            > MAX_OWNER_ATOM_REFERENCES
        ):
            coverage_reasons.add("analysis_cap")
            break
        cluster_count += len(detected.clusters)
        source_reference_count += window_references
        analyzed.append(detected)
        analyzed_end = detected.window_end

    outcomes = _score_outcomes(inputs)

    for detected in analyzed:
        window_outcomes = _window_outcomes(outcomes, detected)
        totals = _summarize(window_outcomes)
        end = inputs.boundaries[detected.window_end]
        cluster_reports: list[ClusterReport] = []
        for cluster in detected.clusters:
            cluster_totals = _summarize(
                _cluster_outcomes(window_outcomes, cluster)
            )
            cluster_reports.append(
                ClusterReport(
                    cluster=cluster,
                    transmission=cluster_totals,
                    transmission_status=_cluster_status(
                        totals=cluster_totals,
                        window=detected,
                        cluster=cluster,
                        end=end,
                    ),
                )
            )
        cluster_reports.sort(
            key=lambda item: item.cluster.cluster_id
        )
        windows.append(
            WindowReport(
                window_start=detected.window_start,
                window_end=detected.window_end,
                structure_coverage=detected.structure_coverage,
                living_count=detected.living_count,
                observed_count=detected.observed_count,
                contested_issue_count=detected.contested_issue_count,
                totals=totals,
                clusters=tuple(cluster_reports),
            )
        )
        if detected.structure_coverage != "complete":
            coverage_reasons.add("structure_partial")

    transitions: list[TransitionRow] = []
    censored: list[TransitionCensorRow] = []
    episode_rows: list[PersistenceEpisode] = []
    if not windows:
        coverage_reasons.add("no_complete_window")
        return IdeologyLikeSystemsReport(
            format_version=IDEOLOGY_LIKE_SYSTEMS_FORMAT_VERSION,
            run_id=inputs.run_id,
            codebook_digest=inputs.codebook_digest,
            captured_prefix_ticks=end_tick,
            analyzed_prefix_ticks=0,
            uncovered_tail_ticks=end_tick % CLUSTER_WINDOW_TICKS,
            coverage_status="unavailable",
            coverage_reason_codes=tuple(coverage_reasons),
            windows=(),
            transitions=(),
            censored_transitions=(),
            persistence_episodes=(),
        )

    for previous, current in pairwise(windows):
        if previous.window_end != current.window_start:
            censored.append(
                TransitionCensorRow(
                    from_window_end=previous.window_end,
                    to_window_end=current.window_start,
                    reason_code="sequence_gap",
                )
            )
            continue
        if (
            previous.structure_coverage != "complete"
            or current.structure_coverage != "complete"
        ):
            censored.append(
                TransitionCensorRow(
                    from_window_end=previous.window_end,
                    to_window_end=current.window_end,
                    reason_code="structure_incomplete",
                )
            )
            continue
        previous_clusters = [
            report.cluster for report in previous.clusters
        ]
        current_clusters = [report.cluster for report in current.clusters]
        transitions.extend(
            _match_transitions(
                previous,
                current,
                previous_clusters=previous_clusters,
                current_clusters=current_clusters,
                end=inputs.boundaries[current.window_end],
            )
        )

    linked_incoming = {
        row.to_cluster_id: row.from_cluster_id
        for row in transitions
        if row.kind == "linked"
        and row.to_cluster_id is not None
        and row.from_cluster_id is not None
    }
    cluster_episode: dict[str, str] = {}
    episode_members: dict[str, list[str]] = {}
    episode_start: dict[str, int] = {}
    episode_start_window: dict[str, int] = {}
    window_index = {window.window_end: index for index, window in enumerate(windows)}
    for index, window_report in enumerate(windows):
        for report in window_report.clusters:
            cluster_id = report.cluster.cluster_id
            incoming = linked_incoming.get(cluster_id)
            episode_id = None if incoming is None else cluster_episode.get(incoming)
            if episode_id is None:
                episode_id = _episode_id(
                    run_id=inputs.run_id,
                    codebook_digest=inputs.codebook_digest,
                    first_cluster_id=cluster_id,
                    start_window_end=window_report.window_end,
                )
                episode_start[episode_id] = window_report.window_end
                episode_start_window[episode_id] = index
                episode_members[episode_id] = []
            cluster_episode[cluster_id] = episode_id
            episode_members[episode_id].append(cluster_id)

    for episode_id, members in episode_members.items():
        start_window_end = episode_start[episode_id]
        start_index = episode_start_window[episode_id]
        end_window_end = start_window_end + CLUSTER_WINDOW_TICKS * (
            len(members) - 1
        )
        end_index = window_index[end_window_end]
        episode_rows.append(
            PersistenceEpisode(
                episode_id=episode_id,
                cluster_ids=tuple(members),
                start_window_end=start_window_end,
                end_window_end=end_window_end,
                count=len(members),
                span_ticks=CLUSTER_WINDOW_TICKS * len(members),
                start_censored=(start_index == 0)
                or (
                    windows[start_index - 1].window_end
                    != start_window_end
                )
                or (
                    windows[start_index - 1].structure_coverage != "complete"
                ),
                end_censored=(end_index == len(windows) - 1)
                or (
                    end_index + 1 < len(windows)
                    and windows[end_index + 1].window_end
                    != end_window_end + CLUSTER_WINDOW_TICKS
                )
                or (
                    end_index + 1 < len(windows)
                    and windows[end_index + 1].structure_coverage != "complete"
                ),
            )
        )

    episode_by_id = {row.episode_id: row for row in episode_rows}
    updated_windows: list[WindowReport] = []
    for window_report in windows:
        updated_clusters: list[ClusterReport] = []
        for report in window_report.clusters:
            episode_id = cluster_episode.get(report.cluster.cluster_id)
            if episode_id is None:
                updated_clusters.append(report)
                continue
            episode = episode_by_id[episode_id]
            updated_clusters.append(
                replace(
                    report,
                    episode_id=episode_id,
                    persistence_count=episode.count,
                    persistence_span_ticks=episode.span_ticks,
                    start_censored=episode.start_censored,
                    end_censored=episode.end_censored,
                )
            )
        updated_windows.append(
            replace(window_report, clusters=tuple(updated_clusters))
        )

    coverage_status = "complete"
    if coverage_reasons or any(
        window.structure_coverage != "complete" for window in windows
    ):
        coverage_status = "partial"
    return IdeologyLikeSystemsReport(
        format_version=IDEOLOGY_LIKE_SYSTEMS_FORMAT_VERSION,
        run_id=inputs.run_id,
        codebook_digest=inputs.codebook_digest,
        captured_prefix_ticks=end_tick,
        analyzed_prefix_ticks=analyzed_end,
        uncovered_tail_ticks=end_tick % CLUSTER_WINDOW_TICKS,
        coverage_status=coverage_status,
        coverage_reason_codes=tuple(coverage_reasons),
        windows=tuple(updated_windows),
        transitions=tuple(transitions),
        censored_transitions=tuple(censored),
        persistence_episodes=tuple(episode_rows),
    )
