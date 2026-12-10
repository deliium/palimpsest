"""Production wiring guard for every V4-67 controlled case.

Every controlled case must resolve a case-specific native fixture and a
controlled driver.  Falling back to the generic regional-migration config is the
exact condition that made the sealed mechanism profile report
``case_fact_unavailable`` for 23 of 27 cases.
"""

from __future__ import annotations

import pytest

from experiments.open_ended_benchmark_models import (
    OpenEndedAssignment,
    OpenEndedProfile,
)
from experiments.open_ended_benchmark_suite import controlled_case_ids, registry
from experiments.regional_migration_scenario import regional_migration_scenario
from research_runner.open_ended_benchmark_composition import (
    mechanism_driver_for,
    resolve_fixture_config,
)
from simulation.runner_models import SimulationRunnerConfig


def _fallback(seed: int, horizon: int) -> SimulationRunnerConfig:
    definition = regional_migration_scenario(seed=seed, max_ticks=horizon)
    by_id = {item.condition_id: item.runner_config for item in definition.conditions}
    return by_id["ay-accurate-evidence"]


def _mechanism_assignment(case_id: str) -> OpenEndedAssignment:
    return registry().assignments(
        OpenEndedProfile.MECHANISM, case_ids=(case_id,)
    )[0]


@pytest.mark.parametrize("case_id", controlled_case_ids())
def test_controlled_case_has_a_native_fixture(case_id: str) -> None:
    assignment = _mechanism_assignment(case_id)
    resolved = resolve_fixture_config(assignment)
    fallback = _fallback(assignment.seed, assignment.horizon_ticks)
    assert resolved != fallback, (
        f"{case_id} still resolves the generic regional-migration fallback"
    )


@pytest.mark.parametrize("case_id", controlled_case_ids())
def test_controlled_case_has_a_driver(case_id: str) -> None:
    assignment = _mechanism_assignment(case_id)
    assert mechanism_driver_for(assignment) is not None, (
        f"{case_id} has no controlled driver, so production cannot record its facts"
    )
