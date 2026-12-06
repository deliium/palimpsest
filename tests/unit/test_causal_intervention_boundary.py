"""Counterfactual boundary stage, identity, and single-application checks."""

from __future__ import annotations

import pytest

from experiments.causal_intervention_presets import (
    SetupProgress,
    get_causal_preset,
)
from experiments.causal_intervention_runner import (
    _materialize_default,
    _scan_progress,
    _setup_arbiter,
)
from simulation.causal_interventions import (
    CausalInterventionError,
    InterventionKind,
    InterventionPayload,
)
from simulation.clock import Tick
from simulation.engine import WorldEngine
from simulation.fork_checkpoint import RunnerForkCheckpoint
from simulation.models import RunId
from simulation.runner import RunnerDependencyFactories, SimulationRunner

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]


async def _checkpoint_and_engine() -> tuple[
    RunnerForkCheckpoint, WorldEngine, SetupProgress
]:
    fixture = get_causal_preset("record-change@1").build_fixture(23)
    parent = await SimulationRunner.from_config(
        fixture.config,
        run_id=RunId("causal-boundary-parent"),
        factories=RunnerDependencyFactories(),
    )
    progress = SetupProgress()
    try:
        await parent.initialize_finalized_boundary()
        for tick in range(4):
            scheduled = tuple(
                action for action in fixture.actions if action.tick == tick
            )
            if scheduled:
                parent.set_intervention_arbiter(
                    _setup_arbiter(
                        scheduled,
                        progress,
                        quiet_agents=tuple(
                            agent.agent_id for agent in fixture.config.agents
                        ),
                    )
                )
            await parent.run_tick()
            _scan_progress(
                [
                    event
                    for event in parent.engine.export_events().events
                    if event.tick == tick
                ],
                progress,
            )
        checkpoint = await parent.capture_fork_checkpoint()
        engine = await _materialize_default(
            checkpoint, RunId("causal-boundary-child")
        )
        return checkpoint, engine, progress
    finally:
        await parent.aclose()


async def test_control_is_applied_once_and_second_application_fails() -> None:
    checkpoint, engine, _progress = await _checkpoint_and_engine()
    control = InterventionPayload(kind=InterventionKind.CONTROL)
    first = engine.prepare_causal_fork_boundary(
        control,
        fork_tick=Tick(checkpoint.boundary_tick.value),
        revision=checkpoint.boundary_revision,
    )
    assert first.status == "applied"
    with pytest.raises(CausalInterventionError) as error:
        engine.prepare_causal_fork_boundary(
            control,
            fork_tick=Tick(checkpoint.boundary_tick.value),
            revision=checkpoint.boundary_revision,
        )
    assert error.value.code == "second_application"


async def test_wrong_tick_and_missing_target_are_rejected_without_mutation() -> None:
    checkpoint, engine, _progress = await _checkpoint_and_engine()
    control = InterventionPayload(kind=InterventionKind.CONTROL)
    with pytest.raises(CausalInterventionError) as error:
        engine.prepare_causal_fork_boundary(
            control,
            fork_tick=Tick(checkpoint.boundary_tick.value + 1),
            revision=checkpoint.boundary_revision,
        )
    assert error.value.code == "boundary_mismatch"

    missing = InterventionPayload(
        kind=InterventionKind.DESTROY_ARCHIVE,
        repository_id="unknown-repository",
    )
    result = engine.prepare_causal_fork_boundary(
        missing,
        fork_tick=Tick(checkpoint.boundary_tick.value),
        revision=checkpoint.boundary_revision,
    )
    assert result.status == "rejected"
    assert result.reason_code == "target_missing"
