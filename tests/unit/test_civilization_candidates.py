# mypy: ignore-errors
"""Pure tests for civilization-window candidate detection."""

from __future__ import annotations

import pytest

from analysis.civilization_candidates import detect_window
from analysis.civilization_history_evidence import (
    CivilizationEvidenceWindow,
    CivilizationLaneCoverage,
    CivilizationLink,
    CivilizationMacroAnchor,
    CivilizationMember,
)

pytestmark = pytest.mark.unit


def _member(agent: str, region: str, cohort: str = "founder") -> CivilizationMember:
    return CivilizationMember(
        agent_id=agent,
        body_id=f"body-{agent}",
        region_id=region,
        cohort_id=cohort,
        generation_index=0,
    )


def _coverage(status: str = "complete") -> tuple[CivilizationLaneCoverage, ...]:
    return tuple(
        CivilizationLaneCoverage(
            lane=lane,
            status=status,  # type: ignore[arg-type]
            expected=4,
            observed=4,
            reason_code=None if status == "complete" else "gap",
        )
        for lane in (
            "culture",
            "demography",
            "economy",
            "institutions",
            "macro_society",
        )
    )


def _link(
    lane: str,
    left: str,
    right: str,
    root_left: str,
    root_right: str,
    context: str,
) -> CivilizationLink:
    return CivilizationLink(
        lane=lane,  # type: ignore[arg-type]
        owner_a=left,
        owner_b=right,
        owner_a_key=root_left,
        owner_b_key=root_right,
        context_key=context,
        carrier_kind=f"{lane}-carrier",
    )


def _window(
    *,
    institution: tuple[CivilizationLink, ...] = (),
    economy: tuple[CivilizationLink, ...] = (),
    culture: tuple[CivilizationLink, ...] = (),
    status: str = "complete",
) -> CivilizationEvidenceWindow:
    members = (
        _member("a1", "A"),
        _member("a2", "A"),
        _member("b1", "B"),
        _member("b2", "B"),
    )
    return CivilizationEvidenceWindow(
        window_index=0,
        tick_start=0,
        tick_end=32,
        endpoint_tick=32,
        status=status,  # type: ignore[arg-type]
        members=members,
        macro_anchors=(
            CivilizationMacroAnchor(
                macro_id="msoc-anchor:shared",
                member_ids=("a1", "a2", "b1", "b2"),
            ),
        ),
        institution_links=institution,
        exchange_links=economy,
        cultural_links=culture,
        coverage=_coverage(status),
    )


def test_three_lane_component_produces_candidate_and_panels() -> None:
    window = _window(
        institution=(_link("institutions", "a1", "b1", "org:a", "org:b", "org-1"),),
        economy=(_link("economy", "a1", "b1", "ev:1:a", "ev:1:b", "ev:1"),),
        culture=(_link("culture", "a1", "b1", "tech:a", "tech:b", "teach:1"),),
    )
    detection = detect_window(window)
    assert detection.status == "matched"
    assert len(detection.candidates) == 1
    candidate = detection.candidates[0]
    assert candidate.region_ids == ("A", "B")
    assert {row.lane for row in candidate.proof_witnesses} == {
        "institutions",
        "economy",
        "culture",
    }
    panels = {row.region_id: row for row in candidate.panels}
    assert set(panels) == {"A", "B"}
    assert panels["A"].occupant_count == 2
    assert panels["A"].institution_count == 1
    assert panels["A"].cultural_owner_denominator == 2


def test_two_lane_pair_is_not_a_three_lane_candidate() -> None:
    window = _window(
        institution=(_link("institutions", "a1", "b1", "org:a", "org:b", "org-1"),),
        economy=(_link("economy", "a1", "b1", "ev:1:a", "ev:1:b", "ev:1"),),
    )
    detection = detect_window(window)
    assert detection.status == "complete_no_match"
    assert detection.candidates == ()


def test_shared_root_across_lanes_does_not_supply_independent_proof() -> None:
    window = _window(
        institution=(_link("institutions", "a1", "b1", "shared", "shared", "x"),),
        economy=(_link("economy", "a1", "b1", "shared", "shared", "x"),),
        culture=(_link("culture", "a1", "b1", "shared", "shared", "x"),),
    )
    assert detect_window(window).status == "complete_no_match"


def test_incomplete_window_returns_no_candidate() -> None:
    window = _window(status="partial")
    detection = detect_window(window)
    assert detection.status == "insufficient_coverage"
    assert detection.candidates == ()
    assert detection.reason_code == "window_incomplete"


def test_complete_empty_window_is_first_class_no_match() -> None:
    window = _window()
    detection = detect_window(window)
    assert detection.status == "complete_no_match"


def test_vertex_budget_exhaustion_is_explicit(monkeypatch) -> None:
    import analysis.civilization_candidates as candidates_mod

    window = _window(
        institution=(_link("institutions", "a1", "b1", "org:a", "org:b", "org-1"),),
        economy=(_link("economy", "a1", "b1", "ev:1:a", "ev:1:b", "ev:1"),),
        culture=(_link("culture", "a1", "b1", "tech:a", "tech:b", "teach:1"),),
    )
    monkeypatch.setattr(candidates_mod, "MAX_CIVILIZATION_VERTICES", 0)
    detection = detect_window(window)
    assert detection.status == "insufficient_coverage"
    assert detection.reason_code == "budget_exceeded"
