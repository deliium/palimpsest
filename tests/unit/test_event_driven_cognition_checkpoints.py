from dataclasses import replace

import pytest

from simulation.branch_service import rematerialize_snapshot
from simulation.engine import WorldEngine
from simulation.event_driven_cognition import EventDrivenCognitionSpec
from simulation.models import RunId
from simulation.persistence import SnapshotId
from simulation.runner import SimulationRunner
from simulation.runner_models import ReflectionMode
from tests.unit.test_event_driven_cognition_runner import quiet_config
from tests.unit.test_event_driven_cognition_runner import wait_planner as wait_planner
from tests.unit.test_runner_active_owners import _active_config
from world.models import LifeStatus


async def test_mid_idle_fork_preserves_absolute_cadence_and_independent_state(
    wait_planner: None,
) -> None:
    config = quiet_config(ticks=8)
    async with await SimulationRunner.from_config(
        config, run_id=RunId("parent-wake")
    ) as parent:
        assert (await parent.run_tick()).submission_count == 1
        assert (await parent.run_tick()).submission_count == 0
        checkpoint = await parent.capture_fork_checkpoint()
        state = checkpoint.runner_control.event_driven_cognition_state
        assert state is not None
        assert state.rows[0][1].last_screened_tick == 1
        assert state.rows[0][1].last_invocation_tick == 0
        invalid_states = (
            None,
            replace(state, boundary_tick=1),
            replace(state, rows=state.rows + state.rows),
            replace(state, spec=replace(state.spec, max_idle_ticks=5)),
        )
        for invalid in invalid_states:
            with pytest.raises(ValueError, match="event_driven_checkpoint_mismatch"):
                parent.apply_runtime_checkpoint(
                    replace(
                        checkpoint.runner_control,
                        event_driven_cognition_state=invalid,
                    )
                )
        assert parent.export_runtime_checkpoint() == checkpoint.runner_control
        parent.apply_runtime_checkpoint(checkpoint.runner_control)
        child_id = RunId("child-wake")
        snapshot = rematerialize_snapshot(
            checkpoint.snapshot,
            child_run_id=child_id,
            snapshot_id=SnapshotId("child-wake-snapshot"),
            predecessor_commit_hash=None,
            next_tick=checkpoint.boundary_tick,
        )
        engine = WorldEngine.restore_from_snapshot(snapshot)
        async with await SimulationRunner.from_fork_checkpoint(
            config,
            run_id=child_id,
            checkpoint=checkpoint,
            restored_engine=engine,
        ) as child:
            assert (await child.run_tick()).submission_count == 0
            assert (await child.run_tick()).submission_count == 1
            assert parent.ticks_committed == 2
            assert (
                parent.export_runtime_checkpoint().event_driven_cognition_state == state
            )
            assert (await parent.run_tick()).submission_count == 0
            assert (await parent.run_tick()).submission_count == 1
            assert (
                parent.export_runtime_checkpoint().event_driven_cognition_state
                == child.export_runtime_checkpoint().event_driven_cognition_state
            )


async def test_checkpoint_distinguishes_entrant_and_unobserved_death(
    wait_planner: None,
) -> None:
    workload, base = _active_config(ticks=10)
    config = replace(base, event_driven_cognition=EventDrivenCognitionSpec())
    async with await SimulationRunner.from_config(
        config, run_id=workload.run_id
    ) as runner:
        found_joint_boundary = False
        for _ in range(9):
            await runner.run_tick()
            checkpoint = runner.export_runtime_checkpoint()
            sidecar = checkpoint.event_driven_cognition_state
            assert sidecar is not None
            dead_bodies = {
                body.entity_id
                for body in runner.engine.detached_bodies()
                if body.life_status is LifeStatus.DEAD
            }
            dead = {
                registration.agent_id
                for registration in runner.engine.ordered_registrations
                if registration.entity_id in dead_bodies
            }
            unobserved_dead = dead & dict(sidecar.rows).keys()
            if not (sidecar.newly_bound and unobserved_dead):
                continue
            found_joint_boundary = True
            runner.apply_runtime_checkpoint(checkpoint)
            await runner.run_tick()
            next_sidecar = (
                runner.export_runtime_checkpoint().event_driven_cognition_state
            )
            assert next_sidecar is not None
            rows = dict(next_sidecar.rows)
            assert not unobserved_dead & rows.keys()
            assert all(
                rows[owner].last_invocation_tick == sidecar.boundary_tick
                for owner in sidecar.newly_bound
            )
            break
        assert found_joint_boundary


async def test_checkpoint_at_scheduled_reflection_boundary(wait_planner: None) -> None:
    base = quiet_config(ticks=10, idle=16)
    owner = base.agents[0]
    config = replace(
        base,
        schema_version="runner-config-v6",
        agents=(
            replace(
                owner,
                cognition=replace(
                    owner.cognition,
                    reflection_mode=ReflectionMode.DETERMINISTIC,
                ),
            ),
        ),
    )
    async with (
        await SimulationRunner.from_config(config) as original,
        await SimulationRunner.from_config(config) as restored,
    ):
        for tick in range(7):
            assert (await original.run_tick()).submission_count == int(tick == 0)
            assert (await restored.run_tick()).submission_count == int(tick == 0)
        restored.apply_runtime_checkpoint(original.export_runtime_checkpoint())
        assert (await original.run_tick()) == (await restored.run_tick())
        assert restored.ticks_committed == 8
        scheduler = restored.export_runtime_checkpoint().event_driven_cognition_state
        assert scheduler is not None
        assert scheduler.rows[0][1].last_scheduled_reflection_probe_tick == 7
        assert scheduler.rows[0][1].last_invocation_tick == 7
        assert (await restored.run_tick()).submission_count == 0
