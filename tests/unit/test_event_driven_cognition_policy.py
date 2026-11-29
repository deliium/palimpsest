from dataclasses import replace

import pytest

from agents.cognition.fidelity import CognitiveFidelityDirective, CognitiveFidelityLevel
from agents.cognition.reflection import (
    ReflectionCursor,
    default_reflection_policy,
    scheduled_reflection_due,
)
from agents.models import AgentId, GoalId, GoalStatus
from simulation.event_driven_cognition import (
    EventDrivenCognitionSpec,
    WakeReason,
    plan_owner_wake,
)
from tests.simulation_helpers import alive_body
from world.environment import HazardKind
from world.identifiers import EntityId, EventId, WorldId, WorldRevision
from world.observations import (
    Observation,
    ObservationAudienceRole,
    ObservationProvenance,
    ObservationSourceKind,
    ObservedOccurrence,
    ObservedResource,
    observed_self_from_body,
)
from world.values import DayPhase, Health, ResourceKind, Thirst, WeatherCondition


def _observation() -> Observation:
    body = observed_self_from_body(alive_body())
    return Observation(
        WorldId("world"),
        body.entity_id,
        WorldRevision(0),
        self_body=body,
        hazard_kinds=(),
        weather_condition=WeatherCondition.CLEAR,
    )


def _occurrence(
    tick: int, kind: str, role: ObservationAudienceRole
) -> ObservedOccurrence:
    return ObservedOccurrence(
        ObservationProvenance(
            ObservationSourceKind.OCCURRENCE, tick, EventId(f"e-{kind}")
        ),
        kind,
        role,
        success=False if kind == "attack" else None,
    )


def test_coalesces_current_observation_reasons_in_order() -> None:
    spec = EventDrivenCognitionSpec(max_idle_ticks=1)
    start = _observation()
    reasons, state = plan_owner_wake(spec, start, (), None)
    assert reasons == (WakeReason.FIRST_OBSERVATION,)
    assert start.self_body is not None
    updated = replace(
        start,
        tick=1,
        self_body=replace(
            start.self_body,
            health=Health(35),
            thirst=Thirst(75),
            symptom_cue="unwell",
        ),
        occurrences=(
            _occurrence(0, "give", ObservationAudienceRole.TARGET),
            _occurrence(0, "attack", ObservationAudienceRole.WITNESS),
        ),
        hazard_kinds=(next(iter(HazardKind)),),
    )
    reasons, candidate = plan_owner_wake(
        spec, updated, ((GoalId("g"), GoalStatus.COMPLETED),), 2, state
    )
    assert reasons == tuple(WakeReason)[1:-1]
    assert state.last_invocation_tick == 0
    assert candidate.last_scheduled_reflection_probe_tick == 1
    assert candidate.last_invocation_tick == 1


def test_quiet_ticks_ignore_churn_and_pace_reflection_probes() -> None:
    spec = EventDrivenCognitionSpec(max_idle_ticks=4)
    start = _observation()
    _, state = plan_owner_wake(spec, start, (), 3)
    quiet = replace(
        start,
        tick=2,
        revision=WorldRevision(10),
        day_phase=DayPhase.NIGHT,
        occurrences=(
            _occurrence(0, "attack", ObservationAudienceRole.TARGET),
            _occurrence(1, "give", ObservationAudienceRole.BYSTANDER),
        ),
    )
    reasons, cursor = plan_owner_wake(spec, quiet, (), 3, state)
    assert reasons == ()
    assert cursor.last_invocation_tick == 0
    reasons, cursor = plan_owner_wake(spec, replace(start, tick=3), (), 3, cursor)
    assert reasons == (WakeReason.SCHEDULED_REFLECTION,)
    reasons, _ = plan_owner_wake(spec, replace(start, tick=7), (), None, cursor)
    assert reasons == (WakeReason.MAX_IDLE,)


def test_unknown_self_does_not_create_false_body_transitions() -> None:
    start = _observation()
    spec = EventDrivenCognitionSpec()
    reasons, state = plan_owner_wake(spec, replace(start, self_body=None), (), None)
    assert reasons == (WakeReason.FIRST_OBSERVATION, WakeReason.SELF_UNAVAILABLE)
    assert start.self_body is not None
    present = replace(
        start,
        tick=1,
        self_body=replace(
            start.self_body,
            location_id=EntityId("other"),
            health=Health(80),
        ),
    )
    assert plan_owner_wake(spec, present, (), None, state)[0] == ()
    assert present.self_body is not None
    present = replace(present, self_body=replace(present.self_body, thirst=Thirst(75)))
    for tick in (1, 2):
        reasons, state = plan_owner_wake(
            spec, replace(present, tick=tick), (), None, state
        )
        assert reasons == (WakeReason.URGENT_DRIVE,)


def test_goal_order_and_positive_resource_amount_do_not_create_changes() -> None:
    start = _observation()
    water = ObservedResource(EntityId("water"), "Water", ResourceKind.WATER, 2.0, "l")
    food = ObservedResource(EntityId("food"), "Food", ResourceKind.FOOD, 1.0, "portion")
    goals = ((GoalId("z"), GoalStatus.ACTIVE), (GoalId("a"), GoalStatus.ACTIVE))
    spec = EventDrivenCognitionSpec()
    _, state = plan_owner_wake(
        spec,
        replace(start, resources=(food, water)),
        goals,
        None,
    )
    changed_quantity = replace(
        start,
        tick=1,
        resources=(replace(water, entity_id=EntityId("a-water"), quantity=4.0), food),
    )
    reasons, state = plan_owner_wake(
        spec,
        changed_quantity,
        tuple(reversed(goals)),
        None,
        state,
    )
    assert reasons == ()
    assert state.goals == tuple(reversed(goals))
    depleted = replace(start, tick=2, resources=(food, replace(water, quantity=0.0)))
    reasons, _ = plan_owner_wake(spec, depleted, goals[:1], None, state)
    assert reasons == (WakeReason.GOAL_TRANSITION, WakeReason.ENVIRONMENTAL_CHANGE)


async def test_scheduled_reflection_uses_budget_floor_before_any_invocation() -> None:
    from simulation.runner import SimulationRunner
    from simulation.runner_models import (
        CognitiveBudgetLimits,
        CognitiveBudgetMode,
        ReflectionMode,
    )
    from tests.unit.test_simulation_runner_e2e import _config

    base = _config()
    owner = base.agents[0]
    config = replace(
        base,
        schema_version="runner-config-v22",
        agents=(
            replace(
                owner,
                cognition=replace(
                    owner.cognition,
                    reflection_mode=ReflectionMode.DETERMINISTIC,
                    cognitive_budget_mode=CognitiveBudgetMode.ENFORCED,
                    cognitive_budget_limits=CognitiveBudgetLimits(
                        max_llm_calls_per_tick=0,
                        max_tokens_per_tick=0,
                        max_imagination_branches=2,
                        max_planning_depth=1,
                        max_recalled_memories=4,
                        max_tom_targets=2,
                        reflection_interval_ticks=12,
                        timeout_seconds=1.0,
                    ),
                ),
            ),
        ),
    )
    async with await SimulationRunner.from_config(config) as runner:
        runtime = runner.runtimes[0]
        assert runtime.scheduled_reflection_interval_if_due(10, None) is None
        assert runtime.scheduled_reflection_interval_if_due(11, None) == 12


@pytest.mark.parametrize(
    ("level", "expanded", "allows"),
    [
        (CognitiveFidelityLevel.HIGH, True, True),
        (CognitiveFidelityLevel.MEDIUM, True, True),
        (CognitiveFidelityLevel.MEDIUM, False, False),
        (CognitiveFidelityLevel.LOW, True, False),
    ],
)
async def test_native_due_query_respects_elapsed_gap_and_fidelity(
    level: CognitiveFidelityLevel, expanded: bool, allows: bool
) -> None:
    from agents.cognition.configuration import CognitionReflectionMode
    from simulation.runner import SimulationRunner
    from simulation.runner_models import ReflectionMode
    from tests.unit.test_simulation_runner_e2e import _config

    policy = replace(default_reflection_policy(), interval_ticks=2, min_gap_ticks=4)
    cursor = ReflectionCursor(AgentId("agent-1"), last_reflection_tick=4)
    assert not scheduled_reflection_due(2, None, policy)
    assert scheduled_reflection_due(3, None, policy)
    assert not scheduled_reflection_due(7, cursor, policy)
    assert scheduled_reflection_due(8, cursor, policy)
    base = _config()
    owner = base.agents[0]
    async with await SimulationRunner.from_config(base) as runner:
        loop = runner.runtimes[0]._loop
        directive = CognitiveFidelityDirective(level, expanded)
        assert (
            loop.scheduled_reflection_interval_if_due(
                tick=8, reflection_cursor=cursor, fidelity_directive=directive
            )
            is None
        )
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
    async with await SimulationRunner.from_config(config) as runner:
        loop = runner.runtimes[0]._loop
        assert loop._reflection_mode is CognitionReflectionMode.DETERMINISTIC
        loop._reflection_policy = policy
        assert loop.scheduled_reflection_interval_if_due(
            tick=8, reflection_cursor=cursor, fidelity_directive=directive
        ) == (2 if allows else None)
