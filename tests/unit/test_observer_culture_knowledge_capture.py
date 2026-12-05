# mypy: ignore-errors
"""Capture-driver parity and isolation for observer culture knowledge."""

from __future__ import annotations

import pytest

from agents.models import AgentId
from experiments.catalog import base_runner_config_from_scenario
from experiments.observer_culture_knowledge_capture import (
    CultureKnowledgeCaptureOptions,
    run_with_culture_knowledge_capture,
)
from simulation.runner import SimulationRunner
from simulation.runner_models import (
    RUNNER_SCHEMA_VERSION_V56,
    AgentCognitionSpec,
    AgentRunnerSpec,
    MortalityMode,
    RunnerStopPolicy,
    WorldScenarioSpec,
)
from tests.simulation_helpers import alive_body, make_location, make_weather
from world.identifiers import WorldId, WorldRevision
from world.models import default_physical_rules

pytestmark = pytest.mark.unit


def _config(*, max_ticks: int = 32):
    first = alive_body("body-1")
    second = alive_body("body-2")
    first_id = AgentId("agent-1")
    second_id = AgentId("agent-2")
    return base_runner_config_from_scenario(
        seed=31,
        stochastic_identity="cmp-v4-62-culture-capture",
        scenario=WorldScenarioSpec(
            world_id=WorldId("world-v4-62-culture-capture"),
            revision=WorldRevision(0),
            physical_rules=default_physical_rules(),
            locations=(make_location(),),
            bodies=(first, second),
            weather=(make_weather(),),
        ),
        agents=(
            AgentRunnerSpec(
                agent_id=first_id,
                entity_id=first.entity_id,
                cognition=AgentCognitionSpec(agent_id=first_id),
            ),
            AgentRunnerSpec(
                agent_id=second_id,
                entity_id=second.entity_id,
                cognition=AgentCognitionSpec(agent_id=second_id),
            ),
        ),
        max_ticks=max_ticks,
    )


def _runner_config(*, max_ticks: int = 32):
    from dataclasses import replace

    from simulation.runner_models import V4CapabilityFlags

    return replace(
        _config(max_ticks=max_ticks),
        schema_version=RUNNER_SCHEMA_VERSION_V56,
        mortality_mode=MortalityMode.DISABLED,
        stop_policy=RunnerStopPolicy(
            max_ticks=max_ticks, stop_on_all_agents_terminal=False
        ),
        v4_capability_flags=V4CapabilityFlags(),
    )


@pytest.mark.asyncio
async def test_disabled_capture_runs_once_and_allocates_nothing() -> None:
    runner = await SimulationRunner.from_config(_runner_config())

    collected = await run_with_culture_knowledge_capture(runner)

    assert collected.status == "disabled"
    assert collected.reason_code == "capture_disabled"
    assert collected.capture is None
    assert collected.result.ticks_committed == 32


@pytest.mark.asyncio
async def test_enabled_capture_samples_exact_boundaries_without_fork_export(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _forbidden(*args: object, **kwargs: object) -> object:
        raise AssertionError("ordinary capture must not export fork state")

    def _boom(self: object, boundary_tick: int) -> object:
        raise RuntimeError("source failed")

    monkeypatch.setattr(SimulationRunner, "_detached_boundary_inputs", _forbidden)
    monkeypatch.setattr(
        SimulationRunner,
        "_build_cultural_boundary",
        _boom,
    )
    runner = await SimulationRunner.from_config(_runner_config(max_ticks=33))

    collected = await run_with_culture_knowledge_capture(
        runner, CultureKnowledgeCaptureOptions()
    )

    assert collected.status in {"captured", "partial"}
    assert collected.capture is not None
    assert collected.capture.terminal_boundary == 33
    boundaries = [sample.boundary_tick for sample in collected.capture.samples]
    assert boundaries == [32, 33]
    assert collected.capture.failed_boundaries == ()
    unavailable = {
        row.source
        for row in collected.capture.samples[-1].coverage
        if row.state.value == "unavailable"
    }
    assert "scientific_models" not in unavailable
    assert "technology_diffusion" in unavailable
    assert collected.result.ticks_committed == 33


@pytest.mark.asyncio
async def test_enabled_capture_matches_disabled_scientific_result() -> None:
    off = await SimulationRunner.from_config(_runner_config())
    on = await SimulationRunner.from_config(_runner_config())

    off_result = await run_with_culture_knowledge_capture(off)
    on_result = await run_with_culture_knowledge_capture(
        on, CultureKnowledgeCaptureOptions()
    )

    assert off_result.status == "disabled"
    assert on_result.status in {"captured", "partial"}
    assert on_result.result.stop_reason is off_result.result.stop_reason
    assert on_result.result.ticks_committed == off_result.result.ticks_committed
    assert (
        on_result.result.objective_state_hash
        == off_result.result.objective_state_hash
    )
