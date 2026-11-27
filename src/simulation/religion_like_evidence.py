"""Detached finalized-boundary evidence for religion-like analysis.

Inspect-only contracts. Simulation projects allowlisted owner-scoped native
ledgers (narratives, conventions, symbolic compositions, norms, institution
concepts, group memberships, and office concepts) into narrow coded rows and
coverage markers. Analysis consumes these DTOs and never imports owner
services, world events, or replay authority.

No religion type, registry, label taxonomy, behavior controller, or gameplay
mechanic exists here. A study is an explicit researcher coding over exact
native source identities; a match is a result under one named profile.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Final, NoReturn

from agents.cognition import (
    ConventionEvidenceChannel,
    ConventionEvidenceItem,
    ConventionLedger,
    ConventionStatus,
    GroupLedger,
    GroupStance,
    GroupStatus,
    InstitutionConceptLedger,
    InstitutionConceptStatus,
    InstitutionPatternChannel,
    NarrativeLedger,
    NarrativeStatus,
    NarrativeVariant,
    NormLedger,
    NormStatus,
    OfficeConceptLedger,
    OfficeConceptStatus,
    OfficeEvidence,
    SymbolicLedger,
    SymbolicStatus,
)
from simulation.agent_runtime import AgentRuntimeStatus
from simulation.run_control import AgentRuntimeCheckpoint
from world.identifiers import (
    require_exact_nonneg_int,
    require_stable_id,
)

__all__ = [
    "EVIDENCE_REF_KINDS",
    "LANES",
    "LINEAGE_ANCHOR_LANES",
    "MAX_BOUNDARY_SCAN",
    "MAX_PROFILES",
    "MAX_SELECTORS",
    "MAX_SERIES_BOUNDARIES",
    "RELIGION_LIKE_STUDY_VERSION",
    "CodedEvidenceRow",
    "NativeScanBudget",
    "NativeSourceRef",
    "OwnerLaneCoverage",
    "OwnerLaneProjection",
    "ReligionLikeBoundary",
    "ReligionLikeEvidenceError",
    "ReligionLikeProfile",
    "ReligionLikeSelector",
    "ReligionLikeSeries",
    "ReligionLikeStudy",
    "project_religion_like_owner",
]

RELIGION_LIKE_STUDY_VERSION: Final[str] = "religion-like-study-v1"

LANES: Final[tuple[str, ...]] = (
    "myths",
    "rituals",
    "symbols",
    "norms",
    "institutions",
    "identity",
    "historical_narratives",
    "authority_roles",
)
_LANE_SET: Final[frozenset[str]] = frozenset(LANES)

LINEAGE_ANCHOR_LANES: Final[tuple[str, ...]] = (
    "myths",
    "historical_narratives",
    "symbols",
    "institutions",
    "identity",
    "authority_roles",
)
_ANCHOR_LANE_SET: Final[frozenset[str]] = frozenset(LINEAGE_ANCHOR_LANES)

EVIDENCE_REF_KINDS: Final[tuple[str, ...]] = (
    "evidence",
    "observation_lineage",
    "event",
    "memory",
    "reconstruction",
    "declared_root",
    "authority",
)
_REF_KIND_SET: Final[frozenset[str]] = frozenset(EVIDENCE_REF_KINDS)

_LANE_SOURCE_KINDS: Final[dict[str, str]] = {
    "myths": "narrative",
    "historical_narratives": "narrative",
    "rituals": "convention",
    "symbols": "symbolic_composition",
    "norms": "norm",
    "institutions": "institution_concept",
    "identity": "group_membership",
    "authority_roles": "office",
}
_SOURCE_KIND_SET: Final[frozenset[str]] = frozenset(_LANE_SOURCE_KINDS.values())

MAX_SELECTORS: Final[int] = 256
MAX_PROFILES: Final[int] = 16
MAX_BOUNDARY_OWNERS: Final[int] = 256
MAX_SERIES_BOUNDARIES: Final[int] = 4_096
MAX_BOUNDARY_SCAN: Final[int] = 8_192

_RESEARCHER_ID = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_NATIVE_DIGEST = re.compile(r"^[0-9a-f]{16}$")

_CONVENTION_SITUATIONS: Final[frozenset[str]] = frozenset(
    {
        "colocated_meeting",
        "timed_gathering",
        "greeting_exchange",
        "habitual_exchange",
        "collective_action",
    }
)
_COUNTERPART_CLASSES: Final[frozenset[str]] = frozenset(
    {
        "none",
        "specific_agent",
        "any_present",
    }
)
_DAY_PHASES: Final[frozenset[str]] = frozenset({"day", "night"})
_SYMBOLIC_KINDS: Final[frozenset[str]] = frozenset(
    {"attributive", "relational"}
)
_REFERENT_KINDS: Final[frozenset[str]] = frozenset(
    {
        "location",
        "agent",
        "group",
        "recurring_event",
        "dangerous_resource",
        "social_practice",
    }
)
_NORM_PATTERNS: Final[frozenset[str]] = frozenset(
    {
        "return_transfer",
        "share_under_scarcity",
        "spare_after_sleep",
        "reciprocal_exchange",
        "shared_upkeep",
    }
)
_NORM_EXPECTATIONS: Final[frozenset[str]] = frozenset(
    {
        "give_back",
        "give",
        "withhold_attack",
        "give_again",
        "maintain_structure",
    }
)
_GROUP_STANCES: Final[frozenset[str]] = frozenset(
    {"we", "our_group", "those_agents"}
)
_OFFICE_FUNCTIONS: Final[frozenset[str]] = frozenset(
    {
        "collective_project",
        "public_good",
        "repository",
        "teaching",
        "help",
        "exchange",
        "coordination",
        "conflict_mediation",
    }
)
_OFFICE_AUTHORITY_KINDS: Final[frozenset[str]] = frozenset(
    {"deference", "request", "coordination", "access", "allocation"}
)


class ReligionLikeEvidenceError(ValueError):
    """Fail-closed projection error with a stable, content-free reason code."""

    @property
    def reason_code(self) -> str:
        if not self.args:
            return "religion_like_evidence_invalid_input"
        return str(self.args[0])


def _invalid(code: str = "religion_like_evidence_invalid_input") -> NoReturn:
    raise ReligionLikeEvidenceError(code)


def _canonical_json(payload: object) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _require_lane(value: object) -> str:
    if not isinstance(value, str) or value not in _LANE_SET:
        _invalid("religion_like_evidence_invalid_lane")
    return value


def _require_researcher_id(field_name: str, value: object) -> str:
    if not isinstance(value, str) or _RESEARCHER_ID.fullmatch(value) is None:
        _invalid("religion_like_evidence_invalid_id")
    return value


def _require_token(field_name: str, value: object) -> str:
    try:
        text = require_stable_id(field_name, value)
    except ValueError:
        _invalid("religion_like_evidence_invalid_token")
    if len(text.encode("utf-8")) > 128:
        _invalid("religion_like_evidence_invalid_token")
    return text


def _require_optional_token(field_name: str, value: object) -> str | None:
    if value is None:
        return None
    return _require_token(field_name, value)


def _require_digest(field_name: str, value: object) -> str:
    if not isinstance(value, str) or _DIGEST.fullmatch(value) is None:
        _invalid("religion_like_evidence_invalid_digest")
    return value


def _require_optional_enum(
    field_name: str, value: object, allowed: frozenset[str]
) -> str | None:
    if value is None:
        return None
    return _require_enum(field_name, value, allowed)


def _require_native_digest(field_name: str, value: object) -> str:
    if not isinstance(value, str) or _NATIVE_DIGEST.fullmatch(value) is None:
        _invalid("religion_like_evidence_invalid_digest")
    return value


def _require_enum(
    field_name: str, value: object, allowed: frozenset[str]
) -> str:
    if not isinstance(value, str) or value not in allowed:
        _invalid("religion_like_evidence_invalid_source_key")
    return value


def _require_exact_int(
    field_name: str, value: object, *, minimum: int, maximum: int
) -> int:
    if type(value) is not int or isinstance(value, bool):
        _invalid("religion_like_evidence_invalid_input")
    if value < minimum or value > maximum:
        _invalid("religion_like_evidence_invalid_input")
    return value


def _require_ordered[T](
    field_name: str,
    values: object,
    model_type: type[T],
    *,
    max_items: int,
) -> tuple[T, ...]:
    if isinstance(values, (str, bytes, bytearray)) or not isinstance(
        values, Sequence
    ):
        _invalid("religion_like_evidence_invalid_input")
    if isinstance(values, (set, frozenset, Mapping)):
        _invalid("religion_like_evidence_invalid_input")
    items = tuple(values)
    if len(items) > max_items:
        _invalid("religion_like_evidence_quota")
    for item in items:
        if type(item) is not model_type:
            _invalid("religion_like_evidence_invalid_input")
    return items


def _require_unique_ids(field_name: str, values: Sequence[str]) -> tuple[str, ...]:
    items = tuple(values)
    if len(set(items)) != len(items):
        _invalid("religion_like_evidence_duplicate_key")
    return items


def _require_str_tuple(
    field_name: str, values: object, *, max_items: int
) -> tuple[str, ...]:
    if isinstance(values, (str, bytes, bytearray)) or not isinstance(
        values, Sequence
    ):
        _invalid("religion_like_evidence_invalid_input")
    if isinstance(values, (set, frozenset, Mapping)):
        _invalid("religion_like_evidence_invalid_input")
    items = tuple(_require_token(field_name, value) for value in values)
    if len(items) > max_items:
        _invalid("religion_like_evidence_quota")
    return items


def _validate_source_key(lane: str, source_key: object) -> tuple[object, ...]:
    if type(source_key) is not tuple:
        _invalid("religion_like_evidence_invalid_source_key")
    if lane in {"myths", "historical_narratives"}:
        if len(source_key) != 1:
            _invalid("religion_like_evidence_invalid_source_key")
        return (_require_digest("content_fingerprint", source_key[0]),)
    if lane == "rituals":
        if len(source_key) != 6:
            _invalid("religion_like_evidence_invalid_source_key")
        return (
            _require_enum("situation", source_key[0], _CONVENTION_SITUATIONS),
            _require_token("usual_action", source_key[1]),
            _require_optional_token("location_id", source_key[2]),
            _require_optional_enum("day_phase", source_key[3], _DAY_PHASES),
            _require_enum(
                "counterpart_class", source_key[4], _COUNTERPART_CLASSES
            ),
            _require_optional_token("counterpart_id", source_key[5]),
        )
    if lane == "symbols":
        if len(source_key) != 4:
            _invalid("religion_like_evidence_invalid_source_key")
        return (
            _require_enum("composition_kind", source_key[0], _SYMBOLIC_KINDS),
            _require_token("first_part", source_key[1]),
            _require_token("second_part", source_key[2]),
            _require_enum("referent_kind", source_key[3], _REFERENT_KINDS),
        )
    if lane == "norms":
        if len(source_key) != 4:
            _invalid("religion_like_evidence_invalid_source_key")
        return (
            _require_enum("pattern", source_key[0], _NORM_PATTERNS),
            _require_enum("expectation", source_key[1], _NORM_EXPECTATIONS),
            _require_optional_token("location_id", source_key[2]),
            _require_optional_token("counterpart_id", source_key[3]),
        )
    if lane == "institutions":
        if len(source_key) != 1:
            _invalid("religion_like_evidence_invalid_source_key")
        return (_require_native_digest("anchor_digest", source_key[0]),)
    if lane == "identity":
        if len(source_key) < 2:
            _invalid("religion_like_evidence_invalid_source_key")
        stance = _require_enum("stance", source_key[0], _GROUP_STANCES)
        members = tuple(
            _require_token("member_id", value) for value in source_key[1:]
        )
        if len(set(members)) != len(members):
            _invalid("religion_like_evidence_duplicate_key")
        return (stance, *sorted(members))
    if lane == "authority_roles":
        if len(source_key) != 3:
            _invalid("religion_like_evidence_invalid_source_key")
        return (
            _require_enum("function", source_key[0], _OFFICE_FUNCTIONS),
            _require_native_digest("context_key", source_key[1]),
            _require_enum(
                "authority_kind", source_key[2], _OFFICE_AUTHORITY_KINDS
            ),
        )
    _invalid("religion_like_evidence_invalid_lane")
    raise AssertionError("unreachable")


def _source_key_payload(key: tuple[object, ...]) -> list[object]:
    return list(key)


@dataclass(frozen=True, slots=True)
class ReligionLikeSelector:
    """One exact native selector assigned to one evidence lane."""

    selector_id: str
    lane: str
    source_key: tuple[object, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "selector_id",
            _require_researcher_id("selector_id", self.selector_id),
        )
        object.__setattr__(self, "lane", _require_lane(self.lane))
        object.__setattr__(
            self, "source_key", _validate_source_key(self.lane, self.source_key)
        )

    @property
    def variant_key(self) -> str:
        return self.selector_id

    def canonical_payload(self) -> dict[str, object]:
        return {
            "selector_id": self.selector_id,
            "lane": self.lane,
            "source_key": _source_key_payload(self.source_key),
        }

    def __repr__(self) -> str:
        return (
            f"ReligionLikeSelector(selector_id={self.selector_id!r}, "
            f"lane={self.lane!r}, key_parts={len(self.source_key)})"
        )


@dataclass(frozen=True, slots=True)
class ReligionLikeProfile:
    """Explicit researcher criteria for one combination of coded lanes."""

    profile_id: str
    selector_ids: tuple[str, ...]
    required_lanes: tuple[str, ...]
    min_distinct_lanes: int
    min_owners: int
    min_ritual_ticks: int | None
    lineage_anchor_lanes: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "profile_id",
            _require_researcher_id("profile_id", self.profile_id),
        )
        selectors = _require_unique_ids(
            "selector_ids",
            _require_str_tuple(
                "selector_id", self.selector_ids, max_items=MAX_SELECTORS
            ),
        )
        if not selectors:
            _invalid("religion_like_evidence_empty_profile")
        object.__setattr__(
            self, "selector_ids", tuple(sorted(selectors))
        )
        required = _require_unique_ids(
            "required_lanes",
            _require_str_tuple(
                "required_lane", self.required_lanes, max_items=len(LANES)
            ),
        )
        if not required:
            _invalid("religion_like_evidence_empty_required_lanes")
        for lane in required:
            _require_lane(lane)
        object.__setattr__(
            self, "required_lanes", tuple(sorted(required))
        )
        object.__setattr__(
            self,
            "min_distinct_lanes",
            _require_exact_int(
                "min_distinct_lanes",
                self.min_distinct_lanes,
                minimum=3,
                maximum=len(LANES),
            ),
        )
        object.__setattr__(
            self,
            "min_owners",
            _require_exact_int(
                "min_owners", self.min_owners, minimum=1, maximum=256
            ),
        )
        if self.min_ritual_ticks is not None:
            object.__setattr__(
                self,
                "min_ritual_ticks",
                _require_exact_int(
                    "min_ritual_ticks",
                    self.min_ritual_ticks,
                    minimum=2,
                    maximum=32,
                ),
            )
        anchors = _require_unique_ids(
            "lineage_anchor_lanes",
            _require_str_tuple(
                "lineage_anchor_lane",
                self.lineage_anchor_lanes,
                max_items=len(LINEAGE_ANCHOR_LANES),
            ),
        )
        if not anchors:
            _invalid("religion_like_evidence_empty_anchor_lanes")
        for lane in anchors:
            _require_lane(lane)
            if lane not in _ANCHOR_LANE_SET:
                _invalid("religion_like_evidence_invalid_anchor_lane")
            if lane not in required:
                _invalid("religion_like_evidence_anchor_not_required")
        object.__setattr__(
            self, "lineage_anchor_lanes", tuple(sorted(anchors))
        )

    def canonical_payload(self) -> dict[str, object]:
        return {
            "profile_id": self.profile_id,
            "selector_ids": list(self.selector_ids),
            "required_lanes": list(self.required_lanes),
            "min_distinct_lanes": self.min_distinct_lanes,
            "min_owners": self.min_owners,
            "min_ritual_ticks": self.min_ritual_ticks,
            "lineage_anchor_lanes": list(self.lineage_anchor_lanes),
        }

    def __repr__(self) -> str:
        return (
            f"ReligionLikeProfile(profile_id={self.profile_id!r}, "
            f"selectors={len(self.selector_ids)}, "
            f"required={len(self.required_lanes)})"
        )


@dataclass(frozen=True, slots=True)
class ReligionLikeStudy:
    """Versioned researcher study over exact native evidence selectors."""

    selectors: tuple[ReligionLikeSelector, ...]
    profiles: tuple[ReligionLikeProfile, ...]
    version: str = RELIGION_LIKE_STUDY_VERSION
    digest: str = field(init=False)
    _selector_index: Mapping[str, ReligionLikeSelector] = field(
        init=False, repr=False, compare=False
    )
    _profile_index: Mapping[str, ReligionLikeProfile] = field(
        init=False, repr=False, compare=False
    )
    _selected_lanes: tuple[str, ...] = field(
        init=False, repr=False, compare=False
    )
    _selectors_by_lane: Mapping[str, tuple[ReligionLikeSelector, ...]] = field(
        init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        if self.version != RELIGION_LIKE_STUDY_VERSION:
            _invalid("religion_like_evidence_invalid_study")
        selectors = _require_ordered(
            "selectors",
            self.selectors,
            ReligionLikeSelector,
            max_items=MAX_SELECTORS,
        )
        if not selectors:
            _invalid("religion_like_evidence_empty_study")
        profiles = _require_ordered(
            "profiles",
            self.profiles,
            ReligionLikeProfile,
            max_items=MAX_PROFILES,
        )
        if not profiles:
            _invalid("religion_like_evidence_empty_study")

        selector_index: dict[str, ReligionLikeSelector] = {}
        seen_keys: set[tuple[str, tuple[object, ...]]] = set()
        for selector in selectors:
            if selector.selector_id in selector_index:
                _invalid("religion_like_evidence_duplicate_key")
            selector_index[selector.selector_id] = selector
            key = (selector.lane, selector.source_key)
            if key in seen_keys:
                _invalid("religion_like_evidence_duplicate_key")
            seen_keys.add(key)

        profile_index: dict[str, ReligionLikeProfile] = {}
        for profile in profiles:
            if profile.profile_id in profile_index:
                _invalid("religion_like_evidence_duplicate_key")
            profile_index[profile.profile_id] = profile
            lanes: set[str] = set()
            for selector_id in profile.selector_ids:
                resolved = selector_index.get(selector_id)
                if resolved is None:
                    _invalid("religion_like_evidence_unknown_selector")
                lanes.add(resolved.lane)
            if not lanes:
                _invalid("religion_like_evidence_empty_profile")
            for lane in profile.required_lanes:
                if lane not in lanes:
                    _invalid("religion_like_evidence_required_lane_unselected")
            if len(profile.required_lanes) > profile.min_distinct_lanes:
                _invalid("religion_like_evidence_profile_threshold")
            if profile.min_distinct_lanes > len(lanes):
                _invalid("religion_like_evidence_profile_threshold")
            if not _has_cross_lane_contrast(profile.required_lanes):
                _invalid("religion_like_evidence_profile_not_contrastive")
            if "rituals" in lanes:
                if profile.min_ritual_ticks is None:
                    _invalid("religion_like_evidence_missing_ritual_threshold")
            elif profile.min_ritual_ticks is not None:
                _invalid("religion_like_evidence_unexpected_ritual_threshold")
            _reject_dual_narrative_coding(profile, selector_index)

        by_lane: dict[str, list[ReligionLikeSelector]] = {
            lane: [] for lane in LANES
        }
        for selector in selectors:
            by_lane[selector.lane].append(selector)
        selected = tuple(
            lane for lane in LANES if by_lane[lane]
        )
        payload = {
            "version": RELIGION_LIKE_STUDY_VERSION,
            "selectors": [
                selector.canonical_payload()
                for selector in sorted(
                    selectors, key=lambda item: item.selector_id
                )
            ],
            "profiles": [
                profile.canonical_payload()
                for profile in sorted(
                    profiles, key=lambda item: item.profile_id
                )
            ],
        }
        digest = hashlib.sha256(
            _canonical_json(payload).encode("utf-8")
        ).hexdigest()
        object.__setattr__(
            self,
            "selectors",
            tuple(sorted(selectors, key=lambda item: item.selector_id)),
        )
        object.__setattr__(
            self,
            "profiles",
            tuple(sorted(profiles, key=lambda item: item.profile_id)),
        )
        object.__setattr__(self, "digest", digest)
        object.__setattr__(
            self, "_selector_index", MappingProxyType(selector_index)
        )
        object.__setattr__(
            self, "_profile_index", MappingProxyType(profile_index)
        )
        object.__setattr__(self, "_selected_lanes", selected)
        object.__setattr__(
            self,
            "_selectors_by_lane",
            MappingProxyType(
                {
                    lane: tuple(
                        sorted(
                            by_lane[lane],
                            key=lambda item: item.selector_id,
                        )
                    )
                    for lane in LANES
                }
            ),
        )

    @property
    def selected_lanes(self) -> tuple[str, ...]:
        return self._selected_lanes

    def selector(self, selector_id: str) -> ReligionLikeSelector | None:
        return self._selector_index.get(selector_id)

    def profile(self, profile_id: str) -> ReligionLikeProfile | None:
        return self._profile_index.get(profile_id)

    def selectors_for_lane(
        self, lane: str
    ) -> tuple[ReligionLikeSelector, ...]:
        return self._selectors_by_lane.get(lane, ())

    def __repr__(self) -> str:
        return (
            f"ReligionLikeStudy(version={self.version!r}, "
            f"selectors={len(self.selectors)}, "
            f"profiles={len(self.profiles)}, digest={self.digest[:12]!r})"
        )


def _has_cross_lane_contrast(required: Sequence[str]) -> bool:
    narrative_side = {"myths", "rituals", "symbols", "historical_narratives"}
    social_side = {"norms", "institutions", "identity", "authority_roles"}
    return bool(set(required) & narrative_side) and bool(
        set(required) & social_side
    )


def _reject_dual_narrative_coding(
    profile: ReligionLikeProfile,
    selectors: Mapping[str, ReligionLikeSelector],
) -> None:
    myth_keys: set[tuple[object, ...]] = set()
    history_keys: set[tuple[object, ...]] = set()
    for selector_id in profile.selector_ids:
        selector = selectors[selector_id]
        if selector.lane == "myths":
            myth_keys.add(selector.source_key)
        elif selector.lane == "historical_narratives":
            history_keys.add(selector.source_key)
    if myth_keys & history_keys:
        _invalid("religion_like_evidence_dual_narrative_coding")


@dataclass(frozen=True, slots=True)
class NativeSourceRef:
    """One exact owner-scoped native source identity."""

    run_id: str
    owner_id: str
    source_kind: str
    native_id: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", _require_token("run_id", self.run_id))
        object.__setattr__(
            self, "owner_id", _require_token("owner_id", self.owner_id)
        )
        if (
            not isinstance(self.source_kind, str)
            or self.source_kind not in _SOURCE_KIND_SET
        ):
            _invalid("religion_like_evidence_invalid_source")
        object.__setattr__(
            self, "native_id", _require_token("native_id", self.native_id)
        )

    def sort_key(self) -> tuple[str, str, str, str]:
        return (
            self.run_id,
            self.owner_id,
            self.source_kind,
            self.native_id,
        )

    def canonical_payload(self) -> dict[str, str]:
        return {
            "run_id": self.run_id,
            "owner_id": self.owner_id,
            "source_kind": self.source_kind,
            "native_id": self.native_id,
        }

    def __repr__(self) -> str:
        return (
            f"NativeSourceRef(run_id={self.run_id!r}, "
            f"owner_id={self.owner_id!r}, kind={self.source_kind!r}, "
            f"native_id={self.native_id!r})"
        )


@dataclass(frozen=True, slots=True)
class CodedEvidenceRow:
    """One exact native source projected onto one study selector."""

    owner_id: str
    lane: str
    selector_id: str
    source_ref: NativeSourceRef
    refs: tuple[tuple[str, str], ...] = ()
    record_refs: tuple[tuple[str, int, str], ...] = ()
    observation_witnesses: tuple[tuple[int, str], ...] = ()
    narrative_parents: tuple[NativeSourceRef, ...] = ()
    first_tick: int | None = None
    sense_revision: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "owner_id", _require_token("owner_id", self.owner_id)
        )
        object.__setattr__(self, "lane", _require_lane(self.lane))
        object.__setattr__(
            self,
            "selector_id",
            _require_researcher_id("selector_id", self.selector_id),
        )
        if type(self.source_ref) is not NativeSourceRef:
            _invalid("religion_like_evidence_invalid_input")
        if self.source_ref.owner_id != self.owner_id:
            _invalid("religion_like_evidence_ownership")
        if self.source_ref.source_kind != _LANE_SOURCE_KINDS[self.lane]:
            _invalid("religion_like_evidence_invalid_source")

        refs: list[tuple[str, str]] = []
        raw_refs = _require_ordered(
            "refs", self.refs, tuple, max_items=4_096
        )
        for entry in raw_refs:
            if len(entry) != 2:
                _invalid("religion_like_evidence_invalid_ref")
            kind = entry[0]
            if not isinstance(kind, str) or kind not in _REF_KIND_SET:
                _invalid("religion_like_evidence_invalid_ref")
            refs.append((kind, _require_token("ref_id", entry[1])))
        if len(set(refs)) != len(refs):
            _invalid("religion_like_evidence_duplicate_key")

        records: list[tuple[str, int, str]] = []
        raw_records = _require_ordered(
            "record_refs", self.record_refs, tuple, max_items=1_024
        )
        for entry in raw_records:
            if len(entry) != 3:
                _invalid("religion_like_evidence_invalid_ref")
            records.append(
                (
                    _require_token("record_id", entry[0]),
                    require_exact_nonneg_int("observed_revision", entry[1]),
                    _require_token("record_role", entry[2]),
                )
            )
        if len(set(records)) != len(records):
            _invalid("religion_like_evidence_duplicate_key")

        witnesses: list[tuple[int, str]] = []
        raw_witnesses = _require_ordered(
            "observation_witnesses", self.observation_witnesses, tuple,
            max_items=4_096,
        )
        for entry in raw_witnesses:
            if len(entry) != 2:
                _invalid("religion_like_evidence_invalid_witness")
            witnesses.append(
                (
                    require_exact_nonneg_int("observation_tick", entry[0]),
                    _require_token("lineage_ref", entry[1]),
                )
            )
        if len(set(witnesses)) != len(witnesses):
            _invalid("religion_like_evidence_duplicate_key")

        parents = _require_ordered(
            "narrative_parents",
            self.narrative_parents,
            NativeSourceRef,
            max_items=1_024,
        )
        for parent in parents:
            if parent.run_id != self.source_ref.run_id:
                _invalid("religion_like_evidence_run_mismatch")
            if parent.owner_id != self.owner_id:
                _invalid("religion_like_evidence_ownership")
            if parent.source_kind != "narrative":
                _invalid("religion_like_evidence_invalid_source")
            if parent.native_id == self.source_ref.native_id:
                _invalid("religion_like_evidence_invalid_source")
        if len({parent.sort_key() for parent in parents}) != len(parents):
            _invalid("religion_like_evidence_duplicate_key")

        if self.first_tick is not None:
            require_exact_nonneg_int("first_tick", self.first_tick)
        if self.sense_revision is not None:
            require_exact_nonneg_int("sense_revision", self.sense_revision)

        if self.lane not in {"myths", "historical_narratives"} and (
            self.record_refs or self.narrative_parents or self.first_tick is not None
        ):
            _invalid("religion_like_evidence_invalid_payload")
        if self.lane != "rituals" and self.observation_witnesses:
            _invalid("religion_like_evidence_invalid_payload")
        if self.lane != "symbols" and self.sense_revision is not None:
            _invalid("religion_like_evidence_invalid_payload")

        object.__setattr__(self, "refs", tuple(sorted(refs)))
        object.__setattr__(self, "record_refs", tuple(sorted(records)))
        object.__setattr__(
            self, "observation_witnesses", tuple(sorted(witnesses))
        )
        object.__setattr__(
            self,
            "narrative_parents",
            tuple(sorted(parents, key=lambda item: item.sort_key())),
        )

    def sort_key(self) -> tuple[str, str, str, str, str]:
        return (
            self.lane,
            self.selector_id,
            self.source_ref.run_id,
            self.source_ref.owner_id,
            self.source_ref.native_id,
        )

    def canonical_payload(self) -> dict[str, object]:
        return {
            "owner_id": self.owner_id,
            "lane": self.lane,
            "selector_id": self.selector_id,
            "source_ref": self.source_ref.canonical_payload(),
            "refs": [list(entry) for entry in self.refs],
            "record_refs": [list(entry) for entry in self.record_refs],
            "observation_witnesses": [
                list(entry) for entry in self.observation_witnesses
            ],
            "narrative_parents": [
                parent.canonical_payload() for parent in self.narrative_parents
            ],
            "first_tick": self.first_tick,
            "sense_revision": self.sense_revision,
        }

    def __repr__(self) -> str:
        return (
            f"CodedEvidenceRow(owner_id={self.owner_id!r}, "
            f"lane={self.lane!r}, selector_id={self.selector_id!r}, "
            f"native_id={self.source_ref.native_id!r})"
        )


@dataclass(frozen=True, slots=True)
class OwnerLaneCoverage:
    """Closed coverage marker for one owner and one selected lane."""

    owner_id: str
    lane: str
    status: str
    reason_code: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "owner_id", _require_token("owner_id", self.owner_id)
        )
        object.__setattr__(self, "lane", _require_lane(self.lane))
        if self.status not in {
            "observed_retained",
            "partial_retained",
            "unavailable",
        }:
            _invalid("religion_like_evidence_invalid_coverage")
        if self.reason_code is not None:
            object.__setattr__(
                self,
                "reason_code",
                _require_token("reason_code", self.reason_code),
            )
        if self.status == "observed_retained":
            if self.reason_code is not None:
                _invalid("religion_like_evidence_invalid_coverage")
        elif self.status == "partial_retained":
            if self.reason_code != "native_pruned":
                _invalid("religion_like_evidence_invalid_coverage")
        else:
            allowed = {
                "owner_missing",
                "owner_inactive",
                "ledger_unavailable",
                "ledger_unsupported",
            }
            if self.reason_code not in allowed:
                _invalid("religion_like_evidence_invalid_coverage")

    def sort_key(self) -> tuple[str, str]:
        return (self.owner_id, self.lane)

    def canonical_payload(self) -> dict[str, object]:
        return {
            "owner_id": self.owner_id,
            "lane": self.lane,
            "status": self.status,
            "reason_code": self.reason_code,
        }

    def __repr__(self) -> str:
        return (
            f"OwnerLaneCoverage(owner_id={self.owner_id!r}, "
            f"lane={self.lane!r}, status={self.status!r})"
        )


@dataclass(frozen=True, slots=True)
class ReligionLikeBoundary:
    """Detached finalized-boundary evidence for one run prefix tick."""

    run_id: str
    boundary_tick: int
    revision: int
    study_digest: str
    living_owners: tuple[str, ...]
    rows: tuple[CodedEvidenceRow, ...]
    coverage: tuple[OwnerLaneCoverage, ...]
    coverage_codes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", _require_token("run_id", self.run_id))
        for name in ("boundary_tick", "revision"):
            object.__setattr__(
                self, name, require_exact_nonneg_int(name, getattr(self, name))
            )
        object.__setattr__(
            self,
            "study_digest",
            _require_digest("study_digest", self.study_digest),
        )
        living = tuple(
            _require_token("living_owner", owner)
            for owner in self.living_owners
        )
        if len(set(living)) != len(living):
            _invalid("religion_like_evidence_duplicate_key")
        if len(living) > MAX_BOUNDARY_OWNERS:
            _invalid("religion_like_evidence_quota")
        living_set = set(living)

        rows = _require_ordered(
            "rows",
            self.rows,
            CodedEvidenceRow,
            max_items=MAX_BOUNDARY_SCAN,
        )
        row_keys: list[tuple[str, str, str, str, str]] = []
        for row in rows:
            if row.owner_id not in living_set:
                _invalid("religion_like_evidence_ownership")
            if row.source_ref.run_id != self.run_id:
                _invalid("religion_like_evidence_run_mismatch")
            if row.owner_id != row.source_ref.owner_id:
                _invalid("religion_like_evidence_ownership")
            for tick, _ in row.observation_witnesses:
                if tick >= self.boundary_tick:
                    _invalid("religion_like_evidence_native_tick_mismatch")
            if row.first_tick is not None and (
                row.first_tick >= self.boundary_tick
            ):
                _invalid("religion_like_evidence_native_tick_mismatch")
            row_keys.append(row.sort_key())
        if len(set(row_keys)) != len(row_keys):
            _invalid("religion_like_evidence_duplicate_key")

        coverage = _require_ordered(
            "coverage",
            self.coverage,
            OwnerLaneCoverage,
            max_items=MAX_BOUNDARY_OWNERS * len(LANES),
        )
        coverage_keys: list[tuple[str, str]] = []
        for entry in coverage:
            if entry.owner_id not in living_set:
                _invalid("religion_like_evidence_ownership")
            coverage_keys.append(entry.sort_key())
        if len(set(coverage_keys)) != len(coverage_keys):
            _invalid("religion_like_evidence_duplicate_key")

        codes = tuple(
            _require_token("coverage_reason_code", code)
            for code in self.coverage_codes
        )
        if len(set(codes)) != len(codes):
            _invalid("religion_like_evidence_duplicate_key")

        object.__setattr__(self, "living_owners", tuple(sorted(living)))
        object.__setattr__(
            self, "rows", tuple(sorted(rows, key=lambda row: row.sort_key()))
        )
        object.__setattr__(
            self,
            "coverage",
            tuple(sorted(coverage, key=lambda entry: entry.sort_key())),
        )
        object.__setattr__(self, "coverage_codes", tuple(sorted(codes)))

    def coverage_for(self, owner_id: str, lane: str) -> OwnerLaneCoverage | None:
        for entry in self.coverage:
            if entry.owner_id == owner_id and entry.lane == lane:
                return entry
        return None

    def rows_for_owner(self, owner_id: str) -> tuple[CodedEvidenceRow, ...]:
        return tuple(row for row in self.rows if row.owner_id == owner_id)

    def canonical_payload(self) -> dict[str, object]:
        return {
            "run_id": self.run_id,
            "boundary_tick": self.boundary_tick,
            "revision": self.revision,
            "study_digest": self.study_digest,
            "living_owners": list(self.living_owners),
            "rows": [row.canonical_payload() for row in self.rows],
            "coverage": [entry.canonical_payload() for entry in self.coverage],
            "coverage_codes": list(self.coverage_codes),
        }

    def capture_charge(self) -> tuple[int, int]:
        units = 1 + len(self.living_owners) + len(self.coverage) + len(self.rows)
        for row in self.rows:
            units += len(row.refs)
            units += len(row.record_refs)
            units += len(row.observation_witnesses)
            units += len(row.narrative_parents)
        encoded = len(
            _canonical_json(self.canonical_payload()).encode("utf-8")
        )
        return units, encoded

    def __repr__(self) -> str:
        return (
            f"ReligionLikeBoundary(run_id={self.run_id!r}, "
            f"boundary_tick={self.boundary_tick}, "
            f"living={len(self.living_owners)}, "
            f"rows={len(self.rows)}, coverage={len(self.coverage)})"
        )


@dataclass(frozen=True, slots=True)
class ReligionLikeSeries:
    """Contiguous captured prefix of finalized religion-like boundaries."""

    run_id: str
    study_digest: str
    boundaries: tuple[ReligionLikeBoundary, ...]
    final_committed_tick: int
    seal_reason: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", _require_token("run_id", self.run_id))
        object.__setattr__(
            self,
            "study_digest",
            _require_digest("study_digest", self.study_digest),
        )
        boundaries = _require_ordered(
            "boundaries",
            self.boundaries,
            ReligionLikeBoundary,
            max_items=MAX_SERIES_BOUNDARIES,
        )
        if not boundaries:
            _invalid("religion_like_evidence_empty_series")
        previous_tick = -1
        for boundary in boundaries:
            if boundary.run_id != self.run_id:
                _invalid("religion_like_evidence_run_mismatch")
            if boundary.study_digest != self.study_digest:
                _invalid("religion_like_evidence_study_mismatch")
            if boundary.boundary_tick != previous_tick + 1:
                _invalid("religion_like_evidence_sequence")
            previous_tick = boundary.boundary_tick
        if boundaries[0].boundary_tick != 0:
            _invalid("religion_like_evidence_sequence")
        final_tick = require_exact_nonneg_int(
            "final_committed_tick", self.final_committed_tick
        )
        if final_tick < boundaries[-1].boundary_tick:
            _invalid("religion_like_evidence_sequence")
        if self.seal_reason is not None:
            object.__setattr__(
                self,
                "seal_reason",
                _require_token("seal_reason", self.seal_reason),
            )
        object.__setattr__(self, "final_committed_tick", final_tick)

    @property
    def end_tick(self) -> int:
        return self.boundaries[-1].boundary_tick

    def boundary(self, tick: int) -> ReligionLikeBoundary | None:
        if type(tick) is not int or tick < 0 or tick > self.end_tick:
            return None
        return self.boundaries[tick]

    def __repr__(self) -> str:
        return (
            f"ReligionLikeSeries(run_id={self.run_id!r}, "
            f"end_tick={self.end_tick}, "
            f"final_tick={self.final_committed_tick}, "
            f"boundaries={len(self.boundaries)}, "
            f"sealed={self.seal_reason is not None})"
        )


@dataclass(slots=True)
class NativeScanBudget:
    """Shared per-boundary native inspection budget."""

    limit: int = MAX_BOUNDARY_SCAN
    used: int = 0

    def __post_init__(self) -> None:
        require_exact_nonneg_int("limit", self.limit)
        require_exact_nonneg_int("used", self.used)

    def charge(self, count: int = 1) -> None:
        amount = require_exact_nonneg_int("count", count)
        if self.used + amount > self.limit:
            _invalid("religion_like_evidence_boundary_budget")
        self.used += amount


@dataclass(frozen=True, slots=True)
class OwnerLaneProjection:
    """Coded rows and coverage for one owner across selected lanes."""

    owner_id: str
    rows: tuple[CodedEvidenceRow, ...]
    coverage: tuple[OwnerLaneCoverage, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "owner_id", _require_token("owner_id", self.owner_id)
        )
        rows = _require_ordered(
            "rows", self.rows, CodedEvidenceRow, max_items=MAX_BOUNDARY_SCAN
        )
        for row in rows:
            if row.owner_id != self.owner_id:
                _invalid("religion_like_evidence_ownership")
        coverage = _require_ordered(
            "coverage",
            self.coverage,
            OwnerLaneCoverage,
            max_items=len(LANES),
        )
        for entry in coverage:
            if entry.owner_id != self.owner_id:
                _invalid("religion_like_evidence_ownership")
        if len({entry.lane for entry in coverage}) != len(coverage):
            _invalid("religion_like_evidence_duplicate_key")
        object.__setattr__(self, "rows", rows)
        object.__setattr__(self, "coverage", coverage)


def _narrative_refs(variant: NarrativeVariant) -> tuple[tuple[str, str], ...]:
    refs: list[tuple[str, str]] = []
    for item in variant.evidence:
        refs.append(("evidence", item.evidence_id))
    if variant.source_event_id is not None:
        refs.append(("event", variant.source_event_id))
    if variant.source_memory_id is not None:
        refs.append(("memory", variant.source_memory_id))
    if variant.reconstruction_id is not None:
        refs.append(("reconstruction", variant.reconstruction_id))
    if variant.transmission_root_id is not None:
        refs.append(("declared_root", variant.transmission_root_id))
    return tuple(refs)


def _project_narrative_lane(
    ledger: NarrativeLedger,
    *,
    lane: str,
    selectors: Mapping[tuple[object, ...], str],
    run_id: str,
    owner_id: str,
    budget: NativeScanBudget,
) -> tuple[list[CodedEvidenceRow], OwnerLaneCoverage]:
    rows: list[CodedEvidenceRow] = []
    for variant in sorted(ledger.variants, key=lambda item: item.variant_id):
        budget.charge(1)
        if variant.owner_id.value != owner_id:
            _invalid("religion_like_evidence_owner_mismatch")
        selector_id = selectors.get((variant.content_fingerprint,))
        if selector_id is None:
            continue
        if variant.status is not NarrativeStatus.ACTIVE:
            continue
        if lane == "myths":
            if variant.repetition_count < 2 or not variant.evidence:
                continue
        else:
            if variant.source_event_id is None and not variant.record_refs:
                continue
        budget.charge(
            len(variant.evidence)
            + len(variant.record_refs)
            + len(variant.parent_variant_ids)
        )
        parents = tuple(
            NativeSourceRef(
                run_id=run_id,
                owner_id=owner_id,
                source_kind="narrative",
                native_id=parent_id,
            )
            for parent_id in variant.parent_variant_ids
        )
        records = tuple(
            (
                record.record_id,
                record.observed_revision,
                record.role.value,
            )
            for record in variant.record_refs
        )
        rows.append(
            CodedEvidenceRow(
                owner_id=owner_id,
                lane=lane,
                selector_id=selector_id,
                source_ref=NativeSourceRef(
                    run_id=run_id,
                    owner_id=owner_id,
                    source_kind="narrative",
                    native_id=variant.variant_id,
                ),
                refs=_narrative_refs(variant),
                record_refs=records,
                narrative_parents=parents,
                first_tick=variant.first_tick,
            )
        )
    status = "observed_retained"
    return rows, OwnerLaneCoverage(
        owner_id=owner_id, lane=lane, status=status
    )


def _project_convention_lane(
    ledger: ConventionLedger,
    *,
    selectors: Mapping[tuple[object, ...], str],
    run_id: str,
    owner_id: str,
    boundary_tick: int,
    budget: NativeScanBudget,
) -> tuple[list[CodedEvidenceRow], OwnerLaneCoverage]:
    rows: list[CodedEvidenceRow] = []
    for belief in sorted(ledger.beliefs, key=lambda item: item.belief_id):
        budget.charge(1)
        if belief.owner_id.value != owner_id:
            _invalid("religion_like_evidence_owner_mismatch")
        if belief.status is not ConventionStatus.ACTIVE:
            continue
        content = belief.content
        key = (
            content.situation.value,
            content.usual_action,
            None if content.location_id is None else content.location_id.value,
            None if content.day_phase is None else content.day_phase.value,
            content.counterpart_class.value,
            None if content.counterpart_id is None else content.counterpart_id.value,
        )
        selector_id = selectors.get(key)
        if selector_id is None:
            continue
        observed: list[ConventionEvidenceItem] = []
        for item in belief.evidence:
            budget.charge(1)
            if item.tick > boundary_tick:
                _invalid("religion_like_evidence_native_tick_mismatch")
            if (
                item.channel is ConventionEvidenceChannel.OBSERVED
                and item.tick < boundary_tick
            ):
                observed.append(item)
        if not observed:
            continue
        witnesses = tuple(
            sorted(
                {
                    (item.tick, item.lineage_ref)
                    for item in observed
                }
            )
        )
        rows.append(
            CodedEvidenceRow(
                owner_id=owner_id,
                lane="rituals",
                selector_id=selector_id,
                source_ref=NativeSourceRef(
                    run_id=run_id,
                    owner_id=owner_id,
                    source_kind="convention",
                    native_id=belief.belief_id,
                ),
                refs=tuple(
                    ("evidence", item.evidence_id) for item in observed
                ),
                observation_witnesses=witnesses,
            )
        )
    return rows, OwnerLaneCoverage(
        owner_id=owner_id, lane="rituals", status="observed_retained"
    )


def _project_symbolic_lane(
    ledger: SymbolicLedger,
    *,
    selectors: Mapping[tuple[object, ...], str],
    run_id: str,
    owner_id: str,
    boundary_tick: int,
    budget: NativeScanBudget,
) -> tuple[list[CodedEvidenceRow], OwnerLaneCoverage]:
    rows: list[CodedEvidenceRow] = []
    for composition in sorted(
        ledger.compositions, key=lambda item: item.composition_id
    ):
        budget.charge(1)
        if composition.owner_id.value != owner_id:
            _invalid("religion_like_evidence_owner_mismatch")
        if composition.status is not SymbolicStatus.ACTIVE:
            continue
        hypothesis = composition.referent_hypothesis
        if hypothesis is None:
            continue
        key = (
            composition.kind.value,
            composition.parts[0],
            composition.parts[1],
            hypothesis.referent_kind.value,
        )
        selector_id = selectors.get(key)
        if selector_id is None:
            continue
        for item in composition.evidence:
            budget.charge(1)
            if item.tick > boundary_tick:
                _invalid("religion_like_evidence_native_tick_mismatch")
        rows.append(
            CodedEvidenceRow(
                owner_id=owner_id,
                lane="symbols",
                selector_id=selector_id,
                source_ref=NativeSourceRef(
                    run_id=run_id,
                    owner_id=owner_id,
                    source_kind="symbolic_composition",
                    native_id=composition.composition_id,
                ),
                refs=tuple(
                    ("evidence", item.evidence_id)
                    for item in composition.evidence
                ),
                sense_revision=composition.sense_revision,
            )
        )
    return rows, OwnerLaneCoverage(
        owner_id=owner_id, lane="symbols", status="observed_retained"
    )


def _project_norm_lane(
    ledger: NormLedger,
    *,
    selectors: Mapping[tuple[object, ...], str],
    run_id: str,
    owner_id: str,
    boundary_tick: int,
    budget: NativeScanBudget,
) -> tuple[list[CodedEvidenceRow], OwnerLaneCoverage]:
    rows: list[CodedEvidenceRow] = []
    for belief in sorted(ledger.beliefs, key=lambda item: item.belief_id):
        budget.charge(1)
        if belief.owner_id.value != owner_id:
            _invalid("religion_like_evidence_owner_mismatch")
        if belief.status is not NormStatus.ACTIVE:
            continue
        context = belief.context
        if (
            context.window_until_tick is not None
            and boundary_tick - 1 > context.window_until_tick
        ):
            continue
        key = (
            context.pattern.value,
            belief.expectation.value,
            None if context.location_id is None else context.location_id.value,
            None
            if context.counterpart_id is None
            else context.counterpart_id.value,
        )
        selector_id = selectors.get(key)
        if selector_id is None:
            continue
        for item in belief.evidence:
            budget.charge(1)
            if item.tick > boundary_tick:
                _invalid("religion_like_evidence_native_tick_mismatch")
        rows.append(
            CodedEvidenceRow(
                owner_id=owner_id,
                lane="norms",
                selector_id=selector_id,
                source_ref=NativeSourceRef(
                    run_id=run_id,
                    owner_id=owner_id,
                    source_kind="norm",
                    native_id=belief.belief_id,
                ),
                refs=tuple(
                    ("evidence", item.evidence_id)
                    for item in belief.evidence
                ),
            )
        )
    return rows, OwnerLaneCoverage(
        owner_id=owner_id, lane="norms", status="observed_retained"
    )


def _project_institution_lane(
    ledger: InstitutionConceptLedger,
    *,
    selectors: Mapping[tuple[object, ...], str],
    run_id: str,
    owner_id: str,
    boundary_tick: int,
    budget: NativeScanBudget,
) -> tuple[list[CodedEvidenceRow], OwnerLaneCoverage]:
    rows: list[CodedEvidenceRow] = []
    for concept in sorted(ledger.concepts, key=lambda item: item.concept_id):
        budget.charge(1)
        if concept.owner_id.value != owner_id:
            _invalid("religion_like_evidence_owner_mismatch")
        if concept.status is not InstitutionConceptStatus.RECOGNIZED:
            continue
        if concept.procedure_recurrence <= 0.0:
            continue
        qualifying: dict[str, set[tuple[str, str]]] = {}
        for item in concept.evidence:
            budget.charge(1)
            if item.tick > boundary_tick:
                _invalid("religion_like_evidence_native_tick_mismatch")
            if item.pattern is not InstitutionPatternChannel.PROCEDURE_RECURRENCE:
                continue
            if item.anchor_digest not in concept.anchor_digests:
                continue
            selector_id = selectors.get((item.anchor_digest,))
            if selector_id is None:
                continue
            refs = qualifying.setdefault(selector_id, set())
            refs.add(("evidence", item.evidence_id))
            refs.add(("observation_lineage", item.lineage_ref))
        for selector_id in sorted(qualifying):
            rows.append(
                CodedEvidenceRow(
                    owner_id=owner_id,
                    lane="institutions",
                    selector_id=selector_id,
                    source_ref=NativeSourceRef(
                        run_id=run_id,
                        owner_id=owner_id,
                        source_kind="institution_concept",
                        native_id=concept.concept_id,
                    ),
                    refs=tuple(sorted(qualifying[selector_id])),
                )
            )
    return rows, OwnerLaneCoverage(
        owner_id=owner_id,
        lane="institutions",
        status="observed_retained",
    )


def _project_identity_lane(
    ledger: GroupLedger,
    *,
    selectors: Mapping[tuple[object, ...], str],
    run_id: str,
    owner_id: str,
    boundary_tick: int,
    budget: NativeScanBudget,
) -> tuple[list[CodedEvidenceRow], OwnerLaneCoverage]:
    rows: list[CodedEvidenceRow] = []
    for belief in sorted(ledger.beliefs, key=lambda item: item.belief_id):
        budget.charge(1)
        if belief.owner_id.value != owner_id:
            _invalid("religion_like_evidence_owner_mismatch")
        if belief.status is not GroupStatus.ACTIVE:
            continue
        if belief.stance is not GroupStance.WE or not belief.social_evidence:
            continue
        members = tuple(sorted(member.value for member in belief.member_ids))
        if owner_id not in members:
            continue
        selector_id = selectors.get((GroupStance.WE.value, *members))
        if selector_id is None:
            continue
        for item in belief.evidence:
            budget.charge(1)
            if item.tick > boundary_tick:
                _invalid("religion_like_evidence_native_tick_mismatch")
        rows.append(
            CodedEvidenceRow(
                owner_id=owner_id,
                lane="identity",
                selector_id=selector_id,
                source_ref=NativeSourceRef(
                    run_id=run_id,
                    owner_id=owner_id,
                    source_kind="group_membership",
                    native_id=belief.belief_id,
                ),
                refs=tuple(
                    sorted(
                        {
                            ("evidence", item.evidence_id)
                            for item in belief.evidence
                        }
                        | {
                            ("observation_lineage", item.lineage_ref)
                            for item in belief.evidence
                        }
                    )
                ),
            )
        )
    return rows, OwnerLaneCoverage(
        owner_id=owner_id, lane="identity", status="observed_retained"
    )


def _project_authority_lane(
    ledger: OfficeConceptLedger,
    *,
    selectors: Mapping[tuple[object, ...], str],
    run_id: str,
    owner_id: str,
    boundary_tick: int,
    budget: NativeScanBudget,
) -> tuple[list[CodedEvidenceRow], OwnerLaneCoverage]:
    rows: list[CodedEvidenceRow] = []
    partial = False
    for concept in sorted(ledger.concepts, key=lambda item: item.office_id):
        budget.charge(1)
        if concept.owner_id.value != owner_id:
            _invalid("religion_like_evidence_owner_mismatch")
        if concept.status is not OfficeConceptStatus.RECOGNIZED:
            continue
        evidence_by_id: dict[str, OfficeEvidence] = {}
        for item in concept.evidence:
            budget.charge(1)
            if item.tick > boundary_tick:
                _invalid("religion_like_evidence_native_tick_mismatch")
            evidence_by_id[item.evidence_id] = item
        qualifying: dict[str, set[tuple[str, str]]] = {}
        for authority in sorted(
            concept.authorities, key=lambda item: item.authority_id
        ):
            budget.charge(1)
            selector_id = selectors.get(
                (
                    concept.function.value,
                    concept.context_key,
                    authority.kind.value,
                )
            )
            if selector_id is None:
                continue
            if authority.strength <= 0.0:
                continue
            unresolved = tuple(
                evidence_id
                for evidence_id in authority.evidence_ids
                if evidence_id not in evidence_by_id
            )
            if unresolved and concept.pruned_evidence_count > 0:
                partial = True
            resolved = tuple(
                evidence_id
                for evidence_id in authority.evidence_ids
                if evidence_id in evidence_by_id
            )
            if not resolved:
                continue
            refs = qualifying.setdefault(selector_id, set())
            refs.add(("authority", authority.authority_id))
            for evidence_id in resolved:
                refs.add(("evidence", evidence_id))
                refs.add(
                    (
                        "observation_lineage",
                        evidence_by_id[evidence_id].lineage_ref,
                    )
                )
        for selector_id in sorted(qualifying):
            rows.append(
                CodedEvidenceRow(
                    owner_id=owner_id,
                    lane="authority_roles",
                    selector_id=selector_id,
                    source_ref=NativeSourceRef(
                        run_id=run_id,
                        owner_id=owner_id,
                        source_kind="office",
                        native_id=concept.office_id,
                    ),
                    refs=tuple(sorted(qualifying[selector_id])),
                )
            )
    if partial:
        return rows, OwnerLaneCoverage(
            owner_id=owner_id,
            lane="authority_roles",
            status="partial_retained",
            reason_code="native_pruned",
        )
    return rows, OwnerLaneCoverage(
        owner_id=owner_id,
        lane="authority_roles",
        status="observed_retained",
    )


def _selector_map(
    selectors: Sequence[ReligionLikeSelector],
) -> dict[tuple[object, ...], str]:
    return {
        selector.source_key: selector.selector_id for selector in selectors
    }


def project_religion_like_owner(
    checkpoint: AgentRuntimeCheckpoint,
    *,
    run_id: str,
    owner_id: str,
    boundary_tick: int,
    study: ReligionLikeStudy,
    budget: NativeScanBudget | None = None,
) -> OwnerLaneProjection:
    """Project one owner's selected native ledgers into coded evidence rows.

    Pure and silent: never mutates native state, resolves no external truth,
    and reports unavailable or partial retained coverage separately from an
    observed empty lane.
    """

    if type(checkpoint) is not AgentRuntimeCheckpoint:
        _invalid("religion_like_evidence_invalid_input")
    if type(study) is not ReligionLikeStudy:
        _invalid("religion_like_evidence_invalid_study")
    stable_run = _require_token("run_id", run_id)
    stable_owner = _require_token("owner_id", owner_id)
    boundary = require_exact_nonneg_int("boundary_tick", boundary_tick)
    if checkpoint.agent_id.value != stable_owner:
        _invalid("religion_like_evidence_owner_mismatch")
    if checkpoint.status is not AgentRuntimeStatus.ACTIVE:
        _invalid("religion_like_evidence_owner_mismatch")
    scan = budget if budget is not None else NativeScanBudget()

    rows: list[CodedEvidenceRow] = []
    coverage: list[OwnerLaneCoverage] = []
    for lane in study.selected_lanes:
        selectors = _selector_map(study.selectors_for_lane(lane))
        if lane in {"myths", "historical_narratives"}:
            ledger = checkpoint.cultural_narratives
            if ledger is None:
                coverage.append(
                    OwnerLaneCoverage(
                        owner_id=stable_owner,
                        lane=lane,
                        status="unavailable",
                        reason_code="ledger_unavailable",
                    )
                )
                continue
            if type(ledger) is not NarrativeLedger:
                coverage.append(
                    OwnerLaneCoverage(
                        owner_id=stable_owner,
                        lane=lane,
                        status="unavailable",
                        reason_code="ledger_unsupported",
                    )
                )
                continue
            if ledger.owner_id.value != stable_owner:
                _invalid("religion_like_evidence_owner_mismatch")
            lane_rows, lane_coverage = _project_narrative_lane(
                ledger,
                lane=lane,
                selectors=selectors,
                run_id=stable_run,
                owner_id=stable_owner,
                budget=scan,
            )
        elif lane == "rituals":
            ledger = checkpoint.social_conventions
            if ledger is None:
                coverage.append(
                    OwnerLaneCoverage(
                        owner_id=stable_owner,
                        lane=lane,
                        status="unavailable",
                        reason_code="ledger_unavailable",
                    )
                )
                continue
            if type(ledger) is not ConventionLedger:
                coverage.append(
                    OwnerLaneCoverage(
                        owner_id=stable_owner,
                        lane=lane,
                        status="unavailable",
                        reason_code="ledger_unsupported",
                    )
                )
                continue
            if ledger.owner_id.value != stable_owner:
                _invalid("religion_like_evidence_owner_mismatch")
            lane_rows, lane_coverage = _project_convention_lane(
                ledger,
                selectors=selectors,
                run_id=stable_run,
                owner_id=stable_owner,
                boundary_tick=boundary,
                budget=scan,
            )
        elif lane == "symbols":
            ledger = checkpoint.symbolic_language
            if ledger is None:
                coverage.append(
                    OwnerLaneCoverage(
                        owner_id=stable_owner,
                        lane=lane,
                        status="unavailable",
                        reason_code="ledger_unavailable",
                    )
                )
                continue
            if type(ledger) is not SymbolicLedger:
                coverage.append(
                    OwnerLaneCoverage(
                        owner_id=stable_owner,
                        lane=lane,
                        status="unavailable",
                        reason_code="ledger_unsupported",
                    )
                )
                continue
            if ledger.owner_id.value != stable_owner:
                _invalid("religion_like_evidence_owner_mismatch")
            lane_rows, lane_coverage = _project_symbolic_lane(
                ledger,
                selectors=selectors,
                run_id=stable_run,
                owner_id=stable_owner,
                boundary_tick=boundary,
                budget=scan,
            )
        elif lane == "norms":
            ledger = checkpoint.social_norms
            if ledger is None:
                coverage.append(
                    OwnerLaneCoverage(
                        owner_id=stable_owner,
                        lane=lane,
                        status="unavailable",
                        reason_code="ledger_unavailable",
                    )
                )
                continue
            if type(ledger) is not NormLedger:
                coverage.append(
                    OwnerLaneCoverage(
                        owner_id=stable_owner,
                        lane=lane,
                        status="unavailable",
                        reason_code="ledger_unsupported",
                    )
                )
                continue
            if ledger.owner_id.value != stable_owner:
                _invalid("religion_like_evidence_owner_mismatch")
            lane_rows, lane_coverage = _project_norm_lane(
                ledger,
                selectors=selectors,
                run_id=stable_run,
                owner_id=stable_owner,
                boundary_tick=boundary,
                budget=scan,
            )
        elif lane == "institutions":
            ledger = checkpoint.institution_concepts
            if ledger is None:
                coverage.append(
                    OwnerLaneCoverage(
                        owner_id=stable_owner,
                        lane=lane,
                        status="unavailable",
                        reason_code="ledger_unavailable",
                    )
                )
                continue
            if type(ledger) is not InstitutionConceptLedger:
                coverage.append(
                    OwnerLaneCoverage(
                        owner_id=stable_owner,
                        lane=lane,
                        status="unavailable",
                        reason_code="ledger_unsupported",
                    )
                )
                continue
            if ledger.owner_id.value != stable_owner:
                _invalid("religion_like_evidence_owner_mismatch")
            lane_rows, lane_coverage = _project_institution_lane(
                ledger,
                selectors=selectors,
                run_id=stable_run,
                owner_id=stable_owner,
                boundary_tick=boundary,
                budget=scan,
            )
        elif lane == "identity":
            ledger = checkpoint.group_formation
            if ledger is None:
                coverage.append(
                    OwnerLaneCoverage(
                        owner_id=stable_owner,
                        lane=lane,
                        status="unavailable",
                        reason_code="ledger_unavailable",
                    )
                )
                continue
            if type(ledger) is not GroupLedger:
                coverage.append(
                    OwnerLaneCoverage(
                        owner_id=stable_owner,
                        lane=lane,
                        status="unavailable",
                        reason_code="ledger_unsupported",
                    )
                )
                continue
            if ledger.owner_id.value != stable_owner:
                _invalid("religion_like_evidence_owner_mismatch")
            lane_rows, lane_coverage = _project_identity_lane(
                ledger,
                selectors=selectors,
                run_id=stable_run,
                owner_id=stable_owner,
                boundary_tick=boundary,
                budget=scan,
            )
        elif lane == "authority_roles":
            ledger = checkpoint.office_concepts
            if ledger is None:
                coverage.append(
                    OwnerLaneCoverage(
                        owner_id=stable_owner,
                        lane=lane,
                        status="unavailable",
                        reason_code="ledger_unavailable",
                    )
                )
                continue
            if type(ledger) is not OfficeConceptLedger:
                coverage.append(
                    OwnerLaneCoverage(
                        owner_id=stable_owner,
                        lane=lane,
                        status="unavailable",
                        reason_code="ledger_unsupported",
                    )
                )
                continue
            if ledger.owner_id.value != stable_owner:
                _invalid("religion_like_evidence_owner_mismatch")
            lane_rows, lane_coverage = _project_authority_lane(
                ledger,
                selectors=selectors,
                run_id=stable_run,
                owner_id=stable_owner,
                boundary_tick=boundary,
                budget=scan,
            )
        else:  # pragma: no cover - closed lane set
            raise AssertionError("unreachable lane")
        rows.extend(lane_rows)
        coverage.append(lane_coverage)
    return OwnerLaneProjection(
        owner_id=stable_owner,
        rows=tuple(rows),
        coverage=tuple(coverage),
    )


def capture_charge(boundary: ReligionLikeBoundary) -> tuple[int, int]:
    """Exact atomic units and UTF-8 byte length for one boundary."""

    if type(boundary) is not ReligionLikeBoundary:
        _invalid("religion_like_evidence_invalid_input")
    return boundary.capture_charge()
