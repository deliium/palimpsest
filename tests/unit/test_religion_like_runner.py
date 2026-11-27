# mypy: ignore-errors
"""Real-runner parity and native convention checks for religion-like systems."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

import pytest

from experiments.reference_scenario import build_reference_scenario
from experiments.religion_like_systems_capture import (
    run_with_religion_like_systems_capture,
)
from experiments.social_conventions_scenario import social_conventions_scenario
from simulation.models import RunId
from simulation.religion_like_evidence import (
    ReligionLikeProfile,
    ReligionLikeSelector,
    ReligionLikeStudy,
)
from simulation.runner import SimulationRunner
from simulation.runner_models import MortalityMode

pytestmark = pytest.mark.unit


def _profile_study(
    *, ritual_key: tuple[object, ...] | None = None
) -> ReligionLikeStudy:
    ritual_key = ritual_key or (
        "timed_gathering",
        "wait",
        None,
        "day",
        "none",
        None,
    )
    return ReligionLikeStudy(
        selectors=(
            ReligionLikeSelector("rite", "rituals", ritual_key),
            ReligionLikeSelector(
                "symbol",
                "symbols",
                ("attributive", "red", "stone", "location"),
            ),
            ReligionLikeSelector(
                "inst", "institutions", ("a" * 16,)
            ),
        ),
        profiles=(
            ReligionLikeProfile(
                "p",
                ("rite", "symbol", "inst"),
                ("rituals", "symbols", "institutions"),
                3,
                1,
                2,
                ("symbols", "institutions"),
            ),
        ),
    )


class _BaselineSink:
    def __init__(self) -> None:
        self.frames: list[int] = []

    def capture(self, frame: object) -> None:
        self.frames.append(frame.boundary_tick)


class _WaitArbiter:
    """Exercise the native ``wait`` occurrence branch with admitted commands."""

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> object:
        from world.actions import Wait

        return Wait()


@pytest.mark.asyncio
async def test_reference_capture_twins_match_scientifically() -> None:
    off_bundle = build_reference_scenario()
    on_bundle = build_reference_scenario()
    off_runner = await SimulationRunner.from_config(
        off_bundle.config, run_id=RunId("run-religion-reference")
    )
    off_runner.set_intervention_arbiter(off_bundle.arbiter)
    async with off_runner:
        off = await run_with_religion_like_systems_capture(off_runner)

    on_runner = await SimulationRunner.from_config(
        on_bundle.config, run_id=RunId("run-religion-reference")
    )
    on_runner.set_intervention_arbiter(on_bundle.arbiter)
    async with on_runner:
        on = await run_with_religion_like_systems_capture(
            on_runner, capture=True, study=_profile_study()
        )

    assert off.result == on.result
    assert off.result.ticks_committed == 48
    assert on.status == "available"
    assert on.report is not None
    assert len(on.report.profile_windows) == 1
    assert on.report.trailing_ticks == 16
    assert on.report.profile_windows[0].outcome == "insufficient_coverage"


@pytest.mark.asyncio
async def test_distinct_profiles_do_not_change_scientific_result() -> None:
    first_bundle = build_reference_scenario()
    second_bundle = build_reference_scenario()
    first = await SimulationRunner.from_config(
        first_bundle.config, run_id=RunId("run-religion-profiles")
    )
    first.set_intervention_arbiter(first_bundle.arbiter)
    async with first:
        first_result = await run_with_religion_like_systems_capture(
            first, capture=True, study=_profile_study()
        )
    second = await SimulationRunner.from_config(
        second_bundle.config, run_id=RunId("run-religion-profiles")
    )
    second.set_intervention_arbiter(second_bundle.arbiter)
    async with second:
        second_result = await run_with_religion_like_systems_capture(
            second,
            capture=True,
            study=_profile_study(
                ritual_key=(
                    "collective_action",
                    "help",
                    None,
                    None,
                    "none",
                    None,
                )
            ),
        )
    assert first_result.result == second_result.result
    assert first_result.status == second_result.status == "available"


@pytest.mark.asyncio
async def test_capture_preserves_boundary_sink_publication_count() -> None:
    off_bundle = build_reference_scenario()
    on_bundle = build_reference_scenario()
    off_runner = await SimulationRunner.from_config(
        off_bundle.config, run_id=RunId("run-religion-sink")
    )
    on_runner = await SimulationRunner.from_config(
        on_bundle.config, run_id=RunId("run-religion-sink")
    )
    off_sink = _BaselineSink()
    on_sink = _BaselineSink()
    off_runner.set_cultural_boundary_sink(off_sink)
    on_runner.set_cultural_boundary_sink(on_sink)
    async with off_runner:
        off = await run_with_religion_like_systems_capture(off_runner)
    async with on_runner:
        await on_runner.initialize_finalized_boundary()
        on = await run_with_religion_like_systems_capture(
            on_runner, capture=True, study=_profile_study()
        )
    assert off.result == on.result
    assert off_sink.frames == on_sink.frames
    assert off_sink.frames.count(0) == 1


async def _convention_ledgers(
    max_ticks: int = 32,
) -> tuple[object, ...]:
    experiment = social_conventions_scenario(seed=19, max_ticks=max_ticks)
    condition = next(
        item
        for item in experiment.conditions
        if item.condition_id == "y-enabled"
    )
    runner = await SimulationRunner.from_config(
        replace(
            condition.runner_config,
            mortality_mode=MortalityMode.DISABLED,
        ),
        run_id=RunId("run-religion-conventions"),
    )
    runner.set_intervention_arbiter(_WaitArbiter())
    async with runner:
        for _ in range(max_ticks):
            await runner.run_tick()
        return runner.export_social_convention_ledgers()


def _active_observed(
    ledgers: Sequence[object],
) -> tuple[object, dict[str, object], set[tuple[int, str]]]:
    for ledger in ledgers:
        for belief in ledger.beliefs:
            if belief.status.value != "active":
                continue
            observed = {
                (item.tick, item.lineage_ref)
                for item in belief.evidence
                if item.channel.value == "observed"
            }
            if len({tick for tick, _ in observed}) >= 2:
                content = belief.content
                key = {
                    "situation": content.situation.value,
                    "usual_action": content.usual_action,
                    "location_id": None
                    if content.location_id is None
                    else content.location_id.value,
                    "day_phase": None
                    if content.day_phase is None
                    else content.day_phase.value,
                    "counterpart_class": content.counterpart_class.value,
                    "counterpart_id": None
                    if content.counterpart_id is None
                    else content.counterpart_id.value,
                }
                return ledger.owner_id.value, key, observed
    raise AssertionError("native convention fixture did not produce recurrence")


@pytest.mark.asyncio
async def test_native_convention_recurrence_is_preserved() -> None:
    ledgers = await _convention_ledgers()
    owner_id, key, native_witnesses = _active_observed(ledgers)
    ritual_key = (
        key["situation"],
        key["usual_action"],
        key["location_id"],
        key["day_phase"],
        key["counterpart_class"],
        key["counterpart_id"],
    )
    study = _profile_study(ritual_key=ritual_key)

    experiment = social_conventions_scenario(seed=19, max_ticks=32)
    condition = next(
        item
        for item in experiment.conditions
        if item.condition_id == "y-enabled"
    )
    runner = await SimulationRunner.from_config(
        replace(
            condition.runner_config,
            mortality_mode=MortalityMode.DISABLED,
        ),
        run_id=RunId("run-religion-conventions"),
    )
    runner.set_intervention_arbiter(_WaitArbiter())
    async with runner:
        captured = await run_with_religion_like_systems_capture(
            runner, capture=True, study=study
        )
        boundary = await runner.export_religion_like_boundary(study=study)
    assert captured.status == "available"
    report = captured.report
    assert report is not None
    window = report.profile_windows[0]
    support = next(
        item for item in window.atom_support if item.selector_id == "rite"
    )
    assert support.total_positive_owners >= 1
    assert window.outcome in {
        "not_matched_in_retained_evidence",
        "insufficient_coverage",
    }
    ritual_rows = [
        row
        for row in boundary.rows
        if row.lane == "rituals" and row.owner_id == owner_id
    ]
    assert ritual_rows
    preserved = {
        witness
        for row in ritual_rows
        for witness in row.observation_witnesses
    }
    assert preserved & native_witnesses
