"""Neutral immutable civilization-analytics snapshot contracts.

No internal owner/member sets, peer ledger payloads, beliefs, text, or arbitrary
metadata maps are published. Analytical IDs are attribution aids only.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Final, Literal, NoReturn

from world.identifiers import require_exact_nonneg_int, require_stable_id

__all__ = [
    "CIVILIZATION_ANALYTICS_POLICY_VERSION",
    "CIVILIZATION_ANALYTICS_SNAPSHOT_SCHEMA",
    "MAX_CIVILIZATION_ANALYTICS_SNAPSHOT_BYTES",
    "CivilizationAnalyticsSnapshot",
    "CivilizationAnalyticsSnapshotError",
    "CivilizationAnalyticsSnapshotRef",
    "CivilizationRegionPanel",
    "CivilizationSnapshotCandidate",
    "CivilizationSnapshotCoverage",
    "CivilizationSnapshotTransition",
    "CivilizationSnapshotWindow",
    "CivilizationSourceEntry",
    "CivilizationWitnessRow",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "simulation.civilization_analytics_models"
)

CIVILIZATION_ANALYTICS_SNAPSHOT_SCHEMA: Final[str] = (
    "civilization-analytics-snapshot-v1"
)
CIVILIZATION_ANALYTICS_POLICY_VERSION: Final[str] = "civilization-analytics-policy-v1"
MAX_CIVILIZATION_ANALYTICS_SNAPSHOT_BYTES: Final[int] = 8 * 1024 * 1024


class CivilizationAnalyticsSnapshotError(ValueError):
    """Fail-closed snapshot contract violation."""

    @property
    def reason_code(self) -> str:
        if not self.args:
            return "civilization_analytics_invalid_snapshot"
        return str(self.args[0])


def _fail(code: str) -> NoReturn:
    raise CivilizationAnalyticsSnapshotError(code)


def _stable(name: str, value: object) -> str:
    try:
        return require_stable_id(name, value)
    except (TypeError, ValueError) as exc:
        raise CivilizationAnalyticsSnapshotError(
            "civilization_analytics_invalid_snapshot"
        ) from exc


def _tick(name: str, value: object) -> int:
    try:
        return require_exact_nonneg_int(name, value)
    except (TypeError, ValueError) as exc:
        raise CivilizationAnalyticsSnapshotError(
            "civilization_analytics_invalid_snapshot"
        ) from exc


def _digest(name: str, value: object) -> str:
    text = _stable(name, value)
    if len(text) != 64 or any(ch not in "0123456789abcdef" for ch in text):
        _fail("civilization_analytics_invalid_snapshot")
    return text


@dataclass(frozen=True, slots=True)
class CivilizationAnalyticsSnapshotRef:
    """Explicit immutable revision selector."""

    run_id: str
    digest: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", _stable("run_id", self.run_id))
        object.__setattr__(self, "digest", _digest("digest", self.digest))


@dataclass(frozen=True, slots=True)
class CivilizationSourceEntry:
    """Pinned per-lane source manifest row."""

    lane: str
    source_kind: str
    source_version: str
    covered_start: int
    covered_end: int
    status: Literal["complete", "partial", "unavailable"]
    digest: str | None = None
    reason_code: str | None = None

    def __post_init__(self) -> None:
        for name in ("lane", "source_kind", "source_version"):
            object.__setattr__(self, name, _stable(name, getattr(self, name)))
        object.__setattr__(
            self, "covered_start", _tick("covered_start", self.covered_start)
        )
        object.__setattr__(
            self, "covered_end", _tick("covered_end", self.covered_end)
        )
        if self.covered_end < self.covered_start:
            _fail("civilization_analytics_invalid_snapshot")
        if self.status not in {"complete", "partial", "unavailable"}:
            _fail("civilization_analytics_invalid_snapshot")
        if self.digest is not None:
            object.__setattr__(self, "digest", _digest("digest", self.digest))
        if self.reason_code is not None:
            object.__setattr__(
                self, "reason_code", _stable("reason_code", self.reason_code)
            )
        if self.status == "unavailable" and self.digest is not None:
            _fail("civilization_analytics_invalid_snapshot")


@dataclass(frozen=True, slots=True)
class CivilizationSnapshotCoverage:
    """One lane's coverage row inside a published window."""

    lane: str
    status: Literal["complete", "partial", "unavailable"]
    expected: int
    observed: int
    reason_code: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "lane", _stable("lane", self.lane))
        if self.status not in {"complete", "partial", "unavailable"}:
            _fail("civilization_analytics_invalid_snapshot")
        object.__setattr__(self, "expected", _tick("expected", self.expected))
        object.__setattr__(self, "observed", _tick("observed", self.observed))
        if self.reason_code is not None:
            object.__setattr__(
                self, "reason_code", _stable("reason_code", self.reason_code)
            )


@dataclass(frozen=True, slots=True)
class CivilizationSnapshotWindow:
    """One published window with coverage and explicit status."""

    window_index: int
    tick_start: int
    tick_end: int
    status: Literal["matched", "complete_no_match", "insufficient_coverage"]
    coverage: tuple[CivilizationSnapshotCoverage, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "window_index", _tick("window_index", self.window_index)
        )
        object.__setattr__(self, "tick_start", _tick("tick_start", self.tick_start))
        object.__setattr__(self, "tick_end", _tick("tick_end", self.tick_end))
        if self.tick_end <= self.tick_start:
            _fail("civilization_analytics_invalid_snapshot")
        if self.status not in {
            "matched",
            "complete_no_match",
            "insufficient_coverage",
        }:
            _fail("civilization_analytics_invalid_snapshot")
        lanes = [row.lane for row in self.coverage]
        if lanes != sorted(set(lanes)):
            _fail("civilization_analytics_invalid_snapshot")


@dataclass(frozen=True, slots=True)
class CivilizationRegionPanel:
    """Comparable regional measures with source denominators."""

    region_id: str
    occupant_count: int
    cohort_counts: tuple[tuple[str, int], ...]
    institution_count: int
    institution_owner_denominator: int
    exchange_counts: tuple[tuple[str, int], ...]
    exchange_receipt_denominator: int
    cultural_counts: tuple[tuple[str, int], ...]
    cultural_owner_denominator: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "region_id", _stable("region_id", self.region_id))
        for name in (
            "occupant_count",
            "institution_count",
            "institution_owner_denominator",
            "exchange_receipt_denominator",
            "cultural_owner_denominator",
        ):
            object.__setattr__(self, name, _tick(name, getattr(self, name)))


@dataclass(frozen=True, slots=True)
class CivilizationWitnessRow:
    """Privacy-safe witness summary resolvable in this revision."""

    witness_id: str
    lane: str
    carrier_kind: str
    window_start: int
    window_end: int
    region_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "witness_id", _stable("witness_id", self.witness_id)
        )
        if not self.witness_id.startswith("civ-wit:"):
            _fail("civilization_analytics_invalid_snapshot")
        for name in ("lane", "carrier_kind"):
            object.__setattr__(self, name, _stable(name, getattr(self, name)))
        object.__setattr__(
            self, "window_start", _tick("window_start", self.window_start)
        )
        object.__setattr__(self, "window_end", _tick("window_end", self.window_end))
        regions = tuple(
            sorted({_stable("region_id", item) for item in self.region_ids})
        )
        if not regions:
            _fail("civilization_analytics_invalid_snapshot")
        object.__setattr__(self, "region_ids", regions)


@dataclass(frozen=True, slots=True)
class CivilizationSnapshotCandidate:
    """One candidate-window row for researcher-facing history."""

    civilization_id: str
    window_index: int
    window_start: int
    window_end: int
    annotation: str | None
    region_ids: tuple[str, ...]
    panels: tuple[CivilizationRegionPanel, ...]
    proof_witness_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "civilization_id", _stable("civilization_id", self.civilization_id)
        )
        if not self.civilization_id.startswith("civ-"):
            _fail("civilization_analytics_invalid_snapshot")
        object.__setattr__(
            self, "window_index", _tick("window_index", self.window_index)
        )
        object.__setattr__(
            self, "window_start", _tick("window_start", self.window_start)
        )
        object.__setattr__(self, "window_end", _tick("window_end", self.window_end))
        if self.annotation not in {
            None,
            "first_observed",
            "emergence",
            "observed_after_gap",
        }:
            _fail("civilization_analytics_invalid_snapshot")
        regions = tuple(
            sorted({_stable("region_id", item) for item in self.region_ids})
        )
        if len(regions) < 2:
            _fail("civilization_analytics_invalid_snapshot")
        object.__setattr__(self, "region_ids", regions)
        panels = tuple(sorted(self.panels, key=lambda row: row.region_id))
        if tuple(row.region_id for row in panels) != regions:
            _fail("civilization_analytics_invalid_snapshot")
        object.__setattr__(self, "panels", panels)
        proof = tuple(
            sorted(
                {_stable("witness_id", item) for item in self.proof_witness_ids}
            )
        )
        if len(proof) != 3:
            _fail("civilization_analytics_invalid_snapshot")
        object.__setattr__(self, "proof_witness_ids", proof)


@dataclass(frozen=True, slots=True)
class CivilizationSnapshotTransition:
    """One published adjacent-window analytical edge."""

    transition_id: str
    source_id: str
    target_id: str
    source_window_start: int
    target_window_start: int
    labels: tuple[str, ...]
    added_region_ids: tuple[str, ...]
    removed_region_ids: tuple[str, ...]
    shared_owner_count: int
    previous_owner_count: int
    current_owner_count: int
    institution_witness_id: str | None
    cultural_witness_id: str | None

    def __post_init__(self) -> None:
        for name in ("transition_id", "source_id", "target_id"):
            object.__setattr__(self, name, _stable(name, getattr(self, name)))
        for name in (
            "source_window_start",
            "target_window_start",
            "shared_owner_count",
            "previous_owner_count",
            "current_owner_count",
        ):
            object.__setattr__(self, name, _tick(name, getattr(self, name)))
        labels = tuple(sorted(set(self.labels)))
        if not labels or any(
            label
            not in {"continuation", "expansion", "fragmentation", "merger", "successor"}
            for label in labels
        ):
            _fail("civilization_analytics_invalid_snapshot")
        object.__setattr__(self, "labels", labels)
        object.__setattr__(
            self,
            "added_region_ids",
            tuple(
                sorted(
                    {_stable("region_id", item) for item in self.added_region_ids}
                )
            ),
        )
        object.__setattr__(
            self,
            "removed_region_ids",
            tuple(
                sorted({_stable("region_id", item) for item in self.removed_region_ids})
            ),
        )
        if self.target_window_start <= self.source_window_start:
            _fail("civilization_analytics_invalid_snapshot")
        for name in ("institution_witness_id", "cultural_witness_id"):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(
                    self, name, _stable(name, value)
                )
        if self.institution_witness_id is None and self.cultural_witness_id is None:
            _fail("civilization_analytics_invalid_snapshot")


@dataclass(frozen=True, slots=True)
class CivilizationAnalyticsSnapshot:
    """Immutable published analytical history for one run and study."""

    schema_version: str
    policy_version: str
    run_id: str
    study_id: str
    ticks_committed: int
    region_ids: tuple[str, ...]
    source_manifest: tuple[CivilizationSourceEntry, ...]
    windows: tuple[CivilizationSnapshotWindow, ...]
    candidates: tuple[CivilizationSnapshotCandidate, ...]
    transitions: tuple[CivilizationSnapshotTransition, ...]
    witnesses: tuple[CivilizationWitnessRow, ...]

    def __post_init__(self) -> None:
        if self.schema_version != CIVILIZATION_ANALYTICS_SNAPSHOT_SCHEMA:
            _fail("civilization_analytics_invalid_snapshot")
        if self.policy_version != CIVILIZATION_ANALYTICS_POLICY_VERSION:
            _fail("civilization_analytics_invalid_snapshot")
        object.__setattr__(self, "run_id", _stable("run_id", self.run_id))
        object.__setattr__(self, "study_id", _stable("study_id", self.study_id))
        object.__setattr__(
            self, "ticks_committed", _tick("ticks_committed", self.ticks_committed)
        )
        regions = tuple(
            sorted({_stable("region_id", item) for item in self.region_ids})
        )
        if len(regions) < 2:
            _fail("civilization_analytics_invalid_snapshot")
        object.__setattr__(self, "region_ids", regions)

        manifest_lanes = [row.lane for row in self.source_manifest]
        if manifest_lanes != sorted(set(manifest_lanes)):
            _fail("civilization_analytics_invalid_snapshot")
        windows = tuple(sorted(self.windows, key=lambda row: row.tick_start))
        if [row.window_index for row in windows] != list(range(len(windows))):
            _fail("civilization_analytics_invalid_snapshot")
        object.__setattr__(self, "windows", windows)
        window_status = {row.window_index: row.status for row in windows}

        witnesses = tuple(sorted(self.witnesses, key=lambda row: row.witness_id))
        if len({row.witness_id for row in witnesses}) != len(witnesses):
            _fail("civilization_analytics_invalid_snapshot")
        object.__setattr__(self, "witnesses", witnesses)
        known_witnesses = {row.witness_id for row in witnesses}

        candidates = tuple(
            sorted(
                self.candidates,
                key=lambda row: (row.civilization_id, row.window_start),
            )
        )
        candidate_keys = [(row.civilization_id, row.window_start) for row in candidates]
        if candidate_keys != sorted(set(candidate_keys)):
            _fail("civilization_analytics_invalid_snapshot")
        for row in candidates:
            if window_status.get(row.window_index) != "matched":
                _fail("civilization_analytics_invalid_snapshot")
            if not set(row.proof_witness_ids) <= known_witnesses:
                _fail("civilization_analytics_unknown_witness")
        object.__setattr__(self, "candidates", candidates)

        node_keys = set(candidate_keys)
        transitions = tuple(
            sorted(
                self.transitions,
                key=lambda row: (
                    row.target_window_start,
                    row.source_id,
                    row.target_id,
                ),
            )
        )
        if len({row.transition_id for row in transitions}) != len(transitions):
            _fail("civilization_analytics_invalid_snapshot")
        for edge in transitions:
            if (edge.source_id, edge.source_window_start) not in node_keys:
                _fail("civilization_analytics_unknown_transition")
            if (edge.target_id, edge.target_window_start) not in node_keys:
                _fail("civilization_analytics_unknown_transition")
            for witness_id in (
                edge.institution_witness_id,
                edge.cultural_witness_id,
            ):
                if witness_id is not None and witness_id not in known_witnesses:
                    _fail("civilization_analytics_unknown_witness")
        object.__setattr__(self, "transitions", transitions)
        _LOG.debug(
            "civilization_analytics_snapshot_validated run_id=%s windows=%s "
            "candidates=%s transitions=%s witnesses=%s",
            self.run_id,
            len(windows),
            len(candidates),
            len(transitions),
            len(witnesses),
        )
