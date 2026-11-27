"""Detached evaluation of explicit religion-like research profiles.

Pure analysis over finalized boundary evidence. A match is a result under one
named researcher profile and one complete 32-tick window; there is no default
classifier, universal score, population label, or religion prediction.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from simulation.religion_like_evidence import (
    CodedEvidenceRow,
    OwnerLaneCoverage,
    ReligionLikeBoundary,
    ReligionLikeProfile,
    ReligionLikeSeries,
    ReligionLikeStudy,
)

__all__ = [
    "MAX_PATTERN_VARIANTS",
    "RELIGION_LIKE_REPORT_VERSION",
    "RELIGION_LIKE_WINDOW_TICKS",
    "PatternSupport",
    "PatternVariant",
    "ProfileWindow",
    "ReligionLikeReportError",
    "ReligionLikeSystemsReport",
    "RitualWindowCoverage",
    "build_religion_like_systems_report",
]

RELIGION_LIKE_REPORT_VERSION: Final[str] = "religion-like-systems-report-v1"
RELIGION_LIKE_WINDOW_TICKS: Final[int] = 32
MAX_PATTERN_VARIANTS: Final[int] = 8_192

_OUTCOMES: Final[frozenset[str]] = frozenset(
    {
        "matched",
        "insufficient_coverage",
        "not_matched_in_retained_evidence",
    }
)


class ReligionLikeReportError(ValueError):
    """Fail-closed analysis error with a stable, content-free reason code."""

    @property
    def reason_code(self) -> str:
        if not self.args:
            return "religion_like_report_invalid_input"
        return str(self.args[0])


def _fail(code: str) -> None:
    raise ReligionLikeReportError(code)


def _canonical_json(payload: object) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _nonneg(name: str, value: object) -> int:
    if type(value) is not int or isinstance(value, bool) or value < 0:
        _fail("religion_like_report_invalid_input")
    assert type(value) is int
    return value


def _milli(numerator: int, denominator: int) -> int | None:
    if denominator <= 0:
        return None
    return (numerator * 1_000) // denominator


@dataclass(frozen=True, slots=True)
class PatternSupport:
    """Counts for one coded atom before whole-profile qualification."""

    profile_id: str
    lane: str
    selector_id: str
    total_positive_owners: int
    complete_case_positive_owners: int
    eligible_owners: int
    complete_case_owners: int
    complete_case_fraction_milli: int | None

    def __post_init__(self) -> None:
        for name in (
            "total_positive_owners",
            "complete_case_positive_owners",
            "eligible_owners",
            "complete_case_owners",
        ):
            object.__setattr__(self, name, _nonneg(name, getattr(self, name)))
        if self.complete_case_positive_owners > self.complete_case_owners:
            _fail("religion_like_report_invalid_support")
        if self.complete_case_fraction_milli is not None:
            _nonneg(
                "complete_case_fraction_milli",
                self.complete_case_fraction_milli,
            )

    def sort_key(self) -> tuple[str, str, str]:
        return (self.lane, self.selector_id, self.profile_id)

    def __repr__(self) -> str:
        return (
            f"PatternSupport(profile_id={self.profile_id!r}, "
            f"lane={self.lane!r}, selector_id={self.selector_id!r}, "
            f"positive={self.total_positive_owners})"
        )


@dataclass(frozen=True, slots=True)
class PatternVariant:
    """One exact endpoint signature retained for one window and profile."""

    node_id: str
    profile_id: str
    start_tick: int
    end_tick: int
    signature: tuple[tuple[str, str], ...]
    owner_ids: tuple[str, ...]
    evidence: tuple[CodedEvidenceRow, ...]
    status: str

    def __post_init__(self) -> None:
        if not isinstance(self.node_id, str) or not self.node_id.startswith(
            "rls-"
        ):
            _fail("religion_like_report_invalid_node")
        if self.status not in {"qualified", "below_owner_threshold"}:
            _fail("religion_like_report_invalid_node")
        _nonneg("start_tick", self.start_tick)
        _nonneg("end_tick", self.end_tick)
        if self.end_tick - self.start_tick != RELIGION_LIKE_WINDOW_TICKS:
            _fail("religion_like_report_invalid_window")
        owners = tuple(sorted(self.owner_ids))
        if len(set(owners)) != len(owners):
            _fail("religion_like_report_invalid_node")
        signature = tuple(sorted(self.signature))
        if len(set(signature)) != len(signature):
            _fail("religion_like_report_invalid_node")
        evidence = tuple(sorted(self.evidence, key=lambda row: row.sort_key()))
        object.__setattr__(self, "signature", signature)
        object.__setattr__(self, "owner_ids", owners)
        object.__setattr__(self, "evidence", evidence)

    @property
    def owner_count(self) -> int:
        return len(self.owner_ids)

    def sort_key(self) -> tuple[str, int, tuple[tuple[str, str], ...]]:
        return (self.profile_id, self.start_tick, self.signature)

    def canonical_payload(self) -> dict[str, object]:
        return {
            "node_id": self.node_id,
            "profile_id": self.profile_id,
            "start_tick": self.start_tick,
            "end_tick": self.end_tick,
            "signature": [list(atom) for atom in self.signature],
            "owner_ids": list(self.owner_ids),
            "status": self.status,
        }

    def __repr__(self) -> str:
        return (
            f"PatternVariant(node_id={self.node_id[:12]!r}, "
            f"profile_id={self.profile_id!r}, start={self.start_tick}, "
            f"owners={len(self.owner_ids)}, status={self.status!r})"
        )


@dataclass(frozen=True, slots=True)
class RitualWindowCoverage:
    """Per-owner ritual ledger status counts inside one window."""

    owner_id: str
    observed_retained: int
    partial_retained: int
    unavailable: int
    missing: int

    def __post_init__(self) -> None:
        for name in (
            "observed_retained",
            "partial_retained",
            "unavailable",
            "missing",
        ):
            object.__setattr__(self, name, _nonneg(name, getattr(self, name)))

    def sort_key(self) -> str:
        return self.owner_id


@dataclass(frozen=True, slots=True)
class ProfileWindow:
    """One profile evaluated against one complete 32-tick window."""

    profile_id: str
    start_tick: int
    end_tick: int
    endpoint_owner_ids: tuple[str, ...]
    excluded_earlier_owners: int
    outcome: str
    coverage_complete: bool
    coverage_reason_codes: tuple[str, ...]
    lane_status_counts: tuple[tuple[str, str, int], ...]
    ritual_owner_status: tuple[RitualWindowCoverage, ...]
    atom_support: tuple[PatternSupport, ...]
    variants: tuple[PatternVariant, ...]

    def __post_init__(self) -> None:
        if self.outcome not in _OUTCOMES:
            _fail("religion_like_report_invalid_outcome")
        _nonneg("start_tick", self.start_tick)
        _nonneg("end_tick", self.end_tick)
        if self.end_tick - self.start_tick != RELIGION_LIKE_WINDOW_TICKS:
            _fail("religion_like_report_invalid_window")
        if type(self.coverage_complete) is not bool:
            _fail("religion_like_report_invalid_input")
        _nonneg("excluded_earlier_owners", self.excluded_earlier_owners)
        owners = tuple(sorted(self.endpoint_owner_ids))
        if len(set(owners)) != len(owners):
            _fail("religion_like_report_invalid_input")
        atom_support = tuple(
            sorted(self.atom_support, key=lambda item: item.sort_key())
        )
        variants = tuple(
            sorted(self.variants, key=lambda item: item.sort_key())
        )
        object.__setattr__(self, "endpoint_owner_ids", owners)
        object.__setattr__(
            self,
            "coverage_reason_codes",
            tuple(sorted(set(self.coverage_reason_codes))),
        )
        object.__setattr__(
            self,
            "lane_status_counts",
            tuple(sorted(self.lane_status_counts)),
        )
        object.__setattr__(
            self,
            "ritual_owner_status",
            tuple(
                sorted(self.ritual_owner_status, key=lambda item: item.sort_key())
            ),
        )
        object.__setattr__(self, "atom_support", atom_support)
        object.__setattr__(self, "variants", variants)

    @property
    def qualified_variants(self) -> tuple[PatternVariant, ...]:
        return tuple(
            variant
            for variant in self.variants
            if variant.status == "qualified"
        )

    def canonical_payload(self) -> dict[str, object]:
        return {
            "profile_id": self.profile_id,
            "start_tick": self.start_tick,
            "end_tick": self.end_tick,
            "endpoint_owner_ids": list(self.endpoint_owner_ids),
            "excluded_earlier_owners": self.excluded_earlier_owners,
            "outcome": self.outcome,
            "coverage_complete": self.coverage_complete,
            "coverage_reason_codes": list(self.coverage_reason_codes),
            "lane_status_counts": [list(entry) for entry in self.lane_status_counts],
            "atom_support": [
                {
                    "lane": support.lane,
                    "selector_id": support.selector_id,
                    "total_positive_owners": support.total_positive_owners,
                    "complete_case_positive_owners": (
                        support.complete_case_positive_owners
                    ),
                    "eligible_owners": support.eligible_owners,
                    "complete_case_owners": support.complete_case_owners,
                    "complete_case_fraction_milli": (
                        support.complete_case_fraction_milli
                    ),
                }
                for support in self.atom_support
            ],
            "variants": [
                variant.canonical_payload() for variant in self.variants
            ],
        }

    def __repr__(self) -> str:
        return (
            f"ProfileWindow(profile_id={self.profile_id!r}, "
            f"window=({self.start_tick},{self.end_tick}), "
            f"outcome={self.outcome!r}, "
            f"variants={len(self.variants)})"
        )


@dataclass(frozen=True, slots=True)
class ReligionLikeSystemsReport:
    """Detached profile, variation and lineage report for one run prefix."""

    run_id: str
    study_digest: str
    final_committed_tick: int
    last_boundary_tick: int
    trailing_ticks: int
    seal_reason: str | None
    coverage_status: str
    coverage_reason_codes: tuple[str, ...]
    profile_windows: tuple[ProfileWindow, ...]
    lineage_panels: tuple[object, ...]
    version: str = RELIGION_LIKE_REPORT_VERSION

    def __post_init__(self) -> None:
        if self.version != RELIGION_LIKE_REPORT_VERSION:
            _fail("religion_like_report_invalid_version")
        for name in (
            "final_committed_tick",
            "last_boundary_tick",
            "trailing_ticks",
        ):
            object.__setattr__(self, name, _nonneg(name, getattr(self, name)))
        if self.coverage_status not in {
            "complete",
            "partial",
            "unavailable",
        }:
            _fail("religion_like_report_invalid_coverage")
        windows = tuple(
            sorted(
                self.profile_windows,
                key=lambda item: (item.profile_id, item.start_tick),
            )
        )
        if not windows:
            _fail("religion_like_no_complete_window")
        panels = tuple(
            sorted(
                self.lineage_panels,
                key=lambda item: getattr(item, "profile_id", ""),
            )
        )
        object.__setattr__(
            self,
            "coverage_reason_codes",
            tuple(sorted(set(self.coverage_reason_codes))),
        )
        object.__setattr__(self, "profile_windows", windows)
        object.__setattr__(self, "lineage_panels", panels)

    def window(
        self, profile_id: str, start_tick: int
    ) -> ProfileWindow | None:
        for window in self.profile_windows:
            if (
                window.profile_id == profile_id
                and window.start_tick == start_tick
            ):
                return window
        return None

    def __repr__(self) -> str:
        return (
            f"ReligionLikeSystemsReport(run_id={self.run_id!r}, "
            f"windows={len(self.profile_windows)}, "
            f"panels={len(self.lineage_panels)}, "
            f"coverage={self.coverage_status!r})"
        )


def _profile_lanes(
    profile: ReligionLikeProfile, study: ReligionLikeStudy
) -> tuple[str, ...]:
    lanes = {
        selector.lane
        for selector_id in profile.selector_ids
        if (selector := study.selector(selector_id)) is not None
    }
    return tuple(sorted(lanes))


def _window_node_id(
    *,
    run_id: str,
    study_digest: str,
    profile_id: str,
    start_tick: int,
    end_tick: int,
    signature: tuple[tuple[str, str], ...],
) -> str:
    payload = {
        "kind": "religion-like-node-v1",
        "run_id": run_id,
        "study_digest": study_digest,
        "profile_id": profile_id,
        "start": start_tick,
        "end": end_tick,
        "signature": [list(atom) for atom in signature],
    }
    digest = hashlib.sha256(
        _canonical_json(payload).encode("utf-8")
    ).hexdigest()
    return f"rls-{digest}"


def _earliest_ritual_ticks(
    boundaries: Sequence[ReligionLikeBoundary],
    *,
    end_tick: int,
) -> dict[tuple[str, str, str, str], int]:
    earliest: dict[tuple[str, str, str, str], int] = {}
    for boundary in boundaries[: end_tick + 1]:
        for row in boundary.rows:
            if row.lane != "rituals":
                continue
            for tick, lineage_ref in row.observation_witnesses:
                key = (
                    row.owner_id,
                    row.source_ref.run_id,
                    row.source_ref.native_id,
                    lineage_ref,
                )
                previous = earliest.get(key)
                if previous is None or tick < previous:
                    earliest[key] = tick
    return earliest


def _ritual_qualifies(
    row: CodedEvidenceRow,
    earliest: Mapping[tuple[str, str, str, str], int],
    *,
    start_tick: int,
    end_tick: int,
    min_ticks: int,
) -> bool:
    ticks: set[int] = set()
    for _, lineage_ref in row.observation_witnesses:
        tick = earliest.get(
            (
                row.owner_id,
                row.source_ref.run_id,
                row.source_ref.native_id,
                lineage_ref,
            )
        )
        if tick is not None and start_tick <= tick < end_tick:
            ticks.add(tick)
    return len(ticks) >= min_ticks


def _coverage(
    boundary: ReligionLikeBoundary, owner_id: str, lane: str
) -> OwnerLaneCoverage | None:
    return boundary.coverage_for(owner_id, lane)


def _lane_complete(
    boundaries: Sequence[ReligionLikeBoundary],
    *,
    owner_id: str,
    lane: str,
    start_tick: int,
    end_tick: int,
    endpoint_owners: frozenset[str],
) -> tuple[bool, set[str]]:
    reasons: set[str] = set()
    endpoint = boundaries[end_tick]
    entry = _coverage(endpoint, owner_id, lane)
    if entry is None:
        reasons.add("coverage_missing")
        return False, reasons
    if entry.status != "observed_retained":
        reasons.add(_coverage_reason(entry))
        return False, reasons
    if lane != "rituals":
        return True, reasons
    for tick in range(start_tick + 1, end_tick + 1):
        boundary = boundaries[tick]
        if owner_id not in boundary.living_owners:
            continue
        if owner_id not in endpoint_owners:
            continue
        row = boundary.coverage_for(owner_id, lane)
        if row is None:
            reasons.add("ritual_coverage_missing")
            continue
        if row.status != "observed_retained":
            reasons.add(_coverage_reason(row))
    return len(reasons) == 0, reasons


def _coverage_reason(entry: OwnerLaneCoverage) -> str:
    if entry.status == "partial_retained":
        return "partial_retained_evidence"
    return f"unavailable_{entry.reason_code or 'source'}"


def _atom_support(
    *,
    profile: ReligionLikeProfile,
    study: ReligionLikeStudy,
    endpoint_rows: Mapping[str, tuple[CodedEvidenceRow, ...]],
    complete_by_owner_lane: Mapping[tuple[str, str], bool],
    eligible_by_owner_lane: Mapping[tuple[str, str], bool],
    endpoint_owners: tuple[str, ...],
) -> tuple[PatternSupport, ...]:
    supports: list[PatternSupport] = []
    for selector_id in profile.selector_ids:
        selector = study.selector(selector_id)
        if selector is None:
            continue
        positive: list[str] = []
        for owner_id in endpoint_owners:
            if any(
                row.selector_id == selector_id
                for row in endpoint_rows[owner_id]
                if row.lane == selector.lane
            ):
                positive.append(owner_id)
        complete = [
            owner
            for owner in positive
            if complete_by_owner_lane.get((owner, selector.lane), False)
        ]
        complete_owners = sum(
            1
            for owner in endpoint_owners
            if complete_by_owner_lane.get((owner, selector.lane), False)
        )
        eligible_owners = sum(
            1
            for owner in endpoint_owners
            if eligible_by_owner_lane.get((owner, selector.lane), False)
        )
        supports.append(
            PatternSupport(
                profile_id=profile.profile_id,
                lane=selector.lane,
                selector_id=selector_id,
                total_positive_owners=len(positive),
                complete_case_positive_owners=len(complete),
                eligible_owners=eligible_owners,
                complete_case_owners=complete_owners,
                complete_case_fraction_milli=_milli(
                    len(complete), complete_owners
                ),
            )
        )
    return tuple(supports)


def _evaluate_window(
    boundaries: Sequence[ReligionLikeBoundary],
    *,
    profile: ReligionLikeProfile,
    study: ReligionLikeStudy,
    start_tick: int,
    end_tick: int,
) -> ProfileWindow:
    endpoint = boundaries[end_tick]
    endpoint_owners = endpoint.living_owners
    endpoint_set = frozenset(endpoint_owners)
    earlier = sum(
        1
        for owner in boundaries[start_tick].living_owners
        if owner not in endpoint_set
    )
    lanes = _profile_lanes(profile, study)
    selectors = set(profile.selector_ids)
    earliest = _earliest_ritual_ticks(boundaries, end_tick=end_tick)

    complete: dict[tuple[str, str], bool] = {}
    eligible: dict[tuple[str, str], bool] = {}
    reasons: set[str] = set()
    status_counts: dict[tuple[str, str], int] = {}
    ritual: list[RitualWindowCoverage] = []
    if not endpoint_owners:
        reasons.add("no_endpoint_owners")
    for owner_id in endpoint_owners:
        for lane in lanes:
            ok, lane_reasons = _lane_complete(
                boundaries,
                owner_id=owner_id,
                lane=lane,
                start_tick=start_tick,
                end_tick=end_tick,
                endpoint_owners=endpoint_set,
            )
            complete[(owner_id, lane)] = ok
            entry = _coverage(endpoint, owner_id, lane)
            eligible[(owner_id, lane)] = (
                entry is not None and entry.status != "unavailable"
            )
            reasons.update(lane_reasons)
            status = "missing" if entry is None else entry.status
            if lane == "rituals" and entry is not None:
                observed = partial = unavailable = missing = 0
                for tick in range(start_tick + 1, end_tick + 1):
                    boundary = boundaries[tick]
                    if owner_id not in boundary.living_owners:
                        continue
                    row = boundary.coverage_for(owner_id, lane)
                    if row is None:
                        missing += 1
                    elif row.status == "observed_retained":
                        observed += 1
                    elif row.status == "partial_retained":
                        partial += 1
                    else:
                        unavailable += 1
                ritual.append(
                    RitualWindowCoverage(
                        owner_id=owner_id,
                        observed_retained=observed,
                        partial_retained=partial,
                        unavailable=unavailable,
                        missing=missing,
                    )
                )
            for status_name in (
                "observed_retained",
                "partial_retained",
                "unavailable",
                "missing",
            ):
                if status_name == status:
                    status_counts[(lane, status_name)] = (
                        status_counts.get((lane, status_name), 0) + 1
                    )

    endpoint_rows: dict[str, tuple[CodedEvidenceRow, ...]] = {
        owner: endpoint.rows_for_owner(owner) for owner in endpoint_owners
    }
    groups: dict[
        tuple[tuple[str, str], ...], list[tuple[str, tuple[CodedEvidenceRow, ...]]]
    ] = {}
    for owner_id in endpoint_owners:
        selected_rows: list[CodedEvidenceRow] = []
        for coded_row in endpoint_rows[owner_id]:
            if coded_row.selector_id not in selectors:
                continue
            if coded_row.lane == "rituals":
                if profile.min_ritual_ticks is None:
                    continue
                if not _ritual_qualifies(
                    coded_row,
                    earliest,
                    start_tick=start_tick,
                    end_tick=end_tick,
                    min_ticks=profile.min_ritual_ticks,
                ):
                    continue
            selected_rows.append(coded_row)
        signature = tuple(
            sorted(
                {
                    (entry.lane, entry.selector_id)
                    for entry in selected_rows
                }
            )
        )
        signature_lanes = {lane for lane, _ in signature}
        if not set(profile.required_lanes) <= signature_lanes:
            continue
        if len(signature_lanes) < profile.min_distinct_lanes:
            continue
        groups.setdefault(signature, []).append((owner_id, tuple(selected_rows)))

    variants: list[PatternVariant] = []
    for signature, members in groups.items():
        member_owners = tuple(sorted(owner for owner, _ in members))
        evidence: set[CodedEvidenceRow] = set()
        for _, rows in members:
            evidence.update(rows)
        status = (
            "qualified"
            if len(member_owners) >= profile.min_owners
            else "below_owner_threshold"
        )
        variants.append(
            PatternVariant(
                node_id=_window_node_id(
                    run_id=endpoint.run_id,
                    study_digest=study.digest,
                    profile_id=profile.profile_id,
                    start_tick=start_tick,
                    end_tick=end_tick,
                    signature=signature,
                ),
                profile_id=profile.profile_id,
                start_tick=start_tick,
                end_tick=end_tick,
                signature=signature,
                owner_ids=member_owners,
                evidence=tuple(evidence),
                status=status,
            )
        )

    coverage_complete = bool(endpoint_owners) and all(
        complete.get((owner, lane), False)
        for owner in endpoint_owners
        for lane in lanes
    )
    if not coverage_complete:
        if not endpoint_owners:
            reasons.add("no_endpoint_owners")
        else:
            reasons.add("incomplete_source_coverage")
    if any(variant.status == "qualified" for variant in variants):
        outcome = "matched"
    elif not coverage_complete:
        outcome = "insufficient_coverage"
    else:
        outcome = "not_matched_in_retained_evidence"

    support = _atom_support(
        profile=profile,
        study=study,
        endpoint_rows=endpoint_rows,
        complete_by_owner_lane=complete,
        eligible_by_owner_lane=eligible,
        endpoint_owners=endpoint_owners,
    )
    status_counts_payload = tuple(
        (lane, status, count)
        for (lane, status), count in sorted(status_counts.items())
    )
    return ProfileWindow(
        profile_id=profile.profile_id,
        start_tick=start_tick,
        end_tick=end_tick,
        endpoint_owner_ids=endpoint_owners,
        excluded_earlier_owners=earlier,
        outcome=outcome,
        coverage_complete=coverage_complete,
        coverage_reason_codes=tuple(reasons),
        lane_status_counts=status_counts_payload,
        ritual_owner_status=tuple(ritual),
        atom_support=support,
        variants=tuple(variants),
    )


def build_religion_like_systems_report(
    series: ReligionLikeSeries,
    *,
    study: ReligionLikeStudy,
) -> ReligionLikeSystemsReport:
    """Evaluate every declared profile over complete 32-tick windows."""

    if type(series) is not ReligionLikeSeries:
        _fail("religion_like_report_invalid_input")
    if type(study) is not ReligionLikeStudy:
        _fail("religion_like_report_invalid_input")
    if series.study_digest != study.digest:
        _fail("religion_like_study_mismatch")
    if series.boundaries[0].boundary_tick != 0:
        _fail("religion_like_report_invalid_input")

    last = series.end_tick
    starts = tuple(
        range(0, last - RELIGION_LIKE_WINDOW_TICKS + 1, RELIGION_LIKE_WINDOW_TICKS)
    )
    if not starts:
        _fail("religion_like_no_complete_window")
    trailing = series.final_committed_tick - (starts[-1] + RELIGION_LIKE_WINDOW_TICKS)

    windows: list[ProfileWindow] = []
    for profile in study.profiles:
        for start in starts:
            windows.append(
                _evaluate_window(
                    series.boundaries,
                    profile=profile,
                    study=study,
                    start_tick=start,
                    end_tick=start + RELIGION_LIKE_WINDOW_TICKS,
                )
            )
    if sum(len(window.variants) for window in windows) > MAX_PATTERN_VARIANTS:
        _fail("religion_like_analysis_budget")

    from analysis.religion_like_lineage import build_religion_like_lineage

    panels = build_religion_like_lineage(windows, study=study)
    coverage_complete = all(window.coverage_complete for window in windows)
    reasons: set[str] = set()
    for window in windows:
        reasons.update(window.coverage_reason_codes)
    if series.seal_reason is not None:
        reasons.add(series.seal_reason)
    coverage_status = "complete" if coverage_complete else "partial"
    return ReligionLikeSystemsReport(
        run_id=series.run_id,
        study_digest=series.study_digest,
        final_committed_tick=series.final_committed_tick,
        last_boundary_tick=last,
        trailing_ticks=trailing,
        seal_reason=series.seal_reason,
        coverage_status=coverage_status,
        coverage_reason_codes=tuple(reasons),
        profile_windows=tuple(windows),
        lineage_panels=tuple(panels),
    )
