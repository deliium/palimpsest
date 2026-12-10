"""Production wiring guard for the V4-67 inter-society cases."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from typing import cast

import pytest

from experiments.open_ended_benchmark_case_facts import CaseFactError
from experiments.open_ended_benchmark_execution import (
    build_cell_from_observation,
    execute_open_ended_assignment,
)
from experiments.open_ended_benchmark_inter_society import (
    case_driver,
    extractors,
    resolve_case_fixture,
)
from experiments.open_ended_benchmark_models import (
    OpenEndedAssignment,
    OpenEndedCheckReceipt,
    OpenEndedCheckStatus,
    OpenEndedExecutionPolicy,
    OpenEndedProfile,
)
from experiments.open_ended_benchmark_suite import (
    controlled_case_ids,
    get_case,
    registry,
)
from experiments.regional_migration_scenario import regional_migration_scenario
from research_runner.open_ended_benchmark_composition import (
    mechanism_driver_for,
    resolve_fixture_config,
)
from simulation.runner_models import SimulationRunnerConfig
from simulation.runner_serialization import decode_runner_config, encode_runner_config

_CASE_IDS = (
    "diplomacy-treaty",
    "contested-border",
    "conflict-ceasefire",
    "migration-contact",
)


def _fallback(seed: int, horizon: int) -> SimulationRunnerConfig:
    definition = regional_migration_scenario(seed=seed, max_ticks=horizon)
    by_id = {item.condition_id: item.runner_config for item in definition.conditions}
    return by_id["ay-accurate-evidence"]


def _mechanism_assignment(case_id: str) -> OpenEndedAssignment:
    return registry().assignments(
        OpenEndedProfile.MECHANISM, case_ids=(case_id,)
    )[0]


def _autonomous_assignment(case_id: str) -> OpenEndedAssignment:
    return registry().assignments(
        OpenEndedProfile.RESEARCH, case_ids=(case_id,)
    )[0]


@pytest.mark.parametrize("case_id", _CASE_IDS)
def test_inter_society_fixture_is_case_specific_and_legal(case_id: str) -> None:
    assignment = _mechanism_assignment(case_id)
    config = resolve_fixture_config(assignment)
    fallback = _fallback(assignment.seed, assignment.horizon_ticks)
    assert config != fallback
    assert decode_runner_config(encode_runner_config(config)) == config
    assert config.regions_migration is not None
    assert len(config.regions_migration.regions) >= 2
    assert config.stop_policy.max_ticks == assignment.horizon_ticks

    case = get_case(case_id)
    flags = config.v4_capability_flags
    for spec in case.required_specs:
        if spec == "regions_migration":
            assert config.regions_migration is not None
        elif spec == "cultural_contact":
            assert config.cultural_contact is not None
        elif spec == "diplomacy":
            assert flags.diplomacy is True
        elif spec == "organizations":
            assert flags.organizations is True
        elif spec == "organized_conflict":
            assert flags.organized_conflict is True
        else:  # pragma: no cover - registry guard
            pytest.fail(f"unmapped required spec {spec}")
    for mode in case.required_modes:
        if mode == "diplomacy_mode":
            assert flags.diplomacy is True
        elif mode == "organized_conflict_mode":
            assert flags.organized_conflict is True
        elif mode == "territorial_claim_mode":
            assert any(
                agent.cognition.territorial_claim_mode.value == "deterministic"
                for agent in config.agents
            )
        elif mode == "regional_migration_mode":
            assert config.regions_migration.cognition_mode.value == "deterministic"
        else:  # pragma: no cover - registry guard
            pytest.fail(f"unmapped required mode {mode}")
    for flag in case.required_flags:
        if flag == "multi_polity_migration":
            assert config.v3_capability_flags.multi_polity_migration is True
        elif flag == "diplomacy":
            assert flags.diplomacy is True
        elif flag == "organizations":
            assert flags.organizations is True
        elif flag == "organized_conflict":
            assert flags.organized_conflict is True
        else:  # pragma: no cover - registry guard
            pytest.fail(f"unmapped required flag {flag}")


@pytest.mark.parametrize("case_id", _CASE_IDS)
def test_inter_society_driver_only_wires_mechanism_lane(case_id: str) -> None:
    controlled = _mechanism_assignment(case_id)
    assert controlled.execution_policy is OpenEndedExecutionPolicy.MECHANISM
    assert mechanism_driver_for(controlled) is not None
    assert case_driver(controlled) is not None

    autonomous = _autonomous_assignment(case_id)
    assert autonomous.execution_policy is OpenEndedExecutionPolicy.AUTONOMOUS
    assert case_driver(autonomous) is None


def test_inter_society_resolver_ignores_unowned_cases() -> None:
    other_case = next(
        case_id for case_id in controlled_case_ids() if case_id not in _CASE_IDS
    )
    assignment = _mechanism_assignment(other_case)
    assert resolve_case_fixture(assignment) is None
    assert case_driver(assignment) is None


@pytest.mark.parametrize("case_id", _CASE_IDS)
def test_inter_society_controlled_run_emits_native_case_facts(case_id: str) -> None:
    assignment = _mechanism_assignment(case_id)
    shortened = replace(assignment, horizon_ticks=8)
    config = resolve_case_fixture(shortened)
    assert config is not None
    driver = case_driver(shortened)
    assert driver is not None

    observation = asyncio.run(
        execute_open_ended_assignment(
            shortened,
            config,
            case_driver=driver,
            run_id=f"wiring-{case_id}",
        )
    )
    assert observation.ticks_committed == shortened.horizon_ticks
    assert observation.case_facts

    cell = build_cell_from_observation(observation, extractors=extractors())
    checks = cast(list[dict[str, str]], cell["checks"])
    statuses = {check["check_id"]: check["status"] for check in checks}
    assert statuses
    for check_id, status in statuses.items():
        assert status == OpenEndedCheckStatus.PASS.value, check_id


def test_inter_society_fact_readers_fail_closed() -> None:
    from experiments.open_ended_benchmark_inter_society import _guard

    def missing(_observation: object) -> OpenEndedCheckReceipt:
        raise CaseFactError("inter.missing")

    guarded = _guard("inter-missing", missing)
    from tests.unit.open_ended_helpers import observation

    receipt = guarded(observation("diplomacy-treaty", {}))
    assert receipt.status is OpenEndedCheckStatus.UNAVAILABLE
