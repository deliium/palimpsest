import asyncio
from dataclasses import replace

import pytest

from agents.cognition.deliberation import CommandPlanner
from agents.cognition.models import ActionPlan, CognitiveLoopInput
from agents.models import (
    AgentId,
    Goal,
    GoalId,
    GoalOutcome,
    GoalOutcomeKind,
    GoalStatus,
)
from simulation.agent_runtime import (
    AgentRuntime,
    AgentStepResult,
    PendingRuntimeFinalization,
)
from simulation.cognition_trace import InMemoryCognitionTraceRepository
from simulation.event_driven_cognition import EventDrivenCognitionSpec
from simulation.memory_finalization import InMemoryPendingFinalizationRepository
from simulation.models import RunId
from simulation.persistence import (
    PendingFinalizationRecord,
    TickAppendRequest,
    TickCommit,
)
from simulation.run_control import RunnerCrashInjected, RunnerCrashPoint
from simulation.runner import (
    RunnerConstructionError,
    RunnerConstructionErrorCode,
    RunnerDependencyFactories,
    SimulationRunner,
)
from simulation.runner_models import (
    CognitionTraceSpec,
    ExperimentalObservationSink,
    GoalTransitionReceipt,
    ObservationDelivery,
    ObservationDeliveryAck,
    RunnerAttemptStatus,
    RunnerPersistenceSpec,
    RunnerStopPolicy,
    RunnerStopReasonCode,
    SimulationRunnerConfig,
    V3CapabilityFlags,
)
from tests.simulation_helpers import alive_body, make_location, make_weather
from tests.typecheck.persistence_contracts import _MemoryRunRepository
from tests.unit.test_persistent_simulation_service import _FakeJournal
from tests.unit.test_simulation_runner_e2e import _config
from world.actions import Move, Wait
from world.events import JourneyArrived
from world.identifiers import EntityId
from world.models import default_physical_rules
from world.regions import (
    CognitionMode,
    LocationRegion,
    RegionDefinition,
    RegionsMigrationSpec,
    RouteSpec,
)
from world.values import Health, Hunger, Thirst


def quiet_config(
    *, owners: int = 1, ticks: int = 5, idle: int = 3
) -> SimulationRunnerConfig:
    base = _config()
    bodies = tuple(alive_body(f"body-{index}") for index in range(1, owners + 1))
    agents = []
    for index, body in enumerate(bodies, start=1):
        agent_id = AgentId(f"agent-{index}")
        agents.append(
            replace(
                base.agents[0],
                agent_id=agent_id,
                entity_id=body.entity_id,
                cognition=replace(base.agents[0].cognition, agent_id=agent_id),
            )
        )
    return replace(
        base,
        agents=tuple(agents),
        scenario=replace(
            base.scenario,
            bodies=bodies,
            locations=(make_location(base_temperature=37.0, shelter_factor=1.0),),
            physical_rules=replace(
                default_physical_rules(),
                weather_period_ticks=64,
                metabolism_hunger=1,
                metabolism_thirst=1,
                metabolism_fatigue=1,
            ),
        ),
        stop_policy=RunnerStopPolicy(max_ticks=ticks),
        event_driven_cognition=EventDrivenCognitionSpec(max_idle_ticks=idle),
    )


@pytest.fixture
def wait_planner(monkeypatch: pytest.MonkeyPatch) -> None:
    async def wait(
        _self: CommandPlanner, data: CognitiveLoopInput, *args: object, **kwargs: object
    ) -> ActionPlan:
        return ActionPlan(data.agent_id, Wait(), 1.0)

    monkeypatch.setattr(CommandPlanner, "plan", wait)


async def test_idle_keeps_owner_runtime_and_updates_physiology(
    wait_planner: None,
) -> None:
    trace = InMemoryCognitionTraceRepository()
    config = replace(quiet_config(), cognition_trace=CognitionTraceSpec(enabled=True))
    async with await SimulationRunner.from_config(
        config, factories=RunnerDependencyFactories(cognition_trace_repository=trace)
    ) as runner:
        owner = runner.runtimes[0]
        with pytest.raises(
            RunnerConstructionError, match="event_driven_arbiter_unsupported"
        ):
            runner.set_intervention_arbiter(object())
        assert (await runner.run_tick()).submission_count == 1
        state = owner.export_runtime_checkpoint()
        for _ in range(2):
            receipt = await runner.run_tick()
            assert receipt.status is RunnerAttemptStatus.FINALIZED
            assert receipt.finalized_count == receipt.submission_count == 0
            assert owner.export_runtime_checkpoint() == state
        assert runner.runtimes[0] is owner
        assert runner.engine.detached_bodies()[0].thirst.value == 3
        assert (await runner.run_tick()).submission_count == 1
        state = runner.export_runtime_checkpoint().runtime_states[0].internal_state
        assert state.invocation_count == 2
        invocations = (await trace.list_invocations(run_id=runner.run_id)).items
        assert [row.tick for row in invocations] == [0, 3]
        assert all(row.agent_id == owner.agent_id for row in invocations)
        assert invocations[0].invocation_id != invocations[1].invocation_id


async def test_empty_tick_advances_journey_and_objective_goal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base = quiet_config()
    start, destination = EntityId("loc-1"), EntityId("loc-2")
    owner = base.agents[0]
    goal = Goal(
        GoalId("arrive"),
        owner.agent_id,
        "Reach the destination",
        0.5,
        GoalStatus.ACTIVE,
        GoalOutcome(kind=GoalOutcomeKind.REACH_PLACE, place_id=destination.value),
    )
    config = replace(
        base,
        schema_version="runner-config-v44",
        v3_capability_flags=V3CapabilityFlags(multi_polity_migration=True),
        agents=(replace(owner, initial_goals=(goal,)),),
        scenario=replace(
            base.scenario,
            locations=(
                make_location(start.value, adjacent=(destination,), shelter_factor=1.0),
                make_location(destination.value, adjacent=(start,), shelter_factor=1.0),
            ),
            weather=(make_weather(start.value), make_weather(destination.value)),
        ),
        regions_migration=RegionsMigrationSpec(
            regions=(
                RegionDefinition("west", "West"),
                RegionDefinition("east", "East"),
            ),
            location_regions=(
                LocationRegion(start, "west"),
                LocationRegion(destination, "east"),
            ),
            routes=(RouteSpec(start, destination, 2, 3),),
            max_arrival_wait_ticks=1,
            residence_min_ticks=2,
            destination_memory_limit=2,
            destination_hop_limit=1,
            cognition_mode=CognitionMode.DISABLED,
        ),
    )

    async def plan(
        _self: CommandPlanner, data: CognitiveLoopInput, *args: object, **kwargs: object
    ) -> ActionPlan:
        command = Move(destination) if data.observation.tick == 0 else Wait()
        return ActionPlan(data.agent_id, command, 1.0)

    monkeypatch.setattr(CommandPlanner, "plan", plan)
    async with await SimulationRunner.from_config(config) as runner:
        assert (await runner.run_tick()).submission_count == 1
        assert (await runner.run_tick()).submission_count == 0
        applied = runner.engine.last_tick_result
        assert applied is not None
        assert any(
            type(event.event.details) is JourneyArrived for event in applied.events
        )
        assert runner.runtimes[0].agent.goals[0].status is GoalStatus.COMPLETED
        checkpoint = runner.export_runtime_checkpoint()
        assert checkpoint.goal_transition_receipts[0].tick == 1
        runner.apply_runtime_checkpoint(checkpoint)
        # Arrival and the goal transition both point to the same invocation.
        assert (await runner.run_tick()).submission_count == 1


async def test_observed_death_terminates_without_a_second_invocation(
    wait_planner: None,
) -> None:
    base = quiet_config(ticks=5)
    body = replace(base.scenario.bodies[0], health=Health(5), thirst=Thirst(100))
    config = replace(
        base,
        scenario=replace(base.scenario, bodies=(body,)),
        stop_policy=RunnerStopPolicy(max_ticks=5, stop_on_all_agents_terminal=True),
    )
    async with await SimulationRunner.from_config(config) as runner:
        assert (await runner.run_tick()).submission_count == 1
        receipt = await runner.run_tick()
        assert receipt.submission_count == receipt.finalized_count == 0
        assert receipt.stop_reason is RunnerStopReasonCode.ALL_AGENTS_TERMINAL
        state = runner.export_runtime_checkpoint()
        assert len(state.runtime_states) == 1
        assert state.cognition_counters.cognition_invocations == 1
        scheduler = state.event_driven_cognition_state
        assert scheduler is not None
        assert not scheduler.rows


@pytest.mark.parametrize("crash_tick", [0, 1])
async def test_recover_requires_exact_applied_result_and_counts_empty_ticks(
    wait_planner: None,
    crash_tick: int,
) -> None:
    pending = InMemoryPendingFinalizationRepository()
    config = quiet_config()
    async with await SimulationRunner.from_config(
        config, factories=RunnerDependencyFactories(pending_finalizations=pending)
    ) as runner:
        if crash_tick:
            await runner.run_tick()

        def crash(point: RunnerCrashPoint, _ordinal: int | None) -> None:
            if point is RunnerCrashPoint.AFTER_OBJECTIVE_COMMIT:
                raise RunnerCrashInjected(point)

        runner.set_crash_hook(crash)
        with pytest.raises(RunnerCrashInjected):
            await runner.run_tick()
        assert runner.engine.tick.value == crash_tick + 1
        assert runner.ticks_committed == crash_tick
        assert (await runner.run_tick()).stop_reason is (
            RunnerStopReasonCode.FINALIZATION_RECOVERY_REQUIRED
        )
        with pytest.raises(RunnerConstructionError):
            runner.export_runtime_checkpoint()
        with pytest.raises(RunnerConstructionError):
            await runner.finish_run(RunnerStopReasonCode.MAX_TICKS)
        recovered = await runner.recover_pending_finalizations()
        assert recovered.status is RunnerAttemptStatus.FINALIZED
        assert recovered.finalized_count == 1 - crash_tick
        assert runner.ticks_committed == crash_tick + 1
        await runner.recover_pending_finalizations()
        checkpoint = runner.export_runtime_checkpoint()
        assert len(checkpoint.finalized_tick_receipts) == crash_tick + 1
        assert checkpoint.cognition_counters.cognition_invocations == 1


class _LostPendingReply(InMemoryPendingFinalizationRepository):
    lose_append = False
    lose_ack = False

    async def append_pending(self, record: PendingFinalizationRecord) -> None:
        await super().append_pending(record)
        if self.lose_append:
            self.lose_append = False
            raise OSError("append reply lost")

    async def mark_finalized(
        self, *, run_id: RunId, agent_id: str, invocation_id: str
    ) -> None:
        await super().mark_finalized(
            run_id=run_id,
            agent_id=agent_id,
            invocation_id=invocation_id,
        )
        if self.lose_ack:
            self.lose_ack = False
            raise OSError("acknowledgement reply lost")


async def test_lost_pending_append_and_ack_replies(wait_planner: None) -> None:
    pending = _LostPendingReply()
    pending.lose_append = True
    async with await SimulationRunner.from_config(
        quiet_config(owners=2),
        factories=RunnerDependencyFactories(pending_finalizations=pending),
    ) as runner:
        receipt = await runner.run_tick()
        assert receipt.status is RunnerAttemptStatus.ABORTED
        assert runner.engine.tick.value == 0
        assert not await pending.list_pending_for_run(run_id=runner.run_id)
        pending.lose_ack = True
        receipt = await runner.run_tick()
        assert (
            receipt.stop_reason is RunnerStopReasonCode.FINALIZATION_RECOVERY_REQUIRED
        )
        assert len(await pending.list_pending_for_run(run_id=runner.run_id)) == 1
        receipt = await runner.recover_pending_finalizations()
        assert receipt.finalized_count == receipt.submission_count == 2
        assert runner.engine.tick.value == 1
        assert (
            runner.export_runtime_checkpoint().cognition_counters.cognition_invocations
            == 2
        )
        assert not await pending.list_pending_for_run(run_id=runner.run_id)


async def test_ambiguous_goal_publication_blocks_boundary(
    wait_planner: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base = quiet_config()
    owner = base.agents[0]
    goal = Goal(
        GoalId("stay"),
        owner.agent_id,
        "Reach camp",
        0.5,
        GoalStatus.ACTIVE,
        GoalOutcome(kind=GoalOutcomeKind.REACH_PLACE, place_id="loc-1"),
    )
    config = replace(base, agents=(replace(owner, initial_goals=(goal,)),))
    publications = 0
    publish = SimulationRunner._apply_objective_goal_receipts

    async def lose_reply(
        self: SimulationRunner, receipts: tuple[GoalTransitionReceipt, ...]
    ) -> None:
        nonlocal publications
        await publish(self, receipts)
        assert receipts
        publications += 1
        raise OSError("goal publication reply lost")

    monkeypatch.setattr(SimulationRunner, "_apply_objective_goal_receipts", lose_reply)
    async with await SimulationRunner.from_config(config) as runner:
        for operation in (
            runner.run_tick,
            runner.recover_pending_finalizations,
            runner.run_tick,
        ):
            receipt = await operation()
            assert receipt.stop_reason is (
                RunnerStopReasonCode.FINALIZATION_RECOVERY_REQUIRED
            )
        assert runner.engine.tick.value == publications == 1
        assert runner.ticks_committed == 0
        with pytest.raises(RunnerConstructionError):
            runner.export_runtime_checkpoint()


async def test_collector_lost_reply_reuses_original_delivery(
    wait_planner: None,
) -> None:
    class LostReplySink(ExperimentalObservationSink):
        def __init__(self) -> None:
            super().__init__()
            self.deliveries: list[ObservationDelivery] = []

        def deliver(self, delivery: ObservationDelivery) -> ObservationDeliveryAck:
            self.deliveries.append(delivery)
            ack = super().deliver(delivery)
            if len(self.deliveries) == 1:
                raise OSError("collector reply lost")
            return ack

    sink = LostReplySink()
    async with await SimulationRunner.from_config(quiet_config()) as runner:
        runner.set_observation_sink(sink)
        assert (await runner.run_tick()).stop_reason is (
            RunnerStopReasonCode.FINALIZATION_RECOVERY_REQUIRED
        )
        assert (await runner.recover_pending_finalizations()).finalized_count == 1
        assert len(sink.deliveries) == 2
        assert sink.deliveries[0] == sink.deliveries[1]
        assert (
            runner.export_runtime_checkpoint().cognition_counters.cognition_invocations
            == 1
        )


@pytest.mark.parametrize("committed", [False, True])
async def test_owner_finalization_requires_exact_completion_proof(
    wait_planner: None,
    monkeypatch: pytest.MonkeyPatch,
    committed: bool,
) -> None:
    finalize = AgentRuntime.finalize_pending
    calls = 0

    async def interrupted(
        self: AgentRuntime,
        pending: PendingRuntimeFinalization,
    ) -> AgentStepResult:
        nonlocal calls
        calls += 1
        if committed:
            await finalize(self, pending)
        raise OSError("owner finalization reply lost")

    monkeypatch.setattr(AgentRuntime, "finalize_pending", interrupted)
    async with await SimulationRunner.from_config(quiet_config()) as runner:
        assert (await runner.run_tick()).stop_reason is (
            RunnerStopReasonCode.FINALIZATION_RECOVERY_REQUIRED
        )
        receipt = await runner.recover_pending_finalizations()
        if committed:
            assert receipt.status is RunnerAttemptStatus.FINALIZED
            assert receipt.finalized_count == 1
        else:
            assert (
                receipt.stop_reason
                is RunnerStopReasonCode.FINALIZATION_RECOVERY_REQUIRED
            )
        assert runner.engine.tick.value == calls == 1


@pytest.mark.parametrize(
    "point",
    (
        RunnerCrashPoint.AFTER_OBJECTIVE_COMMIT,
        RunnerCrashPoint.DURING_OWNER_FINALIZATION,
        RunnerCrashPoint.BEFORE_COLLECTOR_PUBLICATION,
        RunnerCrashPoint.AFTER_ACKNOWLEDGEMENT,
    ),
)
async def test_recover_mixed_tick_matches_deterministic_twin(
    point: RunnerCrashPoint,
    wait_planner: None,
) -> None:
    class CountingSink(ExperimentalObservationSink):
        def __init__(self) -> None:
            super().__init__()
            self.ticks: list[int] = []

        def deliver(self, delivery: ObservationDelivery) -> ObservationDeliveryAck:
            self.ticks.append(delivery.tick)
            return super().deliver(delivery)

    base = quiet_config(owners=2)
    sender, quiet = base.scenario.bodies
    config = replace(
        base,
        scenario=replace(
            base.scenario,
            bodies=(replace(sender, hunger=Hunger(75)), quiet),
        ),
    )

    def crash(seen: RunnerCrashPoint, _ordinal: int | None) -> None:
        if seen is point:
            raise RunnerCrashInjected(seen)

    sink = CountingSink()
    pending = InMemoryPendingFinalizationRepository()
    async with (
        await SimulationRunner.from_config(config) as twin,
        await SimulationRunner.from_config(
            config,
            factories=RunnerDependencyFactories(pending_finalizations=pending),
        ) as recovered,
    ):
        recovered.set_observation_sink(sink)
        assert (await twin.run_tick()) == (await recovered.run_tick())
        recovered.set_crash_hook(crash)
        with pytest.raises(RunnerCrashInjected):
            await recovered.run_tick()
        recovered.set_crash_hook(None)
        assert (await recovered.recover_pending_finalizations()) == (
            await twin.run_tick()
        )
        assert recovered.engine.tick.value == 2
        assert sink.ticks == [0, 0, 1]
        assert not await pending.list_pending_for_run(run_id=recovered.run_id)
        assert (await twin.run_tick()) == (await recovered.run_tick())
        assert recovered.export_runtime_checkpoint() == twin.export_runtime_checkpoint()


class _LostCommitReply(_FakeJournal):
    async def append_tick(self, request: TickAppendRequest) -> TickCommit:
        await super().append_tick(request)
        raise OSError("commit reply lost")


async def test_durable_commit_without_live_result_blocks_retry_and_cold_start(
    wait_planner: None,
) -> None:
    config = replace(quiet_config(), persistence=RunnerPersistenceSpec(durable=True))
    journal = _LostCommitReply()
    pending = InMemoryPendingFinalizationRepository()
    factories = RunnerDependencyFactories(
        run_repository=_MemoryRunRepository(),
        journal=journal,
        pending_finalizations=pending,
    )
    async with await SimulationRunner.from_config(
        config, factories=factories
    ) as runner:
        for receipt in (
            await runner.run_tick(),
            await runner.recover_pending_finalizations(),
            await runner.run_tick(),
        ):
            assert (
                receipt.stop_reason
                is RunnerStopReasonCode.FINALIZATION_RECOVERY_REQUIRED
            )
        assert runner.engine.tick.value == 0
        assert journal.calls == 1
        assert len(await pending.list_pending_for_run(run_id=runner.run_id)) == 1
        with pytest.raises(RunnerConstructionError) as caught:
            await SimulationRunner.from_config(
                config, run_id=runner.run_id, factories=factories
            )
        assert (
            caught.value.code
            is RunnerConstructionErrorCode.FINALIZATION_RECOVERY_REQUIRED
        )


async def test_cancellation_waits_for_durable_append_before_recovery(
    wait_planner: None,
) -> None:
    class DelayedJournal(_FakeJournal):
        def __init__(self) -> None:
            super().__init__()
            self.entered = asyncio.Event()
            self.release = asyncio.Event()

        async def append_tick(self, request: TickAppendRequest) -> TickCommit:
            self.entered.set()
            await self.release.wait()
            return await super().append_tick(request)

    journal = DelayedJournal()
    pending = InMemoryPendingFinalizationRepository()
    config = replace(quiet_config(), persistence=RunnerPersistenceSpec(durable=True))
    async with await SimulationRunner.from_config(
        config,
        factories=RunnerDependencyFactories(
            run_repository=_MemoryRunRepository(),
            journal=journal,
            pending_finalizations=pending,
        ),
    ) as runner:
        task = asyncio.create_task(runner.run_tick())
        await journal.entered.wait()
        task.cancel()
        assert (await runner.run_tick()).stop_reason is (
            RunnerStopReasonCode.FINALIZATION_RECOVERY_REQUIRED
        )
        journal.release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert runner.engine.tick.value == 1
        receipt = await runner.recover_pending_finalizations()
        assert receipt.finalized_count == receipt.submission_count == 1
        assert journal.calls == runner.ticks_committed == 1
        assert not await pending.list_pending_for_run(run_id=runner.run_id)
