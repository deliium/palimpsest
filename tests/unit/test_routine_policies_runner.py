from dataclasses import replace

import pytest

from agents.cognition.deliberation import CommandPlanner
from agents.cognition.models import ActionPlan, CognitiveLoopInput
from agents.cognition.routine_policies import (
    RoutineActionKind,
    RoutineEntry,
    RoutineEvidence,
    RoutineIntent,
    RoutineKey,
    RoutineOwnerState,
    attempt_for_command,
)
from agents.models import AgentId
from simulation.clock import Tick
from simulation.lifecycle import (
    ActionResolution,
    ActionResolutionReason,
    ActionResolutionStatus,
    TickResult,
)
from simulation.routine_policy_config import RoutinePolicySpec
from simulation.runner import (
    RunnerConstructionError,
    SimulationRunner,
    _EventDrivenAttempt,
    routine_policy_eligible,
)
from simulation.runner_models import SimulationRunnerConfig
from tests.simulation_helpers import alive_body
from tests.unit.test_event_driven_cognition_runner import quiet_config
from tests.unit.test_simulation_runner_e2e import _config
from world.actions import Move, Wait
from world.identifiers import EntityId, RequestId, WorldId, WorldRevision
from world.observations import Observation, VisibleExit, observed_self_from_body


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


def _observation(tick: int) -> Observation:
    body = observed_self_from_body(alive_body(location_id="loc-1", inventory=()))
    return Observation(
        WorldId("world-1"),
        EntityId("body-1"),
        WorldRevision(0),
        tick=tick,
        self_body=body,
        exits=(VisibleExit(EntityId("loc-2"), "Field"),),
        hazard_kinds=(),
    )


def _state_with_evidence() -> RoutineOwnerState:
    observation = _observation(0)
    from agents.cognition.routine_policies import build_routine_context

    context = build_routine_context(observation)
    assert context is not None
    key = RoutineKey(RoutineActionKind.MOVE, EntityId("loc-1"), "loc-2")
    entry = RoutineEntry(
        key,
        tuple(
            RoutineEvidence(tick, context, None, RoutineIntent("move", "move"))
            for tick in (0, 1, 2)
        ),
    )
    return RoutineOwnerState(AgentId("agent-1"), (entry,))


def test_routine_eligibility_audits_base_and_modes() -> None:
    base = _config()
    assert not routine_policy_eligible(base)
    with_routine = replace(base, routine_policy=RoutinePolicySpec())
    assert routine_policy_eligible(with_routine)
    from simulation.runner_models import V2CapabilityFlags

    assert not routine_policy_eligible(
        replace(
            with_routine,
            capability_flags=V2CapabilityFlags(extended_self_model=True),
        )
    )
    assert not routine_policy_eligible(
        replace(
            with_routine,
            agents=(
                replace(
                    with_routine.agents[0],
                    cognition=replace(
                        with_routine.agents[0].cognition,
                        practice_rate=0.5,
                    ),
                ),
            ),
        )
    )


@pytest.mark.asyncio
async def test_routine_only_runner_finalizes_ticks_and_keeps_state(
    wait_planner: None,
) -> None:
    config = routine_config(owners=1, ticks=3)
    async with await SimulationRunner.from_config(config) as runner:
        for _ in range(3):
            receipt = await runner.run_tick()
            assert receipt.status.value == "finalized"
        assert runner._routine_states
        state = runner._routine_states[runner.runtimes[0].agent_id]
        assert state.previous_tick == 2
        assert state.consecutive_routine_invocations == 0


@pytest.mark.asyncio
async def test_routine_arbiter_fails_closed() -> None:
    config = routine_config(owners=1, ticks=2)
    async with await SimulationRunner.from_config(config) as runner:
        with pytest.raises(
            RunnerConstructionError, match="routine_arbiter_unsupported"
        ):
            runner.set_intervention_arbiter(object())


def test_complete_routine_attempts_matches_ordinal_and_command() -> None:
    runner = object.__new__(SimulationRunner)
    owner = AgentId("agent-1")
    observation = _observation(0)
    attempt = attempt_for_command(
        _state_with_evidence(),
        observation,
        Move(EntityId("loc-2")),
        intent=RoutineIntent("move", "move"),
        routine=True,
    )
    assert attempt is not None
    staged = _EventDrivenAttempt(
        0,
        0,
        {},
        [],
        [],
        [],
        routine_states={owner: _state_with_evidence()},
        routine_attempts={owner: (1, attempt)},
        routine_flags={owner: True},
    )
    wrong_owner = ActionResolution(
        1,
        AgentId("agent-2"),
        Move(EntityId("loc-2")),
        ActionResolutionStatus.APPLIED,
        reason=ActionResolutionReason.OCCURRENCE,
        tick=Tick(0),
        base_revision=WorldRevision(0),
        resulting_revision=WorldRevision(1),
        request_id=RequestId("req-1"),
    )
    result = TickResult(
        Tick(0),
        Tick(1),
        WorldRevision(0),
        WorldRevision(1),
        (wrong_owner,),
        (),
    )
    runner._complete_routine_attempts(staged, result)
    updated_attempt = staged.routine_states[owner].attempt
    assert updated_attempt is not None
    assert updated_attempt.applied is False
    assert staged.routine_states[owner].consecutive_routine_invocations == 1
