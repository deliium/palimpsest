import functools
from typing import Any

import pytest

from agents.cognition.fidelity import CognitiveFidelityDirective, CognitiveFidelityLevel
from agents.cognition.loop import CognitiveLoop
from agents.cognition.models import (
    ActionPlan,
    CognitiveLoopInput,
    InternalAgentState,
    MotivationEvaluation,
    PossibleFutures,
    SelectedIntention,
)
from agents.cognition.routine_policies import (
    RoutineActionKind,
    RoutineDirective,
    RoutineEntry,
    RoutineEvidence,
    RoutineIntent,
    RoutineKey,
    RoutineOwnerState,
    build_routine_context,
)
from agents.cognition.trace import (
    CognitionTraceStageKind,
    CognitionTraceStageStatus,
    project_cognition_trace_stages,
)
from agents.models import AgentId
from tests.simulation_helpers import alive_body
from tests.typecheck.cognitive_loop import (
    ScriptedFutureImagination,
    ScriptedIntentionSelector,
    ScriptedMotivationEvaluator,
    ScriptedPlanner,
)
from tests.unit.test_cognitive_loop import _loop
from world.actions import Move, Wait
from world.environment import HazardKind
from world.identifiers import EntityId, WorldId, WorldRevision
from world.observations import (
    Observation,
    VisibleExit,
    observed_self_from_body,
)

OWNER = AgentId("agent-1")
REALM = EntityId("loc-1")
FIELD = EntityId("loc-2")


def _observation(
    tick: int = 5,
    *,
    hazards: tuple[HazardKind, ...] = (),
) -> Observation:
    body = observed_self_from_body(alive_body(location_id=REALM.value))
    return Observation(
        WorldId("world-1"),
        EntityId("body-1"),
        WorldRevision(0),
        tick=tick,
        self_body=body,
        exits=(VisibleExit(FIELD, "Field"),),
        hazard_kinds=hazards,
    )


def _state(observation: Observation, *, focus: str | None = None) -> RoutineOwnerState:
    context = build_routine_context(observation)
    assert context is not None
    key = RoutineKey(RoutineActionKind.MOVE, REALM, FIELD.value)
    entry = RoutineEntry(
        key,
        tuple(
            RoutineEvidence(tick, context, focus, RoutineIntent("move", "move"))
            for tick in (1, 2, 3)
        ),
    )
    return RoutineOwnerState(OWNER, (entry,), previous_tick=4, previous_context=context)


def _input(
    observation: Observation,
    state: RoutineOwnerState,
    *,
    fidelity: CognitiveFidelityDirective | None = None,
    reflection_due: bool = False,
) -> CognitiveLoopInput:
    return CognitiveLoopInput(
        agent_id=OWNER,
        observation=observation,
        internal_state=InternalAgentState(owner_id=OWNER),
        fidelity_directive=fidelity,
        routine_directive=RoutineDirective(
            state,
            reflection_due=reflection_due,
        ),
    )


class _CountingLoop:
    def __init__(self, command: Any = None) -> None:
        self.calls: list[str] = []
        self._command = command

    def loop(self) -> CognitiveLoop:
        calls = self.calls
        command = self._command

        class Futures:
            @functools.wraps(ScriptedFutureImagination.imagine)
            async def imagine(self, *args: Any, **kwargs: Any) -> PossibleFutures:
                calls.append("futures")
                return await ScriptedFutureImagination().imagine(*args, **kwargs)

        class Motivation:
            @functools.wraps(ScriptedMotivationEvaluator.evaluate)
            async def evaluate(self, *args: Any, **kwargs: Any) -> MotivationEvaluation:
                calls.append("motivation")
                return await ScriptedMotivationEvaluator().evaluate(*args, **kwargs)

        class Intention:
            @functools.wraps(ScriptedIntentionSelector.select)
            async def select(self, *args: Any, **kwargs: Any) -> SelectedIntention:
                calls.append("intention")
                return await ScriptedIntentionSelector().select(*args, **kwargs)

        class Planner:
            @functools.wraps(ScriptedPlanner.plan)
            async def plan(self, *args: Any, **kwargs: Any) -> ActionPlan:
                calls.append("planner")
                if command is None:
                    return await ScriptedPlanner().plan(*args, **kwargs)
                loop_input = args[0]
                return ActionPlan(
                    owner_id=loop_input.agent_id, command=command, confidence=1.0
                )

        return _loop(
            futures=Futures(),
            motivation=Motivation(),
            intention=Intention(),
            planner=Planner(),
        )


@pytest.mark.asyncio
async def test_routine_hit_bypasses_four_stages_and_keeps_trace_honest() -> None:
    observation = _observation()
    counting = _CountingLoop()
    loop = counting.loop()
    proposal = await loop.prepare(
        _input(observation, _state(observation)), invocation_id="inv-1"
    )
    assert proposal.routine_policy is True
    assert proposal.routine_attempt is not None
    assert proposal.routine_attempt.routine is True
    assert proposal.proposed_command == Move(FIELD)
    assert proposal.futures.futures == ()
    assert proposal.motivation.scores == ()
    assert proposal.intention.confidence == 0.0
    assert proposal.plan.confidence == 0.0
    assert counting.calls == []
    result = await loop.complete(proposal, effective_command=Move(FIELD))
    assert result.command == Move(FIELD)
    assert result.routine_policy is True
    stages = {
        stage.stage_kind: stage
        for stage in project_cognition_trace_stages(loop_result=result)
    }
    for kind in (
        CognitionTraceStageKind.IMAGINED_FUTURES,
        CognitionTraceStageKind.SELECTED_INTENTION,
        CognitionTraceStageKind.PLANNED_ACTION,
    ):
        assert stages[kind].status is CognitionTraceStageStatus.UNAVAILABLE
        assert stages[kind].reason_code == "routine_policy"
    assert (
        stages[CognitionTraceStageKind.OBSERVATION].status
        is not CognitionTraceStageStatus.UNAVAILABLE
    )


@pytest.mark.asyncio
async def test_routine_shortcut_applies_at_every_fidelity() -> None:
    observation = _observation()
    for level in CognitiveFidelityLevel:
        counting = _CountingLoop()
        loop = counting.loop()
        proposal = await loop.prepare(
            _input(
                observation,
                _state(observation),
                fidelity=CognitiveFidelityDirective(
                    level=level, expanded_pass_due=False
                ),
            ),
            invocation_id=f"inv-{level.value}",
        )
        assert proposal.routine_policy is True, level
        assert counting.calls == [], level


@pytest.mark.asyncio
async def test_disruption_veto_runs_the_rich_path_exactly_once() -> None:
    observation = _observation(hazards=(next(iter(HazardKind)),))
    counting = _CountingLoop()
    loop = counting.loop()
    proposal = await loop.prepare(
        _input(observation, _state(observation)), invocation_id="inv-2"
    )
    assert proposal.routine_policy is False
    assert counting.calls == ["futures", "motivation", "intention", "planner"]


@pytest.mark.asyncio
async def test_due_reflection_runs_the_rich_path() -> None:
    observation = _observation()
    counting = _CountingLoop()
    loop = counting.loop()
    proposal = await loop.prepare(
        _input(observation, _state(observation), reflection_due=True),
        invocation_id="inv-3",
    )
    assert proposal.routine_policy is False
    assert counting.calls == ["futures", "motivation", "intention", "planner"]


@pytest.mark.asyncio
async def test_native_planner_still_records_attempt_evidence() -> None:
    observation = _observation()
    state = RoutineOwnerState(OWNER)
    counting = _CountingLoop(command=Move(FIELD))
    loop = counting.loop()
    proposal = await loop.prepare(_input(observation, state), invocation_id="inv-4")
    assert proposal.routine_policy is False
    assert proposal.routine_attempt is not None
    assert proposal.routine_attempt.routine is False
    assert proposal.routine_attempt.key.selector == FIELD.value
    assert proposal.routine_attempt.tick == observation.tick
    assert counting.calls == ["futures", "motivation", "intention", "planner"]


@pytest.mark.asyncio
async def test_override_command_keeps_shortcut_provenance() -> None:
    observation = _observation()
    counting = _CountingLoop()
    loop = counting.loop()
    proposal = await loop.prepare(
        _input(observation, _state(observation)), invocation_id="inv-5"
    )
    result = await loop.complete(proposal, effective_command=Wait())
    assert result.command == Wait()
    assert result.routine_policy is True
    assert result.routine_attempt is not None
    assert result.routine_attempt.command == Move(FIELD)


@pytest.mark.asyncio
async def test_no_directive_keeps_the_native_pipeline() -> None:
    observation = _observation()
    counting = _CountingLoop()
    loop = counting.loop()
    loop_input = CognitiveLoopInput(
        agent_id=OWNER,
        observation=observation,
        internal_state=InternalAgentState(owner_id=OWNER),
    )
    proposal = await loop.prepare(loop_input, invocation_id="inv-6")
    assert proposal.routine_policy is False
    assert proposal.routine_attempt is None
    assert counting.calls == ["futures", "motivation", "intention", "planner"]


def test_directive_owner_must_match() -> None:
    observation = _observation()
    state = _state(observation)
    with pytest.raises(ValueError):
        CognitiveLoopInput(
            agent_id=AgentId("other"),
            observation=observation,
            internal_state=InternalAgentState(owner_id=AgentId("other")),
            routine_directive=RoutineDirective(state),
        )
