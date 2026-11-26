# mypy: ignore-errors
"""Organization-politics boundary export and capture lifecycle tests."""

from __future__ import annotations

from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from agents.models import AgentId
from experiments.catalog import base_runner_config_from_scenario
from experiments.organization_politics_capture import (
    _run_and_collect,
)
from simulation.fork_checkpoint import ForkCheckpointError
from simulation.models import RunId
from simulation.organization_politics_evidence import (
    OrganizationPoliticsBoundary,
    project_organization_politics_owner_scope,
)
from simulation.runner import SimulationRunner
from simulation.runner_models import (
    RUNNER_SCHEMA_VERSION_V56,
    AgentCognitionSpec,
    AgentRunnerSpec,
    MortalityMode,
    RunnerStopPolicy,
    SimulationRunnerConfig,
    V4CapabilityFlags,
    WorldScenarioSpec,
)
from tests.simulation_helpers import alive_body, make_location, make_weather
from tests.unit.organization_agency_helpers import concept_ledger
from world.identifiers import WorldId, WorldRevision
from world.models import default_physical_rules

pytestmark = pytest.mark.unit


def _org_config(*, max_ticks: int = 32) -> SimulationRunnerConfig:
    body = alive_body("body-1")
    agent_id = AgentId("agent-1")
    return replace(
        base_runner_config_from_scenario(
            seed=11,
            stochastic_identity="cmp-v4-organization-politics",
            scenario=WorldScenarioSpec(
                world_id=WorldId("world-v4-organization-politics"),
                revision=WorldRevision(0),
                physical_rules=default_physical_rules(),
                locations=(make_location(),),
                bodies=(body,),
                weather=(make_weather(),),
            ),
            agents=(
                AgentRunnerSpec(
                    agent_id=agent_id,
                    entity_id=body.entity_id,
                    cognition=AgentCognitionSpec(agent_id=agent_id),
                ),
            ),
            max_ticks=max_ticks,
        ),
        schema_version=RUNNER_SCHEMA_VERSION_V56,
        mortality_mode=MortalityMode.DISABLED,
        stop_policy=RunnerStopPolicy(
            max_ticks=max_ticks,
            stop_on_all_agents_terminal=False,
        ),
        v4_capability_flags=V4CapabilityFlags(organizations=True),
    )


@pytest.mark.asyncio
async def test_boundary_zero_has_no_batch() -> None:
    runner = await SimulationRunner.from_config(
        _org_config(),
        run_id=RunId("run-politics-zero"),
    )
    async with runner:
        await runner.initialize_finalized_boundary()
        zero = await runner.export_organization_politics_boundary()
        assert type(zero) is OrganizationPoliticsBoundary
        assert zero.boundary_tick == 0
        assert zero.batch is None
        assert len(zero.registrations) == 1
        assert zero.registrations[0].living is True


@pytest.mark.asyncio
async def test_pending_before_initialize_is_rejected() -> None:
    runner = await SimulationRunner.from_config(
        _org_config(),
        run_id=RunId("run-politics-pending"),
    )
    async with runner:
        with pytest.raises(ForkCheckpointError):
            await runner.export_organization_politics_boundary()


@pytest.mark.asyncio
async def test_final_successful_boundary_after_finish() -> None:
    runner = await SimulationRunner.from_config(
        _org_config(max_ticks=2),
        run_id=RunId("run-politics-terminal"),
    )
    async with runner:
        result = await runner.run()
        assert result.ticks_committed == 2
        terminal = await runner.export_organization_politics_boundary()
        assert terminal.boundary_tick == 2
        assert terminal.batch is not None
        assert terminal.batch.tick == 1
        assert terminal.revision == runner.engine.revision.value


@pytest.mark.asyncio
async def test_boundary_never_calls_full_history_export_events(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from simulation.engine import WorldEngine

    runner = await SimulationRunner.from_config(
        _org_config(max_ticks=2),
        run_id=RunId("run-politics-no-history"),
    )
    spy = AsyncMock(side_effect=AssertionError("export_events must not be called"))
    monkeypatch.setattr(WorldEngine, "export_events", spy)
    async with runner:
        await runner.initialize_finalized_boundary()
        await runner.export_organization_politics_boundary()
        await runner.run_tick()
        await runner.export_organization_politics_boundary()
        spy.assert_not_called()


def test_owner_scope_projection_is_opaque_and_sorted() -> None:
    ledger = concept_ledger(
        procedure_anchor="procedure-alpha",
        resource_anchor="resource-alpha",
    )
    scope_rows, office_rows, coverage = project_organization_politics_owner_scope(
        owner_agent_id="agent-1",
        organization_concepts=ledger,
        office_concepts=None,
    )
    assert coverage == ()
    assert office_rows == ()
    assert len(scope_rows) == 1
    row = scope_rows[0]
    assert row.owner_agent_id == "agent-1"
    assert row.concept_id.startswith("orgc-")
    assert row.member_ids == ("agent-1", "agent-2")
    assert row.procedure_anchor_refs
    assert row.physical_target_refs
    assert "procedure-alpha" not in row.procedure_anchor_refs[0]
    assert "resource-alpha" not in row.physical_target_refs[0]


@pytest.mark.asyncio
async def test_capture_off_never_exports(monkeypatch: pytest.MonkeyPatch) -> None:
    from simulation.runner import SimulationRunner as RunnerCls

    runner = await SimulationRunner.from_config(
        _org_config(max_ticks=32),
        run_id=RunId("run-politics-off"),
    )
    export = AsyncMock(
        side_effect=AssertionError("export must not run when capture=False")
    )
    monkeypatch.setattr(RunnerCls, "export_organization_politics_boundary", export)
    async with runner:
        captured = await _run_and_collect(runner, capture=False)
    assert captured.status == "disabled"
    assert captured.sealed is None
    assert captured.result.ticks_committed == 32
    export.assert_not_called()


@pytest.mark.asyncio
async def test_capture_unsupported_short_horizon_still_runs() -> None:
    runner = await SimulationRunner.from_config(
        _org_config(max_ticks=2),
        run_id=RunId("run-politics-short-horizon"),
    )
    async with runner:
        captured = await _run_and_collect(runner, capture=True)
    assert captured.status == "unsupported"
    assert captured.reason_code == "horizon_unsupported"
    assert captured.sealed is None
    assert captured.result.ticks_committed == 2


@pytest.mark.asyncio
async def test_capture_exact_32_windows_and_terminal_sample() -> None:
    runner = await SimulationRunner.from_config(
        _org_config(max_ticks=32),
        run_id=RunId("run-politics-32"),
    )
    async with runner:
        captured = await _run_and_collect(runner, capture=True)
    assert captured.status == "captured"
    assert captured.sealed is not None
    assert captured.sealed.ticks_committed == 32
    assert captured.sealed.uncovered_tail_ticks == 0
    ticks = [boundary.boundary_tick for boundary in captured.sealed.boundaries]
    assert ticks[0] == 0
    assert ticks[-1] == 32
    assert ticks == list(range(33))


@pytest.mark.asyncio
async def test_capture_non_bool_is_caller_error() -> None:
    runner = await SimulationRunner.from_config(
        _org_config(max_ticks=32),
        run_id=RunId("run-politics-bool"),
    )
    async with runner:
        with pytest.raises(TypeError, match="exact bool"):
            await _run_and_collect(runner, capture="yes")  # type: ignore[arg-type]
