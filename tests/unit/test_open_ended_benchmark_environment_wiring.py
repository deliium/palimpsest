"""Production wiring for ecology, disruption and continuity cases."""

from __future__ import annotations

from dataclasses import replace
from typing import cast

import pytest

from experiments.models import ExperimentCondition
from experiments.open_ended_benchmark_environment import (
    case_driver,
    extractors,
    resolve_case_fixture,
)
from experiments.open_ended_benchmark_execution import (
    build_cell_from_observation,
    execute_open_ended_assignment,
)
from experiments.open_ended_benchmark_models import (
    OpenEndedAssignment,
    OpenEndedExecutionPolicy,
    OpenEndedProfile,
)
from experiments.open_ended_benchmark_suite import registry
from experiments.regional_migration_scenario import regional_migration_scenario
from research_runner.open_ended_benchmark_composition import resolve_fixture_config
from simulation.runner_serialization import (
    decode_runner_config,
    encode_runner_config,
)

_OWNED_CASES = (
    "renewal-overdraw",
    "commons-response",
    "disaster-infrastructure",
    "shock-knowledge-loss",
    "fragmentation-recovery",
)

_TEST_HORIZONS = {
    "renewal-overdraw": 14,
    "commons-response": 8,
    "disaster-infrastructure": 36,
    "shock-knowledge-loss": 12,
    "fragmentation-recovery": 20,
}

_EXPECTED_FACTS = {
    "renewal-overdraw": {
        "environment.stock_traces",
        "environment.stock_ids",
        "environment.degradation_windows",
        "environment.recovery_windows",
        "environment.belief_changed_stock",
    },
    "commons-response": {
        "environment.pressure_windows",
        "environment.governance_declarations",
        "environment.governance_uptake",
        "environment.rules_forced_rest",
    },
    "disaster-infrastructure": {
        "environment.physical_loss",
        "environment.route_service_change",
        "environment.analytical_flag_substituted",
    },
    "shock-knowledge-loss": {
        "environment.lost_objects",
        "environment.knowledge_availability",
        "environment.coverage_complete",
    },
    "fragmentation-recovery": {
        "environment.resilience_panels",
        "environment.continuity_evidence",
        "environment.successor_evidence",
        "environment.collapse_state_transition",
    },
}


def _assignment(
    case_id: str, *, horizon: int | None = None
) -> OpenEndedAssignment:
    assignment = registry().assignments(
        OpenEndedProfile.MECHANISM, case_ids=(case_id,)
    )[0]
    if horizon is None:
        return assignment
    return replace(assignment, horizon_ticks=horizon)


def _fallback(seed: int, horizon: int) -> ExperimentCondition:
    definition = regional_migration_scenario(seed=seed, max_ticks=horizon)
    by_id = {item.condition_id: item for item in definition.conditions}
    return by_id["ay-accurate-evidence"]


@pytest.mark.parametrize("case_id", _OWNED_CASES)
def test_resolved_fixture_is_case_specific_and_roundtrips(case_id: str) -> None:
    assignment = _assignment(case_id)
    resolved = resolve_case_fixture(assignment)
    assert resolved is not None
    assert cast(object, resolved) != _fallback(
        assignment.seed, assignment.horizon_ticks
    )
    assert decode_runner_config(encode_runner_config(resolved)) == resolved
    assert cast(object, resolve_fixture_config(assignment)) != _fallback(
        assignment.seed, assignment.horizon_ticks
    )


def test_resolver_ignores_cases_owned_by_other_modules() -> None:
    foreign = _assignment("organization-growth")
    assert resolve_case_fixture(foreign) is None
    assert case_driver(foreign) is None


@pytest.mark.parametrize("case_id", _OWNED_CASES)
def test_only_the_mechanism_lane_receives_a_controlled_driver(case_id: str) -> None:
    assignment = _assignment(case_id)
    assert case_driver(assignment) is not None
    for policy in (
        OpenEndedExecutionPolicy.AUTONOMOUS,
        OpenEndedExecutionPolicy.DECLARED_TREATMENT,
    ):
        assert case_driver(replace(assignment, execution_policy=policy)) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("case_id", _OWNED_CASES)
async def test_controlled_driver_produces_native_case_facts(case_id: str) -> None:
    horizon = _TEST_HORIZONS[case_id]
    assignment = _assignment(case_id, horizon=horizon)
    config = resolve_case_fixture(assignment)
    assert config is not None
    observation = await execute_open_ended_assignment(
        assignment, config, case_driver=case_driver(assignment)
    )
    assert observation.ticks_committed == horizon
    assert observation.probe_failures == ()
    assert _EXPECTED_FACTS[case_id] <= set(observation.case_facts)
    cell = build_cell_from_observation(
        observation, extractors=extractors()
    )
    checks = cast(list[dict[str, str]], cell["checks"])
    statuses = {check["check_id"]: check["status"] for check in checks}
    assert statuses
    assert all(status != "unavailable" for status in statuses.values())
    assert all(status == "pass" for status in statuses.values())
