"""Frozen aligned-evidence contracts for civilization-analytics consumers.

Pure detached DTOs only: no runner, experiments, persistence, or API imports.
Missing evidence is never renamed to an observed zero; every window carries
per-lane coverage and bounded reason codes.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Final, Literal

from world.identifiers import require_exact_nonneg_int, require_stable_id

__all__ = [
    "CIVILIZATION_EVIDENCE_LANES",
    "CIVILIZATION_HISTORY_POLICY_VERSION",
    "CivilizationEvidenceError",
    "CivilizationEvidenceWindow",
    "CivilizationLaneCoverage",
    "CivilizationLink",
    "CivilizationMacroAnchor",
    "CivilizationMember",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "analysis.civilization_history_evidence"
)

CIVILIZATION_HISTORY_POLICY_VERSION: Final[str] = "civilization-analytics-policy-v1"
CIVILIZATION_EVIDENCE_LANES: Final[tuple[str, ...]] = (
    "macro_society",
    "institutions",
    "economy",
    "culture",
    "demography",
)

LaneStatus = Literal["complete", "partial", "unavailable"]


class CivilizationEvidenceError(ValueError):
    """Fail-closed aligned-evidence contract violation."""

    def __init__(self, code: str) -> None:
        self.reason_code = code
        super().__init__(code)


def _stable(name: str, value: object) -> str:
    try:
        return require_stable_id(name, value)
    except (TypeError, ValueError) as exc:
        raise CivilizationEvidenceError("civilization_history_invalid") from exc


def _tick(name: str, value: object) -> int:
    try:
        return require_exact_nonneg_int(name, value)
    except (TypeError, ValueError) as exc:
        raise CivilizationEvidenceError("civilization_history_invalid") from exc


@dataclass(frozen=True, slots=True)
class CivilizationMember:
    """One living, in-scope, attributed agent at a finalized cutoff."""

    agent_id: str
    body_id: str
    region_id: str
    cohort_id: str
    generation_index: int | None

    def __post_init__(self) -> None:
        for name in ("agent_id", "body_id", "region_id", "cohort_id"):
            object.__setattr__(self, name, _stable(name, getattr(self, name)))
        if self.generation_index is not None:
            object.__setattr__(
                self,
                "generation_index",
                _tick("generation_index", self.generation_index),
            )


@dataclass(frozen=True, slots=True)
class CivilizationMacroAnchor:
    """One macro-society candidate active at a window cutoff."""

    macro_id: str
    member_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "macro_id", _stable("macro_id", self.macro_id))
        members = tuple(
            sorted({_stable("member_id", item) for item in self.member_ids})
        )
        if not members:
            raise CivilizationEvidenceError("civilization_history_invalid")
        object.__setattr__(self, "member_ids", members)


@dataclass(frozen=True, slots=True)
class CivilizationLink:
    """One typed corroborating link between two distinct attributed owners."""

    lane: Literal["institutions", "economy", "culture"]
    owner_a: str
    owner_b: str
    owner_a_key: str
    owner_b_key: str
    context_key: str
    carrier_kind: str
    give_kinds: tuple[str, ...] = ()
    take_kinds: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.lane not in {"institutions", "economy", "culture"}:
            raise CivilizationEvidenceError("civilization_history_invalid_lane")
        if self.owner_a == self.owner_b:
            raise CivilizationEvidenceError("civilization_history_invalid_link")
        for name in (
            "owner_a",
            "owner_b",
            "owner_a_key",
            "owner_b_key",
            "context_key",
            "carrier_kind",
        ):
            object.__setattr__(self, name, _stable(name, getattr(self, name)))
        for name in ("give_kinds", "take_kinds"):
            kinds = tuple(
                sorted({_stable("item_kind", item) for item in getattr(self, name)})
            )
            object.__setattr__(self, name, kinds)

    @property
    def owner_pair(self) -> tuple[str, str]:
        return tuple(sorted((self.owner_a, self.owner_b)))  # type: ignore[return-value]

    @property
    def keys(self) -> tuple[str, str]:
        return tuple(sorted((self.owner_a_key, self.owner_b_key)))  # type: ignore[return-value]


@dataclass(frozen=True, slots=True)
class CivilizationLaneCoverage:
    """One lane's declared input coverage at a window."""

    lane: str
    status: LaneStatus
    expected: int
    observed: int
    reason_code: str | None = None

    def __post_init__(self) -> None:
        if self.lane not in CIVILIZATION_EVIDENCE_LANES:
            raise CivilizationEvidenceError("civilization_history_invalid_lane")
        if self.status not in {"complete", "partial", "unavailable"}:
            raise CivilizationEvidenceError("civilization_history_invalid_status")
        object.__setattr__(self, "expected", _tick("expected", self.expected))
        object.__setattr__(self, "observed", _tick("observed", self.observed))
        if self.reason_code is not None:
            object.__setattr__(
                self, "reason_code", _stable("reason_code", self.reason_code)
            )


@dataclass(frozen=True, slots=True)
class CivilizationEvidenceWindow:
    """One complete or explicitly incomplete 32-tick study window."""

    window_index: int
    tick_start: int
    tick_end: int
    endpoint_tick: int
    status: Literal["complete", "partial", "unavailable"]
    members: tuple[CivilizationMember, ...]
    macro_anchors: tuple[CivilizationMacroAnchor, ...]
    institution_links: tuple[CivilizationLink, ...]
    exchange_links: tuple[CivilizationLink, ...]
    cultural_links: tuple[CivilizationLink, ...]
    coverage: tuple[CivilizationLaneCoverage, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "window_index", _tick("window_index", self.window_index)
        )
        first = _tick("tick_start", self.tick_start)
        last = _tick("tick_end", self.tick_end)
        endpoint = _tick("endpoint_tick", self.endpoint_tick)
        if last <= first or endpoint < first:
            raise CivilizationEvidenceError("civilization_history_invalid_window")
        if self.status not in {"complete", "partial", "unavailable"}:
            raise CivilizationEvidenceError("civilization_history_invalid_status")

        agents = [row.agent_id for row in self.members]
        if agents != sorted(set(agents)):
            raise CivilizationEvidenceError("civilization_history_invalid_roster")
        macro_ids = [row.macro_id for row in self.macro_anchors]
        if macro_ids != sorted(set(macro_ids)):
            raise CivilizationEvidenceError("civilization_history_invalid_anchor")
        known = set(agents)
        for anchor in self.macro_anchors:
            if not set(anchor.member_ids) <= known:
                raise CivilizationEvidenceError("civilization_history_unknown_member")
        for group in (
            self.institution_links,
            self.exchange_links,
            self.cultural_links,
        ):
            keys = [
                (row.lane, row.owner_a, row.owner_b, row.owner_a_key)
                for row in group
            ]
            if keys != sorted(keys):
                raise CivilizationEvidenceError("civilization_history_invalid_link")
            if any(
                row.owner_a not in known or row.owner_b not in known for row in group
            ):
                raise CivilizationEvidenceError(
                    "civilization_history_unknown_member"
                )
        lanes = [row.lane for row in self.coverage]
        if lanes != sorted(CIVILIZATION_EVIDENCE_LANES):
            raise CivilizationEvidenceError("civilization_history_coverage")
        _LOG.debug(
            "civilization_evidence_window_validated index=%s members=%s "
            "macro_anchors=%s institution_links=%s exchange_links=%s "
            "cultural_links=%s status=%s",
            self.window_index,
            len(self.members),
            len(self.macro_anchors),
            len(self.institution_links),
            len(self.exchange_links),
            len(self.cultural_links),
            self.status,
        )

    @property
    def member_ids(self) -> tuple[str, ...]:
        return tuple(row.agent_id for row in self.members)

    @property
    def region_ids(self) -> tuple[str, ...]:
        return tuple(sorted({row.region_id for row in self.members}))

    def coverage_for(self, lane: str) -> CivilizationLaneCoverage:
        for row in self.coverage:
            if row.lane == lane:
                return row
        raise CivilizationEvidenceError("civilization_history_coverage")
