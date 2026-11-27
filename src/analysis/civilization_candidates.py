"""Pure regional candidate detection for civilization-scale analytical systems.

Candidates are evidence-qualified constructs, never entities or partitions.
Detection is deterministic, integer-only, and returns ``insufficient_coverage``
instead of a truncated graph when a declared budget is exhausted.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from itertools import combinations
from typing import Final, Literal

from analysis.civilization_history_evidence import (
    CivilizationEvidenceWindow,
    CivilizationLink,
    CivilizationMember,
)

__all__ = [
    "MAX_CIVILIZATION_VERTEX_PAIRS",
    "MAX_CIVILIZATION_VERTICES",
    "MAX_CIVILIZATION_WITNESS_COMPARISONS",
    "MIN_VERTEX_MEMBERS",
    "CivilizationCandidateDraft",
    "CivilizationCandidateError",
    "CivilizationRegionalPanel",
    "CivilizationVertex",
    "CivilizationWindowDetection",
    "CivilizationWitness",
    "detect_window",
]

_LOG: Final[logging.Logger] = logging.getLogger("analysis.civilization_candidates")

MAX_CIVILIZATION_VERTICES: Final[int] = 512
MAX_CIVILIZATION_VERTEX_PAIRS: Final[int] = 16_384
MAX_CIVILIZATION_WITNESS_COMPARISONS: Final[int] = 65_536
MIN_VERTEX_MEMBERS: Final[int] = 2
_REQUIRED_PROOF_LANES: Final[frozenset[str]] = frozenset(
    {"institutions", "economy", "culture"}
)


class CivilizationCandidateError(ValueError):
    """Fail-closed candidate detection error."""

    def __init__(self, code: str) -> None:
        self.reason_code = code
        super().__init__(code)


def _stable(name: str, value: object) -> str:
    from world.identifiers import require_stable_id

    try:
        return require_stable_id(name, value)
    except (TypeError, ValueError) as exc:
        raise CivilizationCandidateError("civilization_candidate_invalid") from exc


def _int(name: str, value: object) -> int:
    from world.identifiers import require_exact_nonneg_int

    try:
        return require_exact_nonneg_int(name, value)
    except (TypeError, ValueError) as exc:
        raise CivilizationCandidateError("civilization_candidate_invalid") from exc


@dataclass(frozen=True, slots=True)
class CivilizationVertex:
    """One ``(macro-society anchor, region)`` vertex with attributed members."""

    macro_id: str
    region_id: str
    member_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "macro_id", _stable("macro_id", self.macro_id))
        object.__setattr__(self, "region_id", _stable("region_id", self.region_id))
        members = tuple(
            sorted({_stable("member_id", item) for item in self.member_ids})
        )
        if len(members) < MIN_VERTEX_MEMBERS:
            raise CivilizationCandidateError("civilization_candidate_invalid")
        object.__setattr__(self, "member_ids", members)

    @property
    def key(self) -> tuple[str, str]:
        return (self.region_id, self.macro_id)


@dataclass(frozen=True, slots=True)
class CivilizationWitness:
    """One qualified typed link retained with privacy-safe native roots."""

    lane: str
    owner_a: str
    owner_b: str
    root_a: str
    root_b: str
    context_key: str
    carrier_kind: str
    give_kinds: tuple[str, ...] = ()
    take_kinds: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.lane not in _REQUIRED_PROOF_LANES:
            raise CivilizationCandidateError("civilization_candidate_invalid")
        for name in (
            "owner_a",
            "owner_b",
            "root_a",
            "root_b",
            "context_key",
            "carrier_kind",
        ):
            object.__setattr__(self, name, _stable(name, getattr(self, name)))
        if self.owner_a == self.owner_b:
            raise CivilizationCandidateError("civilization_candidate_invalid")
        object.__setattr__(self, "give_kinds", tuple(sorted(set(self.give_kinds))))
        object.__setattr__(self, "take_kinds", tuple(sorted(set(self.take_kinds))))

    @property
    def roots(self) -> frozenset[str]:
        return frozenset((self.root_a, self.root_b))


@dataclass(frozen=True, slots=True)
class CivilizationRegionalPanel:
    """Comparable per-region measures with explicit denominators."""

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
            object.__setattr__(self, name, _int(name, getattr(self, name)))
        object.__setattr__(self, "cohort_counts", tuple(sorted(self.cohort_counts)))
        object.__setattr__(
            self, "exchange_counts", tuple(sorted(self.exchange_counts))
        )
        object.__setattr__(
            self, "cultural_counts", tuple(sorted(self.cultural_counts))
        )


@dataclass(frozen=True, slots=True)
class CivilizationCandidateDraft:
    """One overlapping candidate with internal owners and typed witnesses."""

    candidate_key: str
    window_index: int
    tick_start: int
    tick_end: int
    vertices: tuple[CivilizationVertex, ...]
    membership: tuple[CivilizationMember, ...]
    witnesses: tuple[CivilizationWitness, ...]
    proof_witnesses: tuple[CivilizationWitness, ...]
    panels: tuple[CivilizationRegionalPanel, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "candidate_key", _stable("candidate_key", self.candidate_key)
        )
        object.__setattr__(
            self, "window_index", _int("window_index", self.window_index)
        )
        object.__setattr__(self, "tick_start", _int("tick_start", self.tick_start))
        object.__setattr__(self, "tick_end", _int("tick_end", self.tick_end))
        vertices = tuple(sorted(self.vertices, key=lambda row: row.key))
        if len({row.key for row in vertices}) != len(vertices):
            raise CivilizationCandidateError("civilization_candidate_invalid")
        if len({row.region_id for row in vertices}) < 2:
            raise CivilizationCandidateError("civilization_candidate_invalid")
        object.__setattr__(self, "vertices", vertices)
        membership = tuple(
            sorted(
                {row.agent_id: row for row in self.membership}.values(),
                key=lambda row: row.agent_id,
            )
        )
        object.__setattr__(self, "membership", membership)
        member_ids = frozenset(row.agent_id for row in membership)
        if not member_ids:
            raise CivilizationCandidateError("civilization_candidate_invalid")
        if any(not set(vertex.member_ids) <= member_ids for vertex in vertices):
            raise CivilizationCandidateError("civilization_candidate_invalid")
        witnesses = tuple(
            sorted(
                self.witnesses,
                key=lambda row: (
                    row.lane,
                    row.owner_a,
                    row.owner_b,
                    row.context_key,
                ),
            )
        )
        object.__setattr__(self, "witnesses", witnesses)
        proof = tuple(
            sorted(
                self.proof_witnesses,
                key=lambda row: (row.lane, row.context_key),
            )
        )
        if {row.lane for row in proof} != _REQUIRED_PROOF_LANES:
            raise CivilizationCandidateError("civilization_candidate_proof")
        object.__setattr__(self, "proof_witnesses", proof)
        panels = tuple(sorted(self.panels, key=lambda row: row.region_id))
        regions = tuple(sorted({row.region_id for row in vertices}))
        if tuple(row.region_id for row in panels) != regions:
            raise CivilizationCandidateError("civilization_candidate_invalid")
        object.__setattr__(self, "panels", panels)

    @property
    def member_ids(self) -> tuple[str, ...]:
        return tuple(row.agent_id for row in self.membership)

    @property
    def region_ids(self) -> tuple[str, ...]:
        return tuple(sorted({row.region_id for row in self.vertices}))


@dataclass(frozen=True, slots=True)
class CivilizationWindowDetection:
    """One window's closed detection result."""

    window_index: int
    tick_start: int
    tick_end: int
    status: Literal["matched", "complete_no_match", "insufficient_coverage"]
    candidates: tuple[CivilizationCandidateDraft, ...]
    reason_code: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "window_index", _int("window_index", self.window_index)
        )
        object.__setattr__(self, "tick_start", _int("tick_start", self.tick_start))
        object.__setattr__(self, "tick_end", _int("tick_end", self.tick_end))
        if self.status not in {
            "matched",
            "complete_no_match",
            "insufficient_coverage",
        }:
            raise CivilizationCandidateError("civilization_candidate_invalid")
        if self.status == "insufficient_coverage" and self.candidates:
            raise CivilizationCandidateError("civilization_candidate_invalid")
        if self.status == "matched" and not self.candidates:
            raise CivilizationCandidateError("civilization_candidate_invalid")
        if self.status == "complete_no_match" and self.candidates:
            raise CivilizationCandidateError("civilization_candidate_invalid")
        keys = [row.candidate_key for row in self.candidates]
        if keys != sorted(set(keys)):
            raise CivilizationCandidateError("civilization_candidate_invalid")


def _vertices(
    window: CivilizationEvidenceWindow,
) -> tuple[tuple[CivilizationVertex, ...], str | None]:
    by_agent = {row.agent_id: row for row in window.members}
    vertices: list[CivilizationVertex] = []
    for anchor in window.macro_anchors:
        grouped: dict[str, list[str]] = {}
        for member_id in anchor.member_ids:
            member = by_agent.get(member_id)
            if member is None:
                continue
            grouped.setdefault(member.region_id, []).append(member_id)
        for region_id, member_ids in sorted(grouped.items()):
            if len(member_ids) < MIN_VERTEX_MEMBERS:
                continue
            vertices.append(
                CivilizationVertex(
                    macro_id=anchor.macro_id,
                    region_id=region_id,
                    member_ids=tuple(member_ids),
                )
            )
    vertices.sort(key=lambda row: row.key)
    if len(vertices) > MAX_CIVILIZATION_VERTICES:
        return (), "budget_exceeded"
    return tuple(vertices), None


def _pair_links(
    window: CivilizationEvidenceWindow,
    vertices: tuple[CivilizationVertex, ...],
) -> tuple[dict[tuple[int, int], list[CivilizationWitness]], str | None]:
    by_owner: dict[str, list[int]] = {}
    for index, vertex in enumerate(vertices):
        for member_id in vertex.member_ids:
            by_owner.setdefault(member_id, []).append(index)
    pairs: dict[tuple[int, int], list[CivilizationWitness]] = {}
    associations = 0
    links: list[CivilizationLink] = [
        *window.institution_links,
        *window.exchange_links,
        *window.cultural_links,
    ]
    for link in links:
        for left in by_owner.get(link.owner_a, ()):
            for right in by_owner.get(link.owner_b, ()):
                if left == right:
                    continue
                if vertices[left].region_id == vertices[right].region_id:
                    continue
                associations += 2
                if associations > MAX_CIVILIZATION_VERTEX_PAIRS:
                    return {}, "budget_exceeded"
                key = (min(left, right), max(left, right))
                pairs.setdefault(key, []).append(
                    CivilizationWitness(
                        lane=link.lane,
                        owner_a=link.owner_a,
                        owner_b=link.owner_b,
                        root_a=link.owner_a_key,
                        root_b=link.owner_b_key,
                        context_key=link.context_key,
                        carrier_kind=link.carrier_kind,
                        give_kinds=link.give_kinds,
                        take_kinds=link.take_kinds,
                    )
                )
    return pairs, None


def _admissible(
    witnesses: list[CivilizationWitness],
) -> tuple[tuple[CivilizationWitness, ...], bool]:
    """Pick witnesses from disjoint-root lanes; report a three-lane proof."""
    by_lane: dict[str, list[CivilizationWitness]] = {}
    for witness in witnesses:
        by_lane.setdefault(witness.lane, []).append(witness)
    chosen: list[CivilizationWitness] = []
    used_roots: set[str] = set()
    for lane in sorted(by_lane):
        for witness in sorted(
            by_lane[lane],
            key=lambda row: (row.owner_a, row.owner_b, row.context_key),
        ):
            if used_roots & witness.roots:
                continue
            chosen.append(witness)
            used_roots |= witness.roots
            break
    return tuple(chosen), len({row.lane for row in chosen}) >= 2


def _candidate_key(
    vertices: tuple[CivilizationVertex, ...],
    proof: tuple[CivilizationWitness, ...],
) -> str:
    payload = "|".join(
        (
            "civilization-candidate.v1",
            ",".join(f"{row.region_id}:{row.macro_id}" for row in vertices),
            ",".join(sorted(row.lane for row in proof)),
        )
    )
    return "civ-candidate:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _components(
    vertices: tuple[CivilizationVertex, ...],
    qualified: dict[tuple[int, int], tuple[CivilizationWitness, ...]],
) -> list[tuple[int, ...]]:
    adjacency: dict[int, set[int]] = {index: set() for index in range(len(vertices))}
    for left, right in qualified:
        adjacency[left].add(right)
        adjacency[right].add(left)
    seen: set[int] = set()
    components: list[tuple[int, ...]] = []
    for index in range(len(vertices)):
        if index in seen:
            continue
        stack = [index]
        component: set[int] = set()
        while stack:
            current = stack.pop()
            if current in component:
                continue
            component.add(current)
            stack.extend(adjacency[current] - component)
        seen |= component
        components.append(tuple(sorted(component)))
    components.sort()
    return components


def _component_proof(
    component: tuple[int, ...],
    qualified: dict[tuple[int, int], tuple[CivilizationWitness, ...]],
) -> tuple[CivilizationWitness, ...]:
    candidates: dict[str, list[CivilizationWitness]] = {}
    comparisons = 0
    for left, right in combinations(component, 2):
        key = (min(left, right), max(left, right))
        for witness in qualified.get(key, ()):
            candidates.setdefault(witness.lane, []).append(witness)
            comparisons += 1
    if comparisons > MAX_CIVILIZATION_WITNESS_COMPARISONS:
        return ()
    lanes = [lane for lane in sorted(candidates) if candidates[lane]]
    if set(lanes) != _REQUIRED_PROOF_LANES:
        return ()
    for first in candidates["institutions"]:
        for second in candidates["economy"]:
            comparisons += 1
            if comparisons > MAX_CIVILIZATION_WITNESS_COMPARISONS:
                return ()
            if first.roots & second.roots:
                continue
            for third in candidates["culture"]:
                comparisons += 1
                if comparisons > MAX_CIVILIZATION_WITNESS_COMPARISONS:
                    return ()
                if first.roots & third.roots or second.roots & third.roots:
                    continue
                return (first, second, third)
    return ()


def _panels(
    membership: tuple[CivilizationMember, ...],
    witnesses: tuple[CivilizationWitness, ...],
) -> tuple[CivilizationRegionalPanel, ...]:
    members_by_id = {row.agent_id: row for row in membership}
    owners: dict[str, set[str]] = {}
    for member in membership:
        owners.setdefault(member.region_id, set()).add(member.agent_id)
    institution_ids: dict[str, set[str]] = {region: set() for region in owners}
    exchange: dict[str, dict[tuple[str, str], set[str]]] = {
        region: {} for region in owners
    }
    cultural: dict[str, dict[str, set[str]]] = {region: {} for region in owners}
    for witness in witnesses:
        region_a = members_by_id[witness.owner_a].region_id
        region_b = members_by_id[witness.owner_b].region_id
        if witness.lane == "institutions":
            institution_ids[region_a].add(witness.root_a)
            institution_ids[region_b].add(witness.root_b)
        elif witness.lane == "economy":
            for region, give, take in (
                (region_a, witness.give_kinds, witness.take_kinds),
                (region_b, witness.take_kinds, witness.give_kinds),
            ):
                for kind in give:
                    exchange[region].setdefault(("outbound", kind), set()).add(
                        witness.context_key
                    )
                for kind in take:
                    exchange[region].setdefault(("inbound", kind), set()).add(
                        witness.context_key
                    )
        elif witness.lane == "culture":
            for region in (region_a, region_b):
                cultural[region].setdefault("technology", set()).add(
                    witness.context_key
                )

    panels: list[CivilizationRegionalPanel] = []
    for region_id in sorted(owners):
        region_members = owners[region_id]
        cohort_counts: dict[str, int] = {}
        for member_id in region_members:
            cohort = members_by_id[member_id].cohort_id
            cohort_counts[cohort] = cohort_counts.get(cohort, 0) + 1
        exchange_counts = tuple(
            sorted(
                (f"{direction}:{kind}", len(keys))
                for (direction, kind), keys in exchange[region_id].items()
            )
        )
        receipt_denominator = len(
            {key for keys in exchange[region_id].values() for key in keys}
        )
        panels.append(
            CivilizationRegionalPanel(
                region_id=region_id,
                occupant_count=len(region_members),
                cohort_counts=tuple(sorted(cohort_counts.items())),
                institution_count=len(institution_ids[region_id]),
                institution_owner_denominator=len(region_members),
                exchange_counts=exchange_counts,
                exchange_receipt_denominator=receipt_denominator,
                cultural_counts=tuple(
                    ("technology", len(keys))
                    for keys in cultural[region_id].values()
                ),
                cultural_owner_denominator=len(region_members),
            )
        )
    return tuple(panels)


def _build_candidate(
    *,
    window: CivilizationEvidenceWindow,
    vertices: tuple[CivilizationVertex, ...],
    membership: tuple[CivilizationMember, ...],
    witnesses: tuple[CivilizationWitness, ...],
    proof: tuple[CivilizationWitness, ...],
) -> CivilizationCandidateDraft:
    ordered_vertices = tuple(sorted(vertices, key=lambda row: row.key))
    return CivilizationCandidateDraft(
        candidate_key=_candidate_key(ordered_vertices, proof),
        window_index=window.window_index,
        tick_start=window.tick_start,
        tick_end=window.tick_end,
        vertices=ordered_vertices,
        membership=membership,
        witnesses=witnesses,
        proof_witnesses=proof,
        panels=_panels(membership, witnesses),
    )


def detect_window(window: CivilizationEvidenceWindow) -> CivilizationWindowDetection:
    """Detect multi-region candidate systems in one complete study window."""

    if type(window) is not CivilizationEvidenceWindow:
        raise TypeError("window must be CivilizationEvidenceWindow")
    if window.status != "complete":
        _LOG.debug(
            "civilization_detection_skipped index=%s status=%s",
            window.window_index,
            window.status,
        )
        return CivilizationWindowDetection(
            window_index=window.window_index,
            tick_start=window.tick_start,
            tick_end=window.tick_end,
            status="insufficient_coverage",
            candidates=(),
            reason_code="window_incomplete",
        )
    if not window.members:
        return CivilizationWindowDetection(
            window_index=window.window_index,
            tick_start=window.tick_start,
            tick_end=window.tick_end,
            status="complete_no_match",
            candidates=(),
        )

    vertices, budget_reason = _vertices(window)
    if budget_reason is not None:
        return CivilizationWindowDetection(
            window_index=window.window_index,
            tick_start=window.tick_start,
            tick_end=window.tick_end,
            status="insufficient_coverage",
            candidates=(),
            reason_code=budget_reason,
        )
    pairs, budget_reason = _pair_links(window, vertices)
    if budget_reason is not None:
        return CivilizationWindowDetection(
            window_index=window.window_index,
            tick_start=window.tick_start,
            tick_end=window.tick_end,
            status="insufficient_coverage",
            candidates=(),
            reason_code=budget_reason,
        )

    qualified: dict[tuple[int, int], tuple[CivilizationWitness, ...]] = {}
    for pair, witnesses in sorted(pairs.items()):
        _, qualifies = _admissible(witnesses)
        if qualifies:
            qualified[pair] = tuple(witnesses)
    if not qualified:
        return CivilizationWindowDetection(
            window_index=window.window_index,
            tick_start=window.tick_start,
            tick_end=window.tick_end,
            status="complete_no_match",
            candidates=(),
        )

    members_by_id = {row.agent_id: row for row in window.members}
    candidates: list[CivilizationCandidateDraft] = []
    for component in _components(vertices, qualified):
        regions = {vertices[index].region_id for index in component}
        if len(regions) < 2:
            continue
        proof = _component_proof(component, qualified)
        if not proof:
            continue
        component_vertices = tuple(vertices[index] for index in component)
        component_witnesses: list[CivilizationWitness] = []
        for left, right in combinations(component, 2):
            key = (min(left, right), max(left, right))
            component_witnesses.extend(qualified.get(key, ()))
        membership = tuple(
            sorted(
                {
                    members_by_id[member_id]
                    for vertex in component_vertices
                    for member_id in vertex.member_ids
                    if member_id in members_by_id
                },
                key=lambda row: row.agent_id,
            )
        )
        candidates.append(
            _build_candidate(
                window=window,
                vertices=component_vertices,
                membership=membership,
                witnesses=tuple(component_witnesses),
                proof=proof,
            )
        )

    candidates.sort(key=lambda row: row.candidate_key)
    status: Literal["matched", "complete_no_match"] = (
        "matched" if candidates else "complete_no_match"
    )
    _LOG.debug(
        "civilization_window_detected index=%s status=%s vertices=%s "
        "qualified_pairs=%s candidates=%s",
        window.window_index,
        status,
        len(vertices),
        len(qualified),
        len(candidates),
    )
    return CivilizationWindowDetection(
        window_index=window.window_index,
        tick_start=window.tick_start,
        tick_end=window.tick_end,
        status=status,
        candidates=tuple(candidates),
    )
