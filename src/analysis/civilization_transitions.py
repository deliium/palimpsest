"""Pure forward-only civilization transition fold.

Identity is a scoped analytical attribution aid. Continuation is retained only
for ordinary one-to-one history with an exact surviving anchor; split, merge,
and successor destinations receive fresh birth IDs. Gaps are never bridged.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from typing import Final, Literal

from analysis.civilization_candidates import (
    CivilizationCandidateDraft,
    CivilizationWindowDetection,
)

__all__ = [
    "CIVILIZATION_ANALYTICS_NODE_PREFIX",
    "CIVILIZATION_TRANSITION_POLICY_VERSION",
    "CivilizationHistory",
    "CivilizationHistoryError",
    "CivilizationNode",
    "CivilizationTransition",
    "build_civilization_history",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "analysis.civilization_transitions"
)

CIVILIZATION_ANALYTICS_NODE_PREFIX: Final[str] = "civ-"
CIVILIZATION_TRANSITION_POLICY_VERSION: Final[str] = "civilization-analytics-policy-v1"
NodeAnnotation = Literal["first_observed", "emergence", "observed_after_gap"]
TransitionLabel = Literal[
    "continuation",
    "expansion",
    "fragmentation",
    "merger",
    "successor",
]


class CivilizationHistoryError(ValueError):
    """Fail-closed history fold error."""

    def __init__(self, code: str) -> None:
        self.reason_code = code
        super().__init__(code)


def _stable(name: str, value: object) -> str:
    from world.identifiers import require_stable_id

    try:
        return require_stable_id(name, value)
    except (TypeError, ValueError) as exc:
        raise CivilizationHistoryError("civilization_transition_invalid") from exc


def _int(name: str, value: object) -> int:
    from world.identifiers import require_exact_nonneg_int

    try:
        return require_exact_nonneg_int(name, value)
    except (TypeError, ValueError) as exc:
        raise CivilizationHistoryError("civilization_transition_invalid") from exc


@dataclass(frozen=True, slots=True)
class CivilizationNode:
    """One candidate observation at one window with an analytical identity."""

    civilization_id: str
    window_index: int
    window_start: int
    window_end: int
    annotation: NodeAnnotation | None
    region_ids: tuple[str, ...]
    anchor_vertices: tuple[str, ...]
    member_ids: tuple[str, ...]
    candidate_key: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "civilization_id",
            _stable("civilization_id", self.civilization_id),
        )
        if not self.civilization_id.startswith(CIVILIZATION_ANALYTICS_NODE_PREFIX):
            raise CivilizationHistoryError("civilization_transition_invalid")
        object.__setattr__(
            self, "window_index", _int("window_index", self.window_index)
        )
        object.__setattr__(
            self, "window_start", _int("window_start", self.window_start)
        )
        object.__setattr__(self, "window_end", _int("window_end", self.window_end))
        if self.annotation not in {
            None,
            "first_observed",
            "emergence",
            "observed_after_gap",
        }:
            raise CivilizationHistoryError("civilization_transition_invalid")
        regions = tuple(
            sorted({_stable("region_id", item) for item in self.region_ids})
        )
        if len(regions) < 2:
            raise CivilizationHistoryError("civilization_transition_invalid")
        object.__setattr__(self, "region_ids", regions)
        object.__setattr__(
            self,
            "anchor_vertices",
            tuple(sorted({_stable("anchor", item) for item in self.anchor_vertices})),
        )
        object.__setattr__(
            self,
            "member_ids",
            tuple(sorted({_stable("member_id", item) for item in self.member_ids})),
        )
        object.__setattr__(
            self, "candidate_key", _stable("candidate_key", self.candidate_key)
        )

    @property
    def key(self) -> tuple[str, int]:
        return (self.civilization_id, self.window_start)


@dataclass(frozen=True, slots=True)
class CivilizationTransition:
    """One adjacent-window analytical edge with closed labels."""

    transition_id: str
    source_id: str
    target_id: str
    source_window_start: int
    target_window_start: int
    labels: tuple[TransitionLabel, ...]
    added_region_ids: tuple[str, ...]
    removed_region_ids: tuple[str, ...]
    shared_owner_count: int
    previous_owner_count: int
    current_owner_count: int
    institution_witness: str | None
    cultural_witness: str | None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "transition_id", _stable("transition_id", self.transition_id)
        )
        object.__setattr__(self, "source_id", _stable("source_id", self.source_id))
        object.__setattr__(self, "target_id", _stable("target_id", self.target_id))
        for name in ("source_window_start", "target_window_start"):
            object.__setattr__(self, name, _int(name, getattr(self, name)))
        labels = tuple(sorted(set(self.labels)))
        if not labels or any(
            label
            not in {
                "continuation",
                "expansion",
                "fragmentation",
                "merger",
                "successor",
            }
            for label in labels
        ):
            raise CivilizationHistoryError("civilization_transition_invalid")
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
        for name in (
            "shared_owner_count",
            "previous_owner_count",
            "current_owner_count",
        ):
            object.__setattr__(self, name, _int(name, getattr(self, name)))
        if self.shared_owner_count > min(
            self.previous_owner_count, self.current_owner_count
        ):
            raise CivilizationHistoryError("civilization_transition_invalid")
        for name in ("institution_witness", "cultural_witness"):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(
                    self, name, _stable(name, value)
                )
        if self.institution_witness is None and self.cultural_witness is None:
            raise CivilizationHistoryError("civilization_transition_invalid")


@dataclass(frozen=True, slots=True)
class CivilizationHistory:
    """Deterministic history rows for one run, study, and policy."""

    run_id: str
    study_id: str
    study_region_ids: tuple[str, ...]
    policy_version: str
    nodes: tuple[CivilizationNode, ...]
    transitions: tuple[CivilizationTransition, ...]
    window_detections: tuple[CivilizationWindowDetection, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", _stable("run_id", self.run_id))
        object.__setattr__(self, "study_id", _stable("study_id", self.study_id))
        if self.policy_version != CIVILIZATION_TRANSITION_POLICY_VERSION:
            raise CivilizationHistoryError("civilization_transition_invalid")
        regions = tuple(
            sorted({_stable("region_id", item) for item in self.study_region_ids})
        )
        if len(regions) < 2:
            raise CivilizationHistoryError("civilization_transition_invalid")
        object.__setattr__(self, "study_region_ids", regions)
        nodes = tuple(
            sorted(
                self.nodes,
                key=lambda row: (row.civilization_id, row.window_start),
            )
        )
        object.__setattr__(self, "nodes", nodes)
        keys = [(row.civilization_id, row.window_start) for row in nodes]
        if len(keys) != len(set(keys)):
            raise CivilizationHistoryError("civilization_transition_invalid")
        node_ids = {row.civilization_id for row in self.nodes}
        for transition in self.transitions:
            if (
                transition.source_id not in node_ids
                or transition.target_id not in node_ids
            ):
                raise CivilizationHistoryError("civilization_transition_invalid")
            if transition.target_window_start <= transition.source_window_start:
                raise CivilizationHistoryError("civilization_transition_invalid")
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
            raise CivilizationHistoryError("civilization_transition_invalid")
        object.__setattr__(self, "transitions", transitions)
        _LOG.debug(
            "civilization_history_validated run_id=%s windows=%s nodes=%s "
            "transitions=%s",
            self.run_id,
            len(self.window_detections),
            len(self.nodes),
            len(transitions),
        )


def _mint(
    *,
    run_id: str,
    study_id: str,
    study_region_ids: tuple[str, ...],
    window_start: int,
    anchor_vertices: tuple[str, ...],
) -> str:
    payload = "|".join(
        (
            CIVILIZATION_TRANSITION_POLICY_VERSION,
            run_id,
            study_id,
            ",".join(study_region_ids),
            str(window_start),
            ",".join(sorted(anchor_vertices)),
        )
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return CIVILIZATION_ANALYTICS_NODE_PREFIX + digest


def _anchor_vertices(candidate: CivilizationCandidateDraft) -> tuple[str, ...]:
    return tuple(
        sorted(f"{row.region_id}:{row.macro_id}" for row in candidate.vertices)
    )


def _continuity(
    previous: CivilizationCandidateDraft,
    current: CivilizationCandidateDraft,
) -> tuple[str | None, str | None]:
    previous_org = {
        witness.root_a
        for witness in previous.witnesses
        if witness.lane == "institutions"
    } | {
        witness.root_b
        for witness in previous.witnesses
        if witness.lane == "institutions"
    }
    current_org = {
        witness.root_a
        for witness in current.witnesses
        if witness.lane == "institutions"
    } | {
        witness.root_b
        for witness in current.witnesses
        if witness.lane == "institutions"
    }
    org = min(previous_org & current_org) if previous_org & current_org else None
    previous_culture = {
        witness.root_a
        for witness in previous.witnesses
        if witness.lane == "culture"
    }
    current_culture = {
        witness.root_a
        for witness in current.witnesses
        if witness.lane == "culture"
    }
    culture = (
        min(previous_culture & current_culture)
        if previous_culture & current_culture
        else None
    )
    return org, culture


def _eligible(
    previous: CivilizationCandidateDraft,
    current: CivilizationCandidateDraft,
) -> tuple[bool, int, str | None, str | None]:
    previous_owners = set(previous.member_ids)
    current_owners = set(current.member_ids)
    shared = previous_owners & current_owners
    if len(shared) < 2:
        return False, len(shared), None, None
    threshold = min(len(previous_owners), len(current_owners))
    if 2 * len(shared) < threshold:
        return False, len(shared), None, None
    org, culture = _continuity(previous, current)
    if org is None and culture is None:
        return False, len(shared), None, None
    return True, len(shared), org, culture


def build_civilization_history(
    run_id: str,
    study_id: str,
    study_region_ids: tuple[str, ...],
    detections: tuple[CivilizationWindowDetection, ...],
    *,
    policy_version: str = CIVILIZATION_TRANSITION_POLICY_VERSION,
) -> CivilizationHistory:
    """Fold per-window detections into a forward-only analytical history."""

    if policy_version != CIVILIZATION_TRANSITION_POLICY_VERSION:
        raise CivilizationHistoryError("civilization_transition_invalid")
    ordered = tuple(sorted(detections, key=lambda row: row.window_index))
    if [row.window_index for row in ordered] != list(range(len(ordered))):
        raise CivilizationHistoryError("civilization_transition_nonmonotone")
    run = _stable("run_id", run_id)
    study = _stable("study_id", study_id)
    regions = tuple(sorted({_stable("region_id", item) for item in study_region_ids}))

    nodes: list[CivilizationNode] = []
    transitions: list[CivilizationTransition] = []
    previous_candidates: tuple[CivilizationCandidateDraft, ...] = ()
    previous_nodes: dict[str, CivilizationNode] = {}
    previous_complete = False
    previous_known_empty = False

    for detection in ordered:
        if detection.status != "matched":
            previous_candidates = ()
            previous_nodes = {}
            previous_known_empty = detection.status == "complete_no_match"
            previous_complete = detection.status == "complete_no_match"
            continue

        current = tuple(sorted(detection.candidates, key=lambda row: row.candidate_key))
        incoming: dict[
            str,
            list[tuple[CivilizationCandidateDraft, int, str | None, str | None]],
        ] = {row.candidate_key: [] for row in current}
        outgoing: dict[str, list[CivilizationCandidateDraft]] = {
            row.candidate_key: [] for row in previous_candidates
        }
        if previous_complete:
            for prior in previous_candidates:
                for candidate in current:
                    eligible, shared, org, culture = _eligible(prior, candidate)
                    if not eligible:
                        continue
                    incoming[candidate.candidate_key].append(
                        (prior, shared, org, culture)
                    )
                    outgoing[prior.candidate_key].append(candidate)

        current_nodes: dict[str, CivilizationNode] = {}
        for candidate in current:
            parents = incoming[candidate.candidate_key]
            annotation: NodeAnnotation | None = None
            civilization_id: str
            if not parents:
                if not previous_complete:
                    annotation = (
                        "first_observed"
                        if not nodes
                        else "observed_after_gap"
                    )
                else:
                    annotation = "emergence"
                civilization_id = _mint(
                    run_id=run,
                    study_id=study,
                    study_region_ids=regions,
                    window_start=candidate.tick_start,
                    anchor_vertices=_anchor_vertices(candidate),
                )
            elif len(parents) == 1 and len(outgoing[parents[0][0].candidate_key]) == 1:
                prior = parents[0][0]
                prior_node = previous_nodes.get(prior.candidate_key)
                if prior_node is None:
                    raise CivilizationHistoryError("civilization_transition_invalid")
                if set(prior_node.anchor_vertices) & set(
                    _anchor_vertices(candidate)
                ):
                    civilization_id = prior_node.civilization_id
                else:
                    civilization_id = _mint(
                        run_id=run,
                        study_id=study,
                        study_region_ids=regions,
                        window_start=candidate.tick_start,
                        anchor_vertices=_anchor_vertices(candidate),
                    )
            else:
                civilization_id = _mint(
                    run_id=run,
                    study_id=study,
                    study_region_ids=regions,
                    window_start=candidate.tick_start,
                    anchor_vertices=_anchor_vertices(candidate),
                )
            node = CivilizationNode(
                civilization_id=civilization_id,
                window_index=detection.window_index,
                window_start=candidate.tick_start,
                window_end=candidate.tick_end,
                annotation=annotation,
                region_ids=candidate.region_ids,
                anchor_vertices=_anchor_vertices(candidate),
                member_ids=candidate.member_ids,
                candidate_key=candidate.candidate_key,
            )
            current_nodes[candidate.candidate_key] = node
            nodes.append(node)

        for candidate in current:
            for prior, shared, org, culture in incoming[candidate.candidate_key]:
                prior_node = previous_nodes[prior.candidate_key]
                target_node = current_nodes[candidate.candidate_key]
                labels: list[TransitionLabel] = []
                out_degree = len(outgoing[prior.candidate_key])
                in_degree = len(incoming[candidate.candidate_key])
                if out_degree > 1 or in_degree > 1:
                    if out_degree > 1:
                        labels.append("fragmentation")
                    if in_degree > 1:
                        labels.append("merger")
                elif set(prior_node.anchor_vertices) & set(
                    target_node.anchor_vertices
                ):
                    labels.append("continuation")
                    if set(prior_node.region_ids) < set(target_node.region_ids):
                        labels.append("expansion")
                else:
                    labels.append("successor")
                transition_id = "civ-tr:" + hashlib.sha256(
                    "|".join(
                        (
                            CIVILIZATION_TRANSITION_POLICY_VERSION,
                            run,
                            study,
                            prior_node.civilization_id,
                            target_node.civilization_id,
                            str(prior_node.window_start),
                            str(target_node.window_start),
                            ",".join(sorted(labels)),
                        )
                    ).encode("utf-8")
                ).hexdigest()
                transitions.append(
                    CivilizationTransition(
                        transition_id=transition_id,
                        source_id=prior_node.civilization_id,
                        target_id=target_node.civilization_id,
                        source_window_start=prior_node.window_start,
                        target_window_start=target_node.window_start,
                        labels=tuple(labels),
                        added_region_ids=tuple(
                            sorted(
                                set(target_node.region_ids)
                                - set(prior_node.region_ids)
                            )
                        ),
                        removed_region_ids=tuple(
                            sorted(
                                set(prior_node.region_ids)
                                - set(target_node.region_ids)
                            )
                        ),
                        shared_owner_count=shared,
                        previous_owner_count=len(prior.member_ids),
                        current_owner_count=len(candidate.member_ids),
                        institution_witness=org,
                        cultural_witness=culture,
                    )
                )

        previous_candidates = current
        previous_nodes = current_nodes
        previous_complete = True
        previous_known_empty = False
        _LOG.debug(
            "civilization_window_folded index=%s candidates=%s nodes=%s "
            "transitions=%s",
            detection.window_index,
            len(current),
            len(nodes),
            len(transitions),
        )

    _ = previous_known_empty
    return CivilizationHistory(
        run_id=run,
        study_id=study,
        study_region_ids=regions,
        policy_version=policy_version,
        nodes=tuple(nodes),
        transitions=tuple(transitions),
        window_detections=ordered,
    )
