"""Production wiring for the V4-67 epidemic and medical-learning cases."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from typing import cast

import pytest

from experiments.open_ended_benchmark_execution import (
    build_cell_from_observation,
    execute_open_ended_assignment,
)
from experiments.open_ended_benchmark_health import (
    case_driver,
    extractors,
    resolve_case_fixture,
)
from experiments.open_ended_benchmark_models import (
    OpenEndedAssignment,
    OpenEndedCheckStatus,
    OpenEndedExecutionPolicy,
    OpenEndedProfile,
)
from experiments.open_ended_benchmark_suite import get_case, registry
from simulation.runner_serialization import (
    decode_runner_config,
    encode_runner_config,
)

_CASE_IDS = ("epidemic-visibility", "medical-learning")
_MODE_ATTRIBUTES = {"medical_mode": "medical_beliefs"}


def _assignment(case_id: str) -> OpenEndedAssignment:
    return registry().assignments(OpenEndedProfile.MECHANISM, case_ids=(case_id,))[0]


def _research_assignment(case_id: str) -> OpenEndedAssignment:
    return registry().assignments(OpenEndedProfile.RESEARCH, case_ids=(case_id,))[0]


def test_health_module_ignores_unowned_cases() -> None:
    assignment = registry().assignments(
        OpenEndedProfile.MECHANISM, case_ids=("organization-growth",)
    )[0]
    assert resolve_case_fixture(assignment) is None
    assert case_driver(assignment) is None


@pytest.mark.parametrize("case_id", _CASE_IDS)
def test_health_driver_is_mechanism_only(case_id: str) -> None:
    mechanism = _assignment(case_id)
    assert case_driver(mechanism) is not None
    research = _research_assignment(case_id)
    assert research.execution_policy is OpenEndedExecutionPolicy.AUTONOMOUS
    assert case_driver(research) is None
    assert (
        case_driver(
            replace(
                mechanism,
                execution_policy=OpenEndedExecutionPolicy.AUTONOMOUS,
            )
        )
        is None
    )


@pytest.mark.parametrize("case_id", _CASE_IDS)
def test_health_fixture_is_case_specific_and_legal(case_id: str) -> None:
    assignment = _assignment(case_id)
    config = resolve_case_fixture(assignment)
    assert config is not None
    case = get_case(case_id)
    for spec in case.required_specs:
        assert getattr(config, spec, None) is not None, spec
    for mode in case.required_modes:
        attribute = _MODE_ATTRIBUTES[mode]
        assert getattr(config, attribute, None) is not None, mode
    for flag in case.required_flags:
        assert getattr(config.v4_capability_flags, flag) is True, flag
    assert config.disease_mechanics is not None
    assert config.medical_beliefs is not None
    assert decode_runner_config(encode_runner_config(config)) == config


@pytest.mark.parametrize("case_id", _CASE_IDS)
def test_controlled_health_execution_produces_native_facts(case_id: str) -> None:
    assignment = replace(_assignment(case_id), horizon_ticks=12)
    config = resolve_case_fixture(assignment)
    driver = case_driver(assignment)
    assert config is not None
    assert driver is not None
    observation = asyncio.run(
        execute_open_ended_assignment(assignment, config, case_driver=driver)
    )
    assert observation.ticks_committed == 12
    case = get_case(case_id)
    variant = next(
        item
        for item in case.variants
        if item.variant_id == assignment.variant_id
    )
    cell = build_cell_from_observation(
        observation, extractors=extractors()
    )
    checks = cast(list[dict[str, str]], cell["checks"])
    statuses = {check["check_id"]: check["status"] for check in checks}
    assert set(statuses) == set(variant.required_checks)
    assert all(
        statuses[check_id] == OpenEndedCheckStatus.PASS.value
        for check_id in variant.required_checks
    ), statuses
