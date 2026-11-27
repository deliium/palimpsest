# mypy: ignore-errors
"""Pure lifecycle tests for the forward-only civilization history fold."""

from __future__ import annotations

import pytest

from analysis.civilization_candidates import (
    CivilizationCandidateDraft,
    CivilizationRegionalPanel,
    CivilizationVertex,
    CivilizationWindowDetection,
    CivilizationWitness,
)
from analysis.civilization_history_evidence import CivilizationMember
from analysis.civilization_transitions import build_civilization_history

pytestmark = pytest.mark.unit

_REGIONS = ("A", "B")


def _member(agent: str, region: str) -> CivilizationMember:
    return CivilizationMember(
        agent_id=agent,
        body_id=f"body-{agent}",
        region_id=region,
        cohort_id="founder",
        generation_index=0,
    )


def _panel(region: str) -> CivilizationRegionalPanel:
    return CivilizationRegionalPanel(
        region_id=region,
        occupant_count=2,
        cohort_counts=(("founder", 2),),
        institution_count=1,
        institution_owner_denominator=2,
        exchange_receipt_denominator=1,
        exchange_counts=(("outbound:grain", 1),),
        cultural_owner_denominator=2,
        cultural_counts=(("technology", 1),),
    )


def _witness(lane: str, context: str) -> CivilizationWitness:
    return CivilizationWitness(
        lane=lane,
        owner_a="a1",
        owner_b="b1",
        root_a=f"{lane}:a",
        root_b=f"{lane}:b",
        context_key=context,
        carrier_kind=f"{lane}-carrier",
    )


def _candidate(
    *,
    window_index: int,
    start: int,
    anchors: tuple[str, ...] = ("m-A",),
    owners: tuple[str, ...] = ("a1", "a2", "b1", "b2"),
) -> CivilizationCandidateDraft:
    by_region: dict[str, list[str]] = {}
    for owner in owners:
        by_region.setdefault(owner[0].upper(), []).append(owner)
    grouped = {region: tuple(items) for region, items in sorted(by_region.items())}
    vertices = tuple(
        CivilizationVertex(
            macro_id=anchor, region_id=region, member_ids=members
        )
        for anchor in anchors
        for region, members in grouped.items()
    )
    membership = tuple(_member(owner, owner[0].upper()) for owner in owners)
    witnesses = (
        _witness("institutions", "org:1"),
        _witness("economy", "ev:1"),
        _witness("culture", "teach:1"),
    )
    return CivilizationCandidateDraft(
        candidate_key=f"candidate-{window_index}-{anchors[0]}",
        window_index=window_index,
        tick_start=start,
        tick_end=start + 32,
        vertices=vertices,
        membership=membership,
        witnesses=witnesses,
        proof_witnesses=witnesses,
        panels=tuple(_panel(region) for region in grouped),
    )


def _detection(
    index: int,
    status: str,
    candidates: tuple[CivilizationCandidateDraft, ...] = (),
) -> CivilizationWindowDetection:
    return CivilizationWindowDetection(
        window_index=index,
        tick_start=index * 32,
        tick_end=index * 32 + 32,
        status=status,  # type: ignore[arg-type]
        candidates=candidates,
    )


def _build(detections: tuple[CivilizationWindowDetection, ...]):
    return build_civilization_history("run-1", "study-1", _REGIONS, detections)


def test_known_empty_then_observed_is_emergence() -> None:
    history = _build(
        (
            _detection(0, "complete_no_match"),
            _detection(1, "matched", (_candidate(window_index=1, start=32),)),
        )
    )
    assert len(history.nodes) == 1
    assert history.nodes[0].annotation == "emergence"
    assert history.transitions == ()


def test_initial_slot_is_first_observed() -> None:
    history = _build(
        (_detection(0, "matched", (_candidate(window_index=0, start=0),)),)
    )
    assert history.nodes[0].annotation == "first_observed"


def test_one_to_one_growth_keeps_identity_and_marks_expansion() -> None:
    prior = _candidate(
        window_index=0, start=0, anchors=("m-A",), owners=("a1", "a2", "b1", "b2")
    )
    current = _candidate(
        window_index=1,
        start=32,
        anchors=("m-A",),
        owners=("a1", "a2", "b1", "b2", "c1", "c2"),
    )
    history = _build(
        (_detection(0, "matched", (prior,)), _detection(1, "matched", (current,)))
    )
    assert history.nodes[0].civilization_id == history.nodes[1].civilization_id
    label = history.transitions[0].labels
    assert "continuation" in label
    assert "expansion" in label


def test_anchor_change_without_overlap_identity_is_successor() -> None:
    prior = _candidate(window_index=0, start=0, anchors=("m-old",))
    current = _candidate(window_index=1, start=32, anchors=("m-new",))
    history = _build(
        (_detection(0, "matched", (prior,)), _detection(1, "matched", (current,)))
    )
    assert history.nodes[0].civilization_id != history.nodes[1].civilization_id
    assert history.transitions[0].labels == ("successor",)


def test_split_marks_fragmentation_and_mints_fresh_ids() -> None:
    prior = _candidate(window_index=0, start=0)
    left = _candidate(window_index=1, start=32, anchors=("m-left",))
    right = _candidate(window_index=1, start=32, anchors=("m-right",))
    history = _build(
        (
            _detection(0, "matched", (prior,)),
            _detection(1, "matched", (left, right)),
        )
    )
    assert len(history.transitions) == 2
    assert all("fragmentation" in edge.labels for edge in history.transitions)
    ids = {node.civilization_id for node in history.nodes}
    assert len(ids) == 3


def test_merge_marks_merger() -> None:
    left = _candidate(window_index=0, start=0, anchors=("m-left",))
    right = _candidate(window_index=0, start=0, anchors=("m-right",))
    current = _candidate(window_index=1, start=32)
    history = _build(
        (
            _detection(0, "matched", (left, right)),
            _detection(1, "matched", (current,)),
        )
    )
    assert all("merger" in edge.labels for edge in history.transitions)
    assert len({node.civilization_id for node in history.nodes}) == 3


def test_gap_is_never_bridged() -> None:
    prior = _candidate(window_index=0, start=0)
    current = _candidate(window_index=2, start=64)
    history = _build(
        (
            _detection(0, "matched", (prior,)),
            _detection(1, "insufficient_coverage"),
            _detection(2, "matched", (current,)),
        )
    )
    assert history.transitions == ()
    assert history.nodes[1].annotation == "observed_after_gap"


def test_repeated_build_is_byte_stable() -> None:
    detections = (
        _detection(0, "matched", (_candidate(window_index=0, start=0),)),
        _detection(1, "matched", (_candidate(window_index=1, start=32),)),
    )
    first = _build(detections)
    second = _build(detections)
    assert [node.civilization_id for node in first.nodes] == [
        node.civilization_id for node in second.nodes
    ]
    assert [edge.transition_id for edge in first.transitions] == [
        edge.transition_id for edge in second.transitions
    ]


def test_simultaneous_many_to_many_has_both_labels() -> None:
    prior_left = _candidate(window_index=0, start=0, anchors=("m-prior-1",))
    prior_right = _candidate(window_index=0, start=0, anchors=("m-prior-2",))
    current_left = _candidate(window_index=1, start=32, anchors=("m-current-1",))
    current_right = _candidate(window_index=1, start=32, anchors=("m-current-2",))
    history = _build(
        (
            _detection(0, "matched", (prior_left, prior_right)),
            _detection(1, "matched", (current_left, current_right)),
        )
    )
    assert len(history.transitions) == 4
    labels = [set(edge.labels) for edge in history.transitions]
    assert all("fragmentation" in item for item in labels)
    assert all("merger" in item for item in labels)
