"""Unit tests for ordinary-run execution and native evidence folding."""

from __future__ import annotations

from dataclasses import replace
from typing import cast

import pytest

from experiments.infrastructure_networks_scenario import (
    infrastructure_networks_scenario,
)
from experiments.open_ended_benchmark_evidence import (
    OpenEndedEvidenceError,
    observed_receipt,
)
from experiments.open_ended_benchmark_execution import (
    OpenEndedExecutionError,
    build_cell_from_observation,
    execute_open_ended_assignment,
    preflight_config,
    verify_objective_twin,
)
from experiments.open_ended_benchmark_models import (
    OPEN_ENDED_CELL_SCHEMA_ID,
    OPEN_ENDED_MECHANISM_SEED,
    OpenEndedAssignment,
    OpenEndedBenchmarkError,
    OpenEndedCheckStatus,
    OpenEndedCoverage,
    OpenEndedEvidence,
    OpenEndedExecutionPolicy,
    OpenEndedExecutionStatus,
    OpenEndedLane,
    OpenEndedSourceKind,
    assignment_identity,
    decode_document,
    encode_document,
)
from experiments.open_ended_benchmark_suite import get_case, registry
from experiments.regional_migration_scenario import regional_migration_scenario
from simulation.runner_models import SimulationRunnerConfig
from tests.fakes.resilience_disaster_fixture import drought_stock_base
from world.actions import Wait


def _config(max_ticks: int = 2) -> SimulationRunnerConfig:
    definition = regional_migration_scenario(seed=23, max_ticks=max_ticks)
    return next(
        item.runner_config
        for item in definition.conditions
        if item.condition_id == "ay-accurate-evidence"
    )


def _assignment(
    *,
    horizon: int = 2,
    policy: OpenEndedExecutionPolicy = OpenEndedExecutionPolicy.MECHANISM,
) -> OpenEndedAssignment:
    suite_digest = registry().suite_digest()
    lane = (
        OpenEndedLane.MECHANISM
        if policy is OpenEndedExecutionPolicy.MECHANISM
        else OpenEndedLane.RESEARCH
    )
    case_id = "organization-growth"
    variant_id = "controlled" if lane is OpenEndedLane.MECHANISM else "autonomous"
    return OpenEndedAssignment(
        suite_digest=suite_digest,
        case_id=case_id,
        variant_id=variant_id,
        lane=lane,
        seed=OPEN_ENDED_MECHANISM_SEED,
        execution_policy=policy,
        fixture_id=f"fixture-{case_id}-{variant_id}",
        horizon_ticks=horizon,
        assignment_id=assignment_identity(
            suite_digest=suite_digest,
            case_id=case_id,
            variant_id=variant_id,
            lane=lane,
            seed=OPEN_ENDED_MECHANISM_SEED,
        ),
    )


class _WaitArbiter:
    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object = None
    ) -> Wait:
        del tick, agent_id, proposed_command
        return Wait()


@pytest.mark.asyncio
async def test_preflight_round_trip_and_one_committed_tick() -> None:
    preflight = await preflight_config(_config(2))
    assert preflight.committed_ticks == 1
    assert preflight.objective_state_hash
    assert preflight.capture_support["regions_migration"] is True
    assert "v3:multi_polity_migration" in preflight.enabled_capabilities


@pytest.mark.asyncio
async def test_v56_and_v63_native_donors_preflight() -> None:
    base = next(
        item.runner_config
        for item in regional_migration_scenario(seed=23, max_ticks=2).conditions
        if item.condition_id == "ay-channel-off"
    )
    infrastructure = infrastructure_networks_scenario(base, max_ticks=2)
    treatment = next(
        item.runner_config
        for item in infrastructure.conditions
        if item.condition_id == "infra-treatment"
    )
    v56 = await preflight_config(treatment)
    assert v56.schema_version == "runner-config-v56"
    assert "v4:infrastructure_networks" in v56.enabled_capabilities
    v63 = await preflight_config(drought_stock_base(max_ticks=2))
    assert v63.schema_version == "runner-config-v63"
    assert v63.capture_support["disasters"] is True
    assert "v4:disasters" in v63.enabled_capabilities


@pytest.mark.asyncio
async def test_controlled_lane_accepts_ordinary_driver_and_samples_boundaries() -> None:
    observation = await execute_open_ended_assignment(
        _assignment(),
        _config(2),
        configurator=lambda runner: runner.set_intervention_arbiter(_WaitArbiter()),
    )
    assert observation.ticks_committed == 2
    assert len(observation.boundaries) == 3
    assert observation.probe_failures == ()
    assert observation.boundaries[-1].active_owner_count == 4


@pytest.mark.asyncio
async def test_autonomous_lane_rejects_authored_driver() -> None:
    with pytest.raises(OpenEndedExecutionError, match="forbids_driver"):
        await execute_open_ended_assignment(
            _assignment(policy=OpenEndedExecutionPolicy.AUTONOMOUS),
            _config(2),
            configurator=lambda runner: None,
        )


@pytest.mark.asyncio
async def test_missing_extractor_is_unavailable_not_a_zero() -> None:
    observation = await execute_open_ended_assignment(_assignment(), _config(2))
    cell = build_cell_from_observation(observation)
    checks = cast(list[dict[str, object]], cell["checks"])
    assert cell["execution_status"] == OpenEndedExecutionStatus.COMPLETED.value
    assert cell["evidence"] == OpenEndedEvidence.PARTIAL.value
    assert all(
        check["status"] == OpenEndedCheckStatus.UNAVAILABLE.value for check in checks
    )
    assert all(check["count"] is None for check in checks)


@pytest.mark.asyncio
async def test_passing_extractors_produce_complete_evidence() -> None:
    observation = await execute_open_ended_assignment(_assignment(), _config(2))
    case = get_case(observation.assignment.case_id)
    variant = next(
        item
        for item in case.variants
        if item.variant_id == observation.assignment.variant_id
    )
    extractors = {
        check_id: (
            lambda obs, check_id=check_id: observed_receipt(
                check_id,
                observation=obs,
                status=OpenEndedCheckStatus.PASS,
                reason_code="native_witness",
                source_kind=OpenEndedSourceKind.OBJECTIVE_EVENT,
                reference_id="event-1",
                count=1,
                denominator=1,
            )
        )
        for check_id in variant.required_checks
    }
    cell = build_cell_from_observation(observation, extractors=extractors)
    checks = cast(list[dict[str, object]], cell["checks"])
    assert cell["evidence"] == OpenEndedEvidence.COMPLETE.value
    assert cell["coverage"] == OpenEndedCoverage.EXERCISED.value
    assert all(check["status"] == "pass" for check in checks)


@pytest.mark.asyncio
async def test_partial_finalization_is_excluded_from_complete_evidence() -> None:
    observation = await execute_open_ended_assignment(
        _assignment(horizon=4), _config(2)
    )
    cell = build_cell_from_observation(observation)
    assert cell["execution_status"] == OpenEndedExecutionStatus.INTERRUPTED.value
    assert cell["evidence"] != OpenEndedEvidence.COMPLETE.value
    assert cell["terminal_digest"] is None


@pytest.mark.asyncio
async def test_deterministic_twins_match_and_audit_ids_stay_outside_identity() -> None:
    assignment = _assignment()
    first = await execute_open_ended_assignment(assignment, _config(2))
    second = await execute_open_ended_assignment(assignment, _config(2))
    verify_objective_twin(first, second)
    cell_a = build_cell_from_observation(first, audit_id="audit-a")
    cell_b = build_cell_from_observation(second, audit_id="audit-b")
    assignment_a = cast(dict[str, object], cell_a["assignment"])
    assignment_b = cast(dict[str, object], cell_b["assignment"])
    assert assignment_a["assignment_id"] == assignment_b["assignment_id"]
    assert cell_a["artifact_hash"] != cell_b["artifact_hash"]


@pytest.mark.asyncio
async def test_tampered_cell_is_rejected() -> None:
    observation = await execute_open_ended_assignment(_assignment(), _config(2))
    cell = build_cell_from_observation(observation, replay_status="verified_twin")
    payload = encode_document(cell, schema_id=OPEN_ENDED_CELL_SCHEMA_ID)
    decoded = decode_document(payload, schema_id=OPEN_ENDED_CELL_SCHEMA_ID)
    decoded["terminal_digest"] = "b" * 64
    with pytest.raises(OpenEndedBenchmarkError) as caught:
        encode_document(decoded, schema_id=OPEN_ENDED_CELL_SCHEMA_ID)
    assert caught.value.code == "artifact_hash_mismatch"


@pytest.mark.asyncio
async def test_twin_verification_rejects_changed_config() -> None:
    first = await execute_open_ended_assignment(_assignment(), _config(2))
    other = await execute_open_ended_assignment(
        _assignment(),
        replace(_config(2), seed=24),
    )
    with pytest.raises(OpenEndedExecutionError, match="twin_config_mismatch"):
        verify_objective_twin(first, other)


def test_evidence_guards_are_explicit() -> None:
    assert issubclass(OpenEndedEvidenceError, RuntimeError)
