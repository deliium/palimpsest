"""Production wiring guards for the V4-67 economic case fixtures and drivers."""

from __future__ import annotations

import pytest

from experiments.open_ended_benchmark_economy import (
    case_driver,
    resolve_case_fixture,
)
from experiments.open_ended_benchmark_models import (
    OpenEndedAssignment,
    OpenEndedExecutionPolicy,
    OpenEndedProfile,
)
from experiments.open_ended_benchmark_suite import registry
from experiments.regional_migration_scenario import regional_migration_scenario
from research_runner.open_ended_benchmark_composition import (
    mechanism_driver_for,
    resolve_fixture_config,
)
from simulation.runner_models import SimulationRunnerConfig
from simulation.runner_serialization import (
    decode_runner_config,
    encode_runner_config,
)

_CASES = (
    "trade-supply",
    "market-price",
    "credit-accounting",
    "distribution-mobility",
    "economic-cascade",
)


def _mechanism_assignment(case_id: str) -> OpenEndedAssignment:
    return registry().assignments(
        OpenEndedProfile.MECHANISM, case_ids=(case_id,)
    )[0]


def _fallback(seed: int, horizon: int) -> SimulationRunnerConfig:
    definition = regional_migration_scenario(seed=seed, max_ticks=horizon)
    by_id = {item.condition_id: item.runner_config for item in definition.conditions}
    return by_id["ay-accurate-evidence"]


@pytest.mark.parametrize("case_id", _CASES)
def test_economy_fixture_is_case_specific_and_round_trips(case_id: str) -> None:
    assignment = _mechanism_assignment(case_id)
    config = resolve_case_fixture(assignment)
    assert config is not None
    assert config != _fallback(assignment.seed, assignment.horizon_ticks)
    assert resolve_fixture_config(assignment) == config
    assert decode_runner_config(encode_runner_config(config)) == config


def test_unowned_case_has_no_economy_fixture_or_driver() -> None:
    assignment = _mechanism_assignment("organization-growth")
    assert resolve_case_fixture(assignment) is None
    assert case_driver(assignment) is None


@pytest.mark.parametrize("case_id", _CASES)
def test_economy_driver_is_mechanism_only(case_id: str) -> None:
    mechanism = _mechanism_assignment(case_id)
    assert case_driver(mechanism) is not None
    assert mechanism_driver_for(mechanism) is not None

    for policy in (
        OpenEndedExecutionPolicy.AUTONOMOUS,
        OpenEndedExecutionPolicy.DECLARED_TREATMENT,
    ):
        other = OpenEndedAssignment(
            suite_digest=mechanism.suite_digest,
            case_id=mechanism.case_id,
            variant_id=mechanism.variant_id,
            lane=mechanism.lane,
            seed=mechanism.seed,
            execution_policy=policy,
            fixture_id=mechanism.fixture_id,
            horizon_ticks=mechanism.horizon_ticks,
            assignment_id=mechanism.assignment_id,
        )
        assert case_driver(other) is None


def test_trade_supply_fixture_declares_exchange_regions_and_infrastructure() -> None:
    config = resolve_case_fixture(_mechanism_assignment("trade-supply"))
    assert config is not None
    assert config.resource_exchange_profile is not None
    assert config.regions_migration is not None
    assert config.v4_capability_flags.infrastructure_networks
    assert config.v3_capability_flags.multi_polity_migration
    assert config.collective_projects is not None


def test_market_price_fixture_enables_market_and_subjective_price_seams() -> None:
    config = resolve_case_fixture(_mechanism_assignment("market-price"))
    assert config is not None
    assert config.v4_capability_flags.markets_credit
    assert config.subjective_valuation is not None
    assert config.resource_exchange_profile is not None


def test_credit_accounting_fixture_enables_credit_and_record_seams() -> None:
    config = resolve_case_fixture(_mechanism_assignment("credit-accounting"))
    assert config is not None
    assert config.v4_capability_flags.markets_credit
    assert config.v4_capability_flags.organizations
    assert config.structured_commitments is not None
    assert config.durable_records is not None
    assert config.v3_capability_flags.cultural_historical_memory
    assert config.artifacts_enabled is False


def test_distribution_mobility_fixture_declares_generational_seams() -> None:
    config = resolve_case_fixture(_mechanism_assignment("distribution-mobility"))
    assert config is not None
    assert config.generational_run is not None
    assert config.population_lifecycle is not None
    assert config.kinship is not None
    assert config.v3_capability_flags.generational_population
    assert config.v3_capability_flags.kinship_inheritance
    assert config.stop_policy.stop_on_all_agents_terminal is False


def test_economic_cascade_fixture_declares_route_and_generative_seams() -> None:
    config = resolve_case_fixture(_mechanism_assignment("economic-cascade"))
    assert config is not None
    assert config.regions_migration is not None
    assert config.v4_capability_flags.infrastructure_networks
    assert config.v3_capability_flags.multi_polity_migration
    assert config.environmental_dynamics is not None
