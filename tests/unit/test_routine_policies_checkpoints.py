from dataclasses import replace

import pytest

from agents.cognition.deliberation import CommandPlanner
from agents.cognition.models import ActionPlan, CognitiveLoopInput
from agents.models import AgentId
from simulation.fork_checkpoint import fork_state_digest
from simulation.routine_policy_config import RoutinePolicySpec
from simulation.run_control import RoutinePolicyCheckpoint
from simulation.runner import SimulationRunner
from simulation.runner_models import SimulationRunnerConfig
from tests.unit.test_event_driven_cognition_runner import quiet_config
from world.actions import Wait


@pytest.fixture
def wait_planner(monkeypatch: pytest.MonkeyPatch) -> None:
    async def wait(
        _self: CommandPlanner, data: CognitiveLoopInput, *args: object, **kwargs: object
    ) -> ActionPlan:
        return ActionPlan(data.agent_id, Wait(), 1.0)

    monkeypatch.setattr(CommandPlanner, "plan", wait)


def routine_config(**kwargs: object) -> SimulationRunnerConfig:
    base = quiet_config(**kwargs)  # type: ignore[arg-type]
    return replace(
        base,
        routine_policy=RoutinePolicySpec(),
        event_driven_cognition=None,
    )


@pytest.mark.asyncio
async def test_routine_checkpoint_round_trip(wait_planner: None) -> None:
    config = routine_config(owners=1, ticks=3)
    async with await SimulationRunner.from_config(config) as runner:
        await runner.run_tick()
        checkpoint = runner.export_runtime_checkpoint()
        assert checkpoint.routine_policy_state is not None
        assert checkpoint.routine_policy_state.policy_id == "routine-policies.v1"
        assert checkpoint.routine_policy_state.boundary_tick == 1
        assert len(checkpoint.routine_policy_state.rows) == 1
        runner.apply_runtime_checkpoint(checkpoint)
        assert runner._routine_states == dict(checkpoint.routine_policy_state.rows)


@pytest.mark.asyncio
async def test_routine_checkpoint_presence_and_identity_are_strict(
    wait_planner: None,
) -> None:
    config = routine_config(owners=1, ticks=3)
    async with await SimulationRunner.from_config(config) as runner:
        await runner.run_tick()
        checkpoint = runner.export_runtime_checkpoint()
        with pytest.raises(ValueError, match="routine_checkpoint_required"):
            runner.apply_runtime_checkpoint(
                replace(checkpoint, routine_policy_state=None)
            )
        sidecar = checkpoint.routine_policy_state
        assert sidecar is not None
        with pytest.raises(ValueError, match="routine_checkpoint_policy_mismatch"):
            runner.apply_runtime_checkpoint(
                replace(
                    checkpoint,
                    routine_policy_state=replace(
                        sidecar, policy_id="routine-policies.v9"
                    ),
                )
            )
        with pytest.raises(ValueError, match="routine_checkpoint_boundary_mismatch"):
            runner.apply_runtime_checkpoint(
                replace(
                    checkpoint,
                    routine_policy_state=replace(sidecar, boundary_tick=99),
                )
            )
        with pytest.raises(ValueError, match="owner mismatch"):
            runner.apply_runtime_checkpoint(
                replace(
                    checkpoint,
                    routine_policy_state=replace(
                        sidecar,
                        rows=(
                            (
                                AgentId("unknown-owner"),
                                sidecar.rows[0][1],
                            ),
                        ),
                    ),
                )
            )


@pytest.mark.asyncio
async def test_absent_sidecar_on_plain_checkpoint_is_rejected(
    wait_planner: None,
) -> None:
    async with await SimulationRunner.from_config(
        routine_config(owners=1, ticks=2)
    ) as runner:
        await runner.run_tick()
        checkpoint = runner.export_runtime_checkpoint()
    plain_config = replace(routine_config(owners=1, ticks=2), routine_policy=None)
    async with await SimulationRunner.from_config(plain_config) as plain:
        with pytest.raises(ValueError, match="routine_checkpoint_unexpected"):
            plain.apply_runtime_checkpoint(checkpoint)


@pytest.mark.asyncio
async def test_fork_digest_includes_routine_history(wait_planner: None) -> None:
    config = routine_config(owners=1, ticks=3)
    async with await SimulationRunner.from_config(config) as runner:
        await runner.initialize_finalized_boundary()
        before = await runner.capture_fork_checkpoint()
        assert before.runner_control.routine_policy_state is not None
        await runner.run_tick()
        after = await runner.capture_fork_checkpoint()
        assert after.runner_control.routine_policy_state is not None
        assert fork_state_digest(after) != fork_state_digest(before)
        assert isinstance(
            before.runner_control.routine_policy_state, RoutinePolicyCheckpoint
        )
