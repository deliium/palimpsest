"""Production wiring for the V4-67 science cases.

Each owned case must resolve a case-specific native fixture and a controlled
driver that derives facts only from committed native evidence.
"""

from __future__ import annotations

from dataclasses import replace
from typing import cast

import pytest

from experiments.open_ended_benchmark_execution import (
    build_cell_from_observation,
    execute_open_ended_assignment,
    preflight_config,
)
from experiments.open_ended_benchmark_models import (
    OpenEndedAssignment,
    OpenEndedExecutionPolicy,
    OpenEndedProfile,
)
from experiments.open_ended_benchmark_science import (
    case_driver,
    extractors,
    resolve_case_fixture,
)
from experiments.open_ended_benchmark_suite import registry
from experiments.regional_migration_scenario import regional_migration_scenario
from simulation.runner_models import SimulationRunnerConfig
from simulation.runner_serialization import (
    decode_runner_config,
    encode_runner_config,
)

pytestmark = pytest.mark.unit

_OWNED = (
    "hypothesis-experiment",
    "replication-measurement",
    "theory-prediction",
    "knowledge-institution",
)

_HORIZONS = {
    "hypothesis-experiment": 4,
    "replication-measurement": 6,
    "theory-prediction": 32,
    "knowledge-institution": 40,
}


def _assignment(
    case_id: str,
    *,
    profile: OpenEndedProfile = OpenEndedProfile.MECHANISM,
    horizon: int | None = None,
) -> OpenEndedAssignment:
    assignment = registry().assignments(profile, case_ids=(case_id,))[0]
    if horizon is not None:
        assignment = replace(assignment, horizon_ticks=horizon)
    return assignment


def _fallback(assignment: OpenEndedAssignment) -> SimulationRunnerConfig:
    definition = regional_migration_scenario(
        seed=assignment.seed, max_ticks=assignment.horizon_ticks
    )
    return {
        row.condition_id: row.runner_config for row in definition.conditions
    }["ay-accurate-evidence"]


def test_foreign_case_is_not_owned() -> None:
    assignment = _assignment("trade-supply")
    assert resolve_case_fixture(assignment) is None
    assert case_driver(assignment) is None


@pytest.mark.parametrize("case_id", _OWNED)
def test_owned_case_has_a_case_specific_fixture(case_id: str) -> None:
    assignment = _assignment(case_id)
    config = resolve_case_fixture(assignment)
    assert config is not None
    assert config != _fallback(assignment)


@pytest.mark.parametrize("case_id", _OWNED)
def test_fixture_satisfies_case_specs_and_flags(case_id: str) -> None:
    assignment = _assignment(case_id)
    config = resolve_case_fixture(assignment)
    assert config is not None
    assert config.v4_capability_flags.science is True
    assert config.bounded_experimentation is not None
    if case_id == "replication-measurement":
        assert config.measurement_instruments is not None
    if case_id == "theory-prediction":
        assert config.capability_flags.predictive_world_model is True
    if case_id == "knowledge-institution":
        assert config.knowledge_genealogy is not None
        assert config.generational_run is not None
        assert config.v3_capability_flags.generational_population is True
        assert config.v3_capability_flags.cultural_historical_memory is True


@pytest.mark.parametrize("case_id", _OWNED)
def test_fixture_roundtrips_the_normal_codec(case_id: str) -> None:
    config = resolve_case_fixture(_assignment(case_id))
    assert config is not None
    assert decode_runner_config(encode_runner_config(config)) == config


@pytest.mark.parametrize("case_id", _OWNED)
def test_driver_requires_the_mechanism_policy(case_id: str) -> None:
    mechanism = _assignment(case_id)
    autonomous = _assignment(case_id, profile=OpenEndedProfile.RESEARCH)
    declared = replace(
        mechanism,
        execution_policy=OpenEndedExecutionPolicy.DECLARED_TREATMENT,
    )
    assert case_driver(mechanism) is not None
    assert case_driver(autonomous) is None
    assert case_driver(declared) is None


@pytest.mark.parametrize("case_id", _OWNED)
@pytest.mark.asyncio
async def test_fixture_preflights(case_id: str) -> None:
    config = resolve_case_fixture(_assignment(case_id, horizon=2))
    assert config is not None
    preflight = await preflight_config(config)
    assert preflight.committed_ticks >= 1


@pytest.mark.parametrize("case_id", _OWNED)
@pytest.mark.asyncio
async def test_driver_produces_genuine_case_facts(case_id: str) -> None:
    horizon = _HORIZONS[case_id]
    assignment = _assignment(case_id, horizon=horizon)
    config = resolve_case_fixture(assignment)
    driver = case_driver(assignment)
    assert config is not None
    assert driver is not None

    observation = await execute_open_ended_assignment(
        assignment, config, case_driver=driver
    )
    assert observation.ticks_committed == horizon
    cell = build_cell_from_observation(
        observation, extractors=extractors()
    )
    checks = cast(list[dict[str, str]], cell["checks"])
    assert checks
    for check in checks:
        assert check["reason_code"] != "case_fact_unavailable"
        assert check["status"] == "pass"
