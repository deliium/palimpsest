# mypy: ignore-errors
"""Capture lifecycle and parity tests for civilization analytics."""

from __future__ import annotations

from dataclasses import replace

import pytest

from agents.models import AgentId
from experiments.catalog import base_runner_config_from_scenario
from experiments.civilization_analytics_capture import (
    CivilizationAnalyticsCaptureError,
    CivilizationAnalyticsStudy,
    run_with_civilization_analytics_capture,
)
from simulation.models import RunId
from simulation.runner import SimulationRunner
from simulation.runner_models import (
    RUNNER_SCHEMA_VERSION_V56,
    AgentCognitionSpec,
    AgentRunnerSpec,
    MortalityMode,
    RunnerStopPolicy,
    SimulationRunnerConfig,
    V3CapabilityFlags,
    V4CapabilityFlags,
    WorldScenarioSpec,
)
from tests.simulation_helpers import alive_body, make_location, make_weather
from world.identifiers import EntityId, WorldId, WorldRevision
from world.models import default_physical_rules
from world.regions import (
    CognitionMode,
    LocationRegion,
    RegionDefinition,
    RegionsMigrationSpec,
    RouteSpec,
)

pytestmark = pytest.mark.unit


def _regions() -> RegionsMigrationSpec:
    return RegionsMigrationSpec(
        regions=(RegionDefinition("west", "West"), RegionDefinition("east", "East")),
        location_regions=(
            LocationRegion(EntityId("loc-w1"), "west"),
            LocationRegion(EntityId("loc-w2"), "west"),
            LocationRegion(EntityId("loc-e1"), "east"),
            LocationRegion(EntityId("loc-e2"), "east"),
        ),
        routes=(RouteSpec(EntityId("loc-w1"), EntityId("loc-e1"), 1, 1.0),),
        max_arrival_wait_ticks=1,
        residence_min_ticks=1,
        destination_memory_limit=2,
        destination_hop_limit=1,
        cognition_mode=CognitionMode.DISABLED,
    )


def _config(
    *, max_ticks: int = 32, organizations: bool = True
) -> SimulationRunnerConfig:
    locations = (
        make_location("loc-w1", adjacent=("loc-w2", "loc-e1"), body_capacity=8),
        make_location("loc-w2", adjacent=("loc-w1",), body_capacity=8),
        make_location("loc-e1", adjacent=("loc-w1", "loc-e2"), body_capacity=8),
        make_location("loc-e2", adjacent=("loc-e1",), body_capacity=8),
    )
    bodies = tuple(
        alive_body(f"body-{index}", location_id=f"loc-{index}")
        for index in ("w1", "w2", "e1", "e2")
    )
    agents = tuple(
        AgentRunnerSpec(
            agent_id=AgentId(f"agent-{index}"),
            entity_id=body.entity_id,
            cognition=AgentCognitionSpec(agent_id=AgentId(f"agent-{index}")),
        )
        for index, body in zip(
            ("w1", "w2", "e1", "e2"), bodies, strict=True
        )
    )
    return replace(
        base_runner_config_from_scenario(
            seed=23,
            stochastic_identity="cmp-v4-civilization-analytics",
            scenario=WorldScenarioSpec(
                world_id=WorldId("world-v4-civilization-analytics"),
                revision=WorldRevision(0),
                physical_rules=default_physical_rules(),
                locations=locations,
                bodies=bodies,
                weather=tuple(
                    make_weather(location.entity_id.value) for location in locations
                ),
            ),
            agents=agents,
            max_ticks=max_ticks,
        ),
        schema_version=RUNNER_SCHEMA_VERSION_V56,
        mortality_mode=MortalityMode.DISABLED,
        stop_policy=RunnerStopPolicy(
            max_ticks=max_ticks, stop_on_all_agents_terminal=False
        ),
        regions_migration=_regions(),
        v3_capability_flags=V3CapabilityFlags(multi_polity_migration=True),
        v4_capability_flags=V4CapabilityFlags(organizations=organizations),
    )


def _study() -> CivilizationAnalyticsStudy:
    return CivilizationAnalyticsStudy("study-1", ("east", "west"))


def _fingerprint(
    runner: SimulationRunner, result: object
) -> tuple[object, ...]:
    return (
        runner.ticks_committed,
        runner.engine.history_length,
        getattr(result, "objective_state_hash", None),
        getattr(result, "exact_trajectory_hash", None),
    )


@pytest.mark.asyncio
async def test_capture_off_and_parity() -> None:
    config = _config()
    run_id = RunId("run-civ-parity")

    off_runner = await SimulationRunner.from_config(config, run_id=run_id)
    async with off_runner:
        off = await run_with_civilization_analytics_capture(off_runner, study=None)
        off_fp = _fingerprint(off_runner, off.result)
    assert off.status == "off"
    assert off.harvest is None

    on_runner = await SimulationRunner.from_config(config, run_id=run_id)
    async with on_runner:
        on = await run_with_civilization_analytics_capture(
            on_runner, study=_study()
        )
        on_fp = _fingerprint(on_runner, on.result)
    assert on.status in {"complete", "partial"}
    assert on.harvest is not None
    assert on.result.ticks_committed == off.result.ticks_committed
    assert on.result.stop_reason == off.result.stop_reason
    assert off_fp == on_fp


@pytest.mark.asyncio
async def test_unsupported_flags_run_once_without_harvest() -> None:
    runner = await SimulationRunner.from_config(
        _config(organizations=False), run_id=RunId("run-civ-unsupported")
    )
    async with runner:
        captured = await run_with_civilization_analytics_capture(
            runner, study=_study()
        )
    assert captured.status == "unavailable"
    assert captured.reason_code == "organizations_required"
    assert captured.harvest is None
    assert captured.result.ticks_committed == 32


@pytest.mark.asyncio
async def test_nonfresh_runner_is_rejected_without_installing_sinks() -> None:
    runner = await SimulationRunner.from_config(
        _config(max_ticks=2), run_id=RunId("run-civ-nonfresh")
    )
    async with runner:
        await runner.run_tick()
        with pytest.raises(CivilizationAnalyticsCaptureError) as exc:
            await run_with_civilization_analytics_capture(
                runner, study=_study()
            )
    assert exc.value.reason_code == "pre_start_required"


@pytest.mark.asyncio
async def test_unknown_region_is_rejected() -> None:
    runner = await SimulationRunner.from_config(
        _config(), run_id=RunId("run-civ-region")
    )
    async with runner:
        with pytest.raises(CivilizationAnalyticsCaptureError) as exc:
            await run_with_civilization_analytics_capture(
                runner,
                study=CivilizationAnalyticsStudy(
                    "study-1", ("east", "unknown")
                ),
            )
    assert exc.value.reason_code == "unknown_region"


@pytest.mark.asyncio
async def test_preinstalled_civilization_sink_runs_once_without_capture() -> None:
    class _Sink:
        def wants_events(self) -> bool:
            return True

        def wants_boundary(self, boundary_tick: int) -> bool:
            return True

        def capture_events(self, batch: object) -> bool:
            return True

        def capture_boundary(self, boundary: object) -> bool:
            return True

    runner = await SimulationRunner.from_config(
        _config(max_ticks=32), run_id=RunId("run-civ-sink")
    )
    async with runner:
        runner.set_civilization_boundary_sink(_Sink())  # type: ignore[arg-type]
        captured = await run_with_civilization_analytics_capture(
            runner, study=_study()
        )
    assert captured.status == "unavailable"
    assert captured.reason_code == "civilization_sink_present"
    assert captured.result.ticks_committed == 32


@pytest.mark.asyncio
async def test_duplicate_event_receipt_seals_partial(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import experiments.civilization_analytics_capture as capture_mod

    monkeypatch.setattr(
        capture_mod,
        "_narrow_events",
        lambda records, *, run_id: ((), "duplicate_event"),
    )
    runner = await SimulationRunner.from_config(
        _config(max_ticks=33), run_id=RunId("run-civ-duplicate")
    )
    async with runner:
        captured = await run_with_civilization_analytics_capture(
            runner, study=_study()
        )
    assert captured.status == "partial"
    assert captured.reason_code == "duplicate_event"
    assert captured.harvest is not None
