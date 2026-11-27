# mypy: ignore-errors
"""Alignment tests for the five civilization-analytics lanes."""

from __future__ import annotations

import pytest

from experiments.civilization_analytics_capture import (
    CivilizationAnalyticsBody,
    CivilizationAnalyticsCompletedHarvest,
    CivilizationAnalyticsEvent,
    CivilizationAnalyticsJourney,
    CivilizationAnalyticsPhysicalBoundary,
)
from experiments.civilization_analytics_sources import align_civilization_evidence
from simulation.cultural_evidence import CulturalBoundaryExport

pytestmark = pytest.mark.unit


def _boundary(tick: int) -> CivilizationAnalyticsPhysicalBoundary:
    return CivilizationAnalyticsPhysicalBoundary(
        boundary_tick=tick,
        revision=tick,
        bodies=(
            CivilizationAnalyticsBody("body-a1", "a1", "loc-w1", True),
            CivilizationAnalyticsBody("body-b1", "b1", "loc-e1", True),
            CivilizationAnalyticsBody("body-dead", "dead", "loc-w1", False),
            CivilizationAnalyticsBody("body-mover", "mover", "loc-w1", True),
            *(
                (CivilizationAnalyticsBody("body-a2", "a2", "loc-w1", True),)
                if tick >= 64
                else ()
            ),
        ),
        journeys=(
            CivilizationAnalyticsJourney(
                "journey-1", ("body-mover",), "east"
            ),
        ),
    )


def _exchange(event_id: str, tick: int) -> CivilizationAnalyticsEvent:
    return CivilizationAnalyticsEvent(
        event_id=event_id,
        tick=tick,
        sequence=0,
        revision=tick + 1,
        kind="exchange_completed",
        actor_id="a1",
        target_id="b1",
        payload=(
            ("counterparty_id", "b1"),
            ("give_item_kinds", ("grain",)),
            ("take_item_kinds", ("tool",)),
        ),
    )


def _harvest(*, gap: bool = False) -> CivilizationAnalyticsCompletedHarvest:
    ticks = (0, 32, 64)
    boundaries = tuple(
        _boundary(tick) for tick in ticks if not (gap and tick == 32)
    )
    events = (
        _exchange("ev-1", 5),
        CivilizationAnalyticsEvent(
            event_id="ev-born",
            tick=40,
            sequence=1,
            revision=41,
            kind="agent_created",
            actor_id=None,
            target_id=None,
            payload=(
                ("body_id", "body-a2"),
                ("agent_id", "a2"),
                ("generation_index", 1),
                ("cohort_id", "cohort-2"),
            ),
        ),
    )
    frames = (
        CulturalBoundaryExport(run_id="run-1", boundary_tick=0, owners=()),
        CulturalBoundaryExport(run_id="run-1", boundary_tick=32, owners=()),
        CulturalBoundaryExport(run_id="run-1", boundary_tick=64, owners=()),
    )
    return CivilizationAnalyticsCompletedHarvest(
        run_id="run-1",
        study_id="study-1",
        study_region_ids=("east", "west"),
        policy_version="civilization-analytics-policy-v1",
        config_fingerprint="cfg-1",
        ticks_committed=64,
        stop_reason="max_ticks",
        physical_boundaries=boundaries,
        cultural_frames=frames,
        institution_boundaries=(),
        events=events,
        location_regions=(
            ("loc-w1", "west"),
            ("loc-e1", "east"),
        ),
        initial_lifecycle=(("body-a1", "a1", 0, "founder"),),
    )


def test_alignment_joins_exact_cutoffs_and_excludes_non_members() -> None:
    windows = align_civilization_evidence(_harvest())
    assert len(windows) == 2
    first = windows[0]
    assert first.member_ids == ("a1", "b1")
    assert {row.region_id for row in first.members} == {"east", "west"}
    assert first.exchange_links[0].give_kinds == ("grain",)
    assert first.exchange_links[0].take_kinds == ("tool",)
    assert first.coverage_for("economy").status == "complete"
    assert first.coverage_for("demography").status == "complete"
    assert first.coverage_for("institutions").status == "unavailable"
    second = windows[1]
    entrant = [row for row in second.members if row.agent_id == "a2"]
    assert entrant and entrant[0].cohort_id == "cohort-2"
    assert entrant[0].generation_index == 1


def test_missing_middle_boundary_preserves_an_unavailable_slot() -> None:
    windows = align_civilization_evidence(_harvest(gap=True))
    assert len(windows) == 2
    assert windows[0].status == "unavailable"
    assert windows[0].member_ids == ()
    assert windows[0].exchange_links == ()
    assert windows[1].status != "unavailable"


def test_alignment_is_deterministic() -> None:
    first = align_civilization_evidence(_harvest())
    second = align_civilization_evidence(_harvest())
    assert [
        (row.window_index, row.member_ids, row.exchange_links) for row in first
    ] == [(row.window_index, row.member_ids, row.exchange_links) for row in second]
