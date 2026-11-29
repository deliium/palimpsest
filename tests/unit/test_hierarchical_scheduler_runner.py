"""Live dispatch tests for the hierarchical scheduler (V4-52)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from agents.cognition.deliberation import CommandPlanner
from agents.cognition.fidelity import CognitiveFidelityLevel
from agents.cognition.models import ActionPlan, CognitiveLoopInput
from agents.cognition.routine_policies import (
    RoutineActionKind,
    RoutineEntry,
    RoutineEvidence,
    RoutineIntent,
    RoutineKey,
    RoutineOwnerState,
)
from simulation.cognitive_lod import CognitiveLodSpec, CognitiveLodTransition
from simulation.event_driven_cognition import EventDrivenCognitionSpec
from simulation.hierarchical_scheduler import (
    HierarchicalSchedulerSpec,
    SchedulerDispatchClass,
    SchedulerReason,
)
from simulation.routine_policy_config import RoutinePolicySpec
from simulation.runner import SimulationRunner
from simulation.runner_models import (
    ReflectionMode,
    RunnerStopPolicy,
    RunnerStopReasonCode,
    SimulationRunnerConfig,
)
from tests.simulation_helpers import alive_body, make_location, make_weather
from tests.unit.test_event_driven_cognition_runner import quiet_config
from world.actions import Wait
from world.identifiers import EntityId
from world.values import Health, Thirst


@pytest.fixture
def waiter(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    calls: list[int] = []

    async def wait(
        _self: CommandPlanner,
        data: CognitiveLoopInput,
        *args: object,
        **kwargs: object,
    ) -> ActionPlan:
        calls.append(data.observation.tick)
        return ActionPlan(data.agent_id, Wait(), 1.0)

    monkeypatch.setattr(CommandPlanner, "plan", wait)
    return calls


def v67_config(
    *,
    owners: int = 1,
    ticks: int = 8,
    idle: int = 64,
    spec: HierarchicalSchedulerSpec | None = None,
    lod: CognitiveLodSpec | None = None,
    routine: bool = True,
    reflection_mode: ReflectionMode | None = None,
) -> SimulationRunnerConfig:
    base = quiet_config(owners=owners, ticks=ticks, idle=idle)
    config = replace(
        base,
        event_driven_cognition=EventDrivenCognitionSpec(max_idle_ticks=idle),
        hierarchical_scheduler=spec or HierarchicalSchedulerSpec(4, 16, 64),
        cognitive_lod=lod,
        routine_policy=RoutinePolicySpec() if routine else None,
    )
    if reflection_mode is None or reflection_mode is ReflectionMode.DISABLED:
        return config
    agents = tuple(
        replace(
            agent,
            cognition=replace(agent.cognition, reflection_mode=reflection_mode),
        )
        for agent in config.agents
    )
    return replace(config, schema_version="runner-config-v6", agents=agents)


def adjacent_config(
    *,
    ticks: int = 6,
    idle: int = 64,
) -> SimulationRunnerConfig:
    base = v67_config(owners=1, ticks=ticks, idle=idle)
    start, destination = EntityId("loc-1"), EntityId("loc-2")
    body = alive_body("body-1", location_id=start.value, inventory=())
    return replace(
        base,
        agents=(replace(base.agents[0], entity_id=body.entity_id),),
        scenario=replace(
            base.scenario,
            bodies=(body,),
            locations=(
                make_location(start.value, adjacent=(destination,), shelter_factor=1.0),
                make_location(destination.value, adjacent=(start,), shelter_factor=1.0),
            ),
            weather=(make_weather(start.value), make_weather(destination.value)),
        ),
    )


def inject_evidence(runner: SimulationRunner) -> None:
    owner = runner.runtimes[0].agent_id
    state = runner._routine_states.get(owner)
    assert state is not None and state.previous_context is not None
    context = state.previous_context
    entry = RoutineEntry(
        RoutineKey(
            RoutineActionKind.MOVE,
            EntityId("loc-1"),
            "loc-2",
        ),
        tuple(
            RoutineEvidence(tick, context, None, RoutineIntent("move", "move"))
            for tick in (0, 1, 2)
        ),
    )
    runner._routine_states[owner] = RoutineOwnerState(
        owner,
        (entry,),
        previous_tick=2,
        previous_context=context,
    )


def decisions(runner: SimulationRunner) -> list[object]:
    return [
        receipt.scheduler_decision
        for receipt in runner._attempt_receipts
        if receipt.scheduler_decision is not None
    ]


@pytest.mark.asyncio
async def test_quiet_multi_agent_run_commits_every_tick_and_records_lanes(
    waiter: list[int],
) -> None:
    config = v67_config(owners=2, ticks=64, idle=64)
    async with await SimulationRunner.from_config(config) as runner:
        for _ in range(64):
            receipt = await runner.run_tick()
            assert receipt.scheduler_decision is not None
        assert runner.ticks_committed == 64
        assert runner.engine.tick.value == 64
        assert [body.thirst.value for body in runner.engine.detached_bodies()] == [
            64,
            64,
        ]
        recorded = decisions(runner)
        assert [decision.tick for decision in recorded] == list(range(64))  # type: ignore[attr-defined]
        for decision in recorded:
            assert len(decision.owners) == 2  # type: ignore[attr-defined]
        assert [
            row.dispatch
            for row in recorded[1].owners  # type: ignore[attr-defined]
        ] == [SchedulerDispatchClass.IDLE, SchedulerDispatchClass.IDLE]
        assert [
            row.dispatch
            for row in recorded[3].owners  # type: ignore[attr-defined]
        ] == [SchedulerDispatchClass.ORDINARY, SchedulerDispatchClass.ORDINARY]
        assert all(
            SchedulerReason.ROUTINE_DUE in row.reasons
            for row in recorded[63].owners  # type: ignore[attr-defined]
        )
        assert recorded[63].analytics_due  # type: ignore[attr-defined]
        assert not recorded[62].analytics_due  # type: ignore[attr-defined]
        assert any(
            row.dispatch is SchedulerDispatchClass.IDLE
            for decision in recorded
            for row in decision.owners  # type: ignore[attr-defined]
        )


@pytest.mark.asyncio
async def test_idle_backstop_collision_uses_one_ordinary_dispatch(
    waiter: list[int],
) -> None:
    config = v67_config(owners=1, ticks=8, idle=2)
    async with await SimulationRunner.from_config(config) as runner:
        receipts = [await runner.run_tick() for _ in range(8)]
    recorded = [receipt.scheduler_decision for receipt in receipts]
    assert all(decision is not None for decision in recorded)
    assert [
        [reason.value for reason in recorded[2].owners[0].reasons]  # type: ignore[union-attr]
    ] == [["max_idle"]]
    assert [
        [reason.value for reason in recorded[3].owners[0].reasons]  # type: ignore[union-attr]
    ] == [["routine_due"]]
    assert [
        [reason.value for reason in recorded[7].owners[0].reasons]  # type: ignore[union-attr]
    ] == [["max_idle", "routine_due"]]
    assert len(recorded[7].owners) == 1  # type: ignore[union-attr]
    assert recorded[7].owners[0].dispatch is SchedulerDispatchClass.ORDINARY  # type: ignore[union-attr]
    assert receipts[7].submission_count == 1


@pytest.mark.asyncio
async def test_routine_shortcut_hit_then_ordinary_learning(
    waiter: list[int],
) -> None:
    config = adjacent_config()
    async with await SimulationRunner.from_config(config) as runner:
        await runner.run_tick()
        await runner.run_tick()
        await runner.run_tick()
        inject_evidence(runner)
        shortcut = await runner.run_tick()
        ordinary = await runner.run_tick()

    shortcut_decision = shortcut.scheduler_decision
    assert shortcut_decision is not None
    row = shortcut_decision.owners[0]
    assert row.dispatch is SchedulerDispatchClass.ROUTINE_SHORTCUT
    assert row.reasons == (SchedulerReason.ROUTINE_DUE,)
    assert row.reflection_allowed is False
    assert 3 not in waiter
    assert shortcut.submission_count == 1

    ordinary_decision = ordinary.scheduler_decision
    assert ordinary_decision is not None
    assert ordinary_decision.owners[0].dispatch is SchedulerDispatchClass.ORDINARY
    assert SchedulerReason.IMPORTANT_OBSERVATION in ordinary_decision.owners[0].reasons
    assert 4 in waiter


@pytest.mark.asyncio
async def test_reflection_needs_calendar_native_mode_and_lod(
    waiter: list[int],
) -> None:
    disabled = v67_config(owners=1, ticks=32, reflection_mode=ReflectionMode.DISABLED)
    async with await SimulationRunner.from_config(disabled) as runner:
        for _ in range(32):
            await runner.run_tick()
        disabled_decisions = decisions(runner)
        assert not any(
            decision.owners[0].reflection_allowed  # type: ignore[attr-defined]
            for decision in disabled_decisions
        )
        assert runner.export_reflection_audits() == ()

    deterministic = v67_config(
        owners=1, ticks=32, reflection_mode=ReflectionMode.DETERMINISTIC
    )
    async with await SimulationRunner.from_config(deterministic) as runner:
        for _ in range(32):
            await runner.run_tick()
        recorded = decisions(runner)
        assert not recorded[3].owners[0].reflection_allowed  # type: ignore[attr-defined]
        assert recorded[15].owners[0].reflection_allowed  # type: ignore[attr-defined]
        assert SchedulerReason.SCHEDULED_REFLECTION in recorded[15].owners[0].reasons  # type: ignore[attr-defined]
        assert recorded[31].owners[0].reflection_allowed  # type: ignore[attr-defined]
        assert runner.export_reflection_audits()

    medium = CognitiveLodSpec(
        default_schedule=(CognitiveLodTransition(0, CognitiveFidelityLevel.MEDIUM),)
    )
    misaligned = v67_config(
        owners=1,
        ticks=32,
        lod=medium,
        reflection_mode=ReflectionMode.DETERMINISTIC,
    )
    async with await SimulationRunner.from_config(misaligned) as runner:
        for _ in range(32):
            await runner.run_tick()
        recorded = decisions(runner)
        assert not recorded[15].owners[0].reflection_allowed  # type: ignore[attr-defined]
        assert not recorded[31].owners[0].reflection_allowed  # type: ignore[attr-defined]
        assert runner.export_reflection_audits() == ()

    aligned = v67_config(
        owners=1,
        ticks=16,
        lod=medium,
        reflection_mode=ReflectionMode.DETERMINISTIC,
        spec=HierarchicalSchedulerSpec(4, 15, 64),
    )
    async with await SimulationRunner.from_config(aligned) as runner:
        for _ in range(16):
            await runner.run_tick()
        recorded = decisions(runner)
        assert not recorded[3].owners[0].reflection_allowed  # type: ignore[attr-defined]
        assert recorded[14].owners[0].reflection_allowed  # type: ignore[attr-defined]
        assert SchedulerReason.SCHEDULED_REFLECTION in recorded[14].owners[0].reasons  # type: ignore[attr-defined]
        assert runner.export_reflection_audits()

    low = CognitiveLodSpec(
        default_schedule=(CognitiveLodTransition(0, CognitiveFidelityLevel.LOW),)
    )
    suppressed = v67_config(
        owners=1,
        ticks=16,
        lod=low,
        reflection_mode=ReflectionMode.DETERMINISTIC,
    )
    async with await SimulationRunner.from_config(suppressed) as runner:
        for _ in range(16):
            await runner.run_tick()
        recorded = decisions(runner)
        assert not recorded[15].owners[0].reflection_allowed  # type: ignore[attr-defined]
        assert runner.export_reflection_audits() == ()


@pytest.mark.asyncio
async def test_terminal_owner_is_removed_before_screening(
    waiter: list[int],
) -> None:
    base = v67_config(owners=1, ticks=5, idle=64)
    body = replace(base.scenario.bodies[0], health=Health(5), thirst=Thirst(100))
    config = replace(
        base,
        scenario=replace(base.scenario, bodies=(body,)),
        stop_policy=RunnerStopPolicy(max_ticks=5, stop_on_all_agents_terminal=True),
    )
    async with await SimulationRunner.from_config(config) as runner:
        first = await runner.run_tick()
        terminal = await runner.run_tick()
    assert first.scheduler_decision is not None
    assert first.scheduler_decision.owners
    assert terminal.stop_reason is RunnerStopReasonCode.ALL_AGENTS_TERMINAL
    assert terminal.scheduler_decision is not None
    assert terminal.scheduler_decision.owners == ()
