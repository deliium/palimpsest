"""Continuity and fork tests for hierarchical scheduler evidence (V4-52)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from api.errors import ApiError
from api.simulation_manager import _validate_event_driven_wire
from simulation.branch_service import rematerialize_snapshot
from simulation.engine import WorldEngine
from simulation.event_driven_cognition import EventDrivenCognitionSpec
from simulation.fork_checkpoint import RunnerForkCheckpoint, fork_state_digest
from simulation.hierarchical_scheduler import encode_scheduler_tick_decision
from llm.routing import CognitiveModelTask, ModelRoutingSpec
from simulation.memory_finalization import InMemoryPendingFinalizationRepository
from simulation.models import RunId
from simulation.persistence import SnapshotId
from simulation.run_control import RunnerCrashInjected, RunnerCrashPoint
from simulation.runner import RunnerDependencyFactories, SimulationRunner
from simulation.runner_models import SimulationRunnerConfig
from simulation.runner_serialization import (
    encode_runner_config,
    scheduler_schedule_fingerprint,
)
from tests.unit.test_event_driven_cognition_runner import wait_planner as wait_planner
from tests.unit.test_hierarchical_scheduler_runner import v67_config


def _decision_bytes(receipt: object) -> bytes:
    decision = getattr(receipt, "scheduler_decision", None)
    assert decision is not None
    return encode_scheduler_tick_decision(decision)


@pytest.mark.asyncio
async def test_checkpoint_binds_schedule_and_requires_complete_v67_state(
    wait_planner: None,
) -> None:
    config = v67_config(owners=2, ticks=10, idle=64)
    async with await SimulationRunner.from_config(
        config, run_id=RunId("parent-v67-checkpoint")
    ) as runner:
        for _ in range(3):
            await runner.run_tick()
        checkpoint = await runner.capture_fork_checkpoint()
        control = checkpoint.runner_control
        sidecar = control.event_driven_cognition_state
        assert sidecar is not None
        assert sidecar.schedule_sha256 == scheduler_schedule_fingerprint(config)
        assert control.routine_policy_state is not None

        invalid_states = (
            replace(sidecar, schedule_sha256=None),
            replace(sidecar, schedule_sha256="0" * 64),
            replace(sidecar, boundary_tick=2),
            replace(sidecar, rows=sidecar.rows + sidecar.rows),
            replace(
                sidecar,
                spec=replace(sidecar.spec, max_idle_ticks=1),
            ),
        )
        for invalid in invalid_states:
            with pytest.raises(ValueError, match="event_driven_checkpoint_mismatch"):
                runner.apply_runtime_checkpoint(
                    replace(
                        control,
                        event_driven_cognition_state=invalid,
                    )
                )
        with pytest.raises(ValueError, match="routine_checkpoint_required"):
            runner.apply_runtime_checkpoint(replace(control, routine_policy_state=None))
        assert runner.export_runtime_checkpoint() == control


@pytest.mark.asyncio
async def test_restored_runner_reuses_the_same_next_decision(
    wait_planner: None,
) -> None:
    config = v67_config(owners=2, ticks=10, idle=64)
    async with (
        await SimulationRunner.from_config(config) as original,
        await SimulationRunner.from_config(config) as restored,
    ):
        for _ in range(4):
            assert (await original.run_tick()) == (await restored.run_tick())
        restored.apply_runtime_checkpoint(original.export_runtime_checkpoint())
        left = await original.run_tick()
        right = await restored.run_tick()
        assert left == right
        assert _decision_bytes(left) == _decision_bytes(right)


@pytest.mark.asyncio
async def test_fork_continues_absolute_cadence_from_quiet_and_periodic_ticks(
    wait_planner: None,
) -> None:
    config = v67_config(owners=1, ticks=10, idle=64)
    async with await SimulationRunner.from_config(
        config, run_id=RunId("parent-fork-v67")
    ) as parent:
        await parent.run_tick()
        quiet = await parent.capture_fork_checkpoint()
        quiet_child = await _fork_child(config, quiet, "child-quiet")
        try:
            assert (await quiet_child.run_tick()).scheduler_decision is not None
            assert (await parent.run_tick()).scheduler_decision is not None
        finally:
            await quiet_child.aclose()

        await parent.run_tick()
        periodic = await parent.capture_fork_checkpoint()
        periodic_child = await _fork_child(config, periodic, "child-periodic")
        try:
            parent_receipt = await parent.run_tick()
            child_receipt = await periodic_child.run_tick()
            assert parent_receipt == child_receipt
            assert _decision_bytes(parent_receipt) == _decision_bytes(child_receipt)
            assert parent_receipt.submission_count == 1
            assert parent_receipt.scheduler_decision is not None
            assert parent_receipt.scheduler_decision.tick == 3
        finally:
            await periodic_child.aclose()


async def _fork_child(
    config: SimulationRunnerConfig,
    checkpoint: RunnerForkCheckpoint,
    child_id: str,
) -> SimulationRunner:
    snapshot = rematerialize_snapshot(
        checkpoint.snapshot,
        child_run_id=RunId(child_id),
        snapshot_id=SnapshotId(f"{child_id}-snapshot"),
        predecessor_commit_hash=None,
        next_tick=checkpoint.boundary_tick,
    )
    engine = WorldEngine.restore_from_snapshot(snapshot)
    return await SimulationRunner.from_fork_checkpoint(
        config,
        run_id=RunId(child_id),
        checkpoint=checkpoint,
        restored_engine=engine,
    )


@pytest.mark.asyncio
async def test_fork_digest_binds_schedule_and_full_wake_cursor(
    wait_planner: None,
) -> None:
    config = v67_config(owners=1, ticks=10, idle=64)
    async with await SimulationRunner.from_config(
        config, run_id=RunId("parent-v67-digest")
    ) as runner:
        await runner.run_tick()
        await runner.run_tick()
        checkpoint = await runner.capture_fork_checkpoint()
    digest = fork_state_digest(checkpoint)
    control = checkpoint.runner_control
    sidecar = control.event_driven_cognition_state
    assert sidecar is not None and sidecar.schedule_sha256 is not None

    schedule_swap = replace(
        checkpoint,
        runner_control=replace(
            control,
            event_driven_cognition_state=replace(sidecar, schedule_sha256="f" * 64),
        ),
    )
    assert fork_state_digest(schedule_swap) != digest

    owner, wake = sidecar.rows[0]
    cursor_swap = replace(
        checkpoint,
        runner_control=replace(
            control,
            event_driven_cognition_state=replace(
                sidecar,
                rows=((owner, replace(wake, last_invocation_tick=1)),),
            ),
        ),
    )
    assert fork_state_digest(cursor_swap) != digest
    assert fork_state_digest(checkpoint) == digest


@pytest.mark.asyncio
async def test_recovered_tick_reuses_exact_staged_decision(
    wait_planner: None,
) -> None:
    config = v67_config(owners=2, ticks=10, idle=64)
    pending = InMemoryPendingFinalizationRepository()
    async with (
        await SimulationRunner.from_config(config) as twin,
        await SimulationRunner.from_config(
            config,
            factories=RunnerDependencyFactories(pending_finalizations=pending),
        ) as recovered,
    ):
        assert (await twin.run_tick()) == (await recovered.run_tick())

        def crash(point: RunnerCrashPoint, _ordinal: int | None) -> None:
            if point is RunnerCrashPoint.AFTER_OBJECTIVE_COMMIT:
                raise RunnerCrashInjected(point)

        recovered.set_crash_hook(crash)
        with pytest.raises(RunnerCrashInjected):
            await recovered.run_tick()
        recovered.set_crash_hook(None)
        restored = await recovered.recover_pending_finalizations()
        expected = await twin.run_tick()
        assert restored.scheduler_decision is not None
        assert restored.scheduler_decision == expected.scheduler_decision
        assert _decision_bytes(restored) == _decision_bytes(expected)
        assert not await pending.list_pending_for_run(run_id=recovered.run_id)


def test_api_wire_guard_accepts_only_matching_v67_payload() -> None:
    config = v67_config(owners=1, ticks=3)
    payload = encode_runner_config(config)
    _validate_event_driven_wire(payload, "runner-config-v67", "run-1")
    with pytest.raises(ApiError):
        _validate_event_driven_wire(payload, "runner-config-v66", "run-1")
    with pytest.raises(ApiError):
        _validate_event_driven_wire(payload, "runner-config-v4", "run-1")

    prior = replace(config, hierarchical_scheduler=None)
    prior_payload = encode_runner_config(prior)
    with pytest.raises(ApiError):
        _validate_event_driven_wire(prior_payload, "runner-config-v67", "run-1")
    _validate_event_driven_wire(prior_payload, prior.wire_schema_version, "run-1")


def test_v67_checkpoint_requires_a_wake_spec() -> None:
    config = v67_config(owners=1, ticks=3)
    assert config.hierarchical_scheduler is not None
    with pytest.raises(ValueError, match="hierarchical_scheduler_requires_wake_policy"):
        replace(
            config,
            event_driven_cognition=None,
            hierarchical_scheduler=config.hierarchical_scheduler,
        )
    assert EventDrivenCognitionSpec(max_idle_ticks=64) == config.event_driven_cognition


def test_api_wire_guard_accepts_scheduled_v68_and_keeps_legacy_opaque() -> None:
    base = v67_config(owners=1, ticks=3)
    config = replace(
        base,
        provider=replace(base.provider, model="base-model-v1"),
        model_routing=ModelRoutingSpec(
            models=((CognitiveModelTask.PLANNING, "plan-model-v1"),)
        ),
    )
    payload = encode_runner_config(config)
    _validate_event_driven_wire(payload, "runner-config-v68", "run-1")
    with pytest.raises(ApiError):
        _validate_event_driven_wire(payload, "runner-config-v67", "run-1")
    with pytest.raises(ApiError):
        _validate_event_driven_wire(payload, "runner-config-v4", "run-1")
    _validate_event_driven_wire(b"not-json", "runner-config-v4", "run-1")
