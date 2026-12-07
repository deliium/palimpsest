"""Durable replay probe for the V4-67 ordinary-run adapter."""

from __future__ import annotations

from dataclasses import replace

import pytest
from tests.benchmarks.harness import durable_factories, unique_run_id

from experiments.open_ended_benchmark_execution import execute_open_ended_assignment
from experiments.open_ended_benchmark_models import (
    OPEN_ENDED_MECHANISM_SEED,
    OpenEndedAssignment,
    OpenEndedExecutionPolicy,
    OpenEndedLane,
    assignment_identity,
)
from experiments.open_ended_benchmark_suite import registry
from experiments.regional_migration_scenario import regional_migration_scenario
from infrastructure.database import DatabaseResources
from persistence import (
    create_run_repository,
    create_snapshot_repository,
    create_tick_journal_repository,
)
from simulation.clock import Tick
from simulation.persistence import ReplayRequest, ReplayStatus
from simulation.replay import ReplayService
from simulation.runner_models import (
    RunnerCheckpointPolicy,
    RunnerPersistenceSpec,
)

pytestmark = pytest.mark.integration


def _assignment() -> OpenEndedAssignment:
    suite_digest = registry().suite_digest()
    case_id = "organization-growth"
    variant_id = "controlled"
    return OpenEndedAssignment(
        suite_digest=suite_digest,
        case_id=case_id,
        variant_id=variant_id,
        lane=OpenEndedLane.MECHANISM,
        seed=OPEN_ENDED_MECHANISM_SEED,
        execution_policy=OpenEndedExecutionPolicy.MECHANISM,
        fixture_id=f"fixture-{case_id}-{variant_id}",
        horizon_ticks=2,
        assignment_id=assignment_identity(
            suite_digest=suite_digest,
            case_id=case_id,
            variant_id=variant_id,
            lane=OpenEndedLane.MECHANISM,
            seed=OPEN_ENDED_MECHANISM_SEED,
        ),
    )


async def test_durable_replay_matches_one_native_arm(
    database_resources: DatabaseResources,
) -> None:
    definition = regional_migration_scenario(seed=23, max_ticks=2)
    base = next(
        item.runner_config
        for item in definition.conditions
        if item.condition_id == "ay-accurate-evidence"
    )
    config = replace(
        base,
        persistence=RunnerPersistenceSpec(
            durable=True,
            checkpoint=RunnerCheckpointPolicy(enabled=True, cadence_ticks=1),
        ),
        stop_policy=replace(base.stop_policy, max_ticks=2),
    )
    run_id = unique_run_id("v467")
    observation = await execute_open_ended_assignment(
        _assignment(),
        config,
        run_id=run_id.value,
        factories=durable_factories(database_resources.session_factory),
    )
    assert observation.ticks_committed == 2
    assert observation.boundaries

    runs = create_run_repository(database_resources.session_factory)
    journal = create_tick_journal_repository(database_resources.session_factory)
    snapshots = create_snapshot_repository(database_resources.session_factory)
    replay = ReplayService(runs, journal, snapshots)
    outcome = await replay.replay(
        ReplayRequest(
            run_id=run_id,
            target_tick=Tick(2),
            population_lifecycle=config.population_lifecycle,
        )
    )
    assert outcome.result.status is ReplayStatus.OK
    assert outcome.engine is not None
    assert outcome.engine.tick.value == 2
