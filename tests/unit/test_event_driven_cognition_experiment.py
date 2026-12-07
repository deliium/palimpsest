import logging
from dataclasses import replace

import pytest

from agents.cognition.deliberation import CommandPlanner
from agents.cognition.fidelity import CognitiveFidelityDirective, CognitiveFidelityLevel
from agents.cognition.memory import ScopedMemoryRetriever
from agents.cognition.models import (
    ActionPlan,
    CognitiveLoopInput,
    InterpretedPerception,
    RetrievedMemoryContext,
)
from experiments.cognitive_lod_capture import run_with_cognitive_lod_capture
from llm.errors import LLMError, LLMErrorCode
from llm.factory import ProviderAdapterKind
from simulation.agent_runtime import AgentRuntime, AgentStepResult, PreparedObservation
from simulation.cognitive_lod import CognitiveLodSpec, CognitiveLodTransition
from simulation.cognitive_lod_evidence import CognitiveLodFinalizedTick
from simulation.lifecycle import TickToken
from simulation.models import RunId
from simulation.runner import RunnerDependencyFactories, SimulationRunner
from simulation.runner_models import (
    ExactReproducibilityMode,
    MemoryMode,
    RecordingPolicy,
    RunnerProviderSettings,
    RunnerStopReasonCode,
)
from simulation.runner_serialization import build_runner_result_document
from tests.unit.test_event_driven_cognition_runner import quiet_config
from tests.unit.test_event_driven_cognition_runner import wait_planner as wait_planner
from world.actions import Talk, Wait
from world.communications import origin_utterance
from world.identifiers import EntityId
from world.observations import Observation
from world.values import Hunger


async def test_matched_quiet_work_reduction(
    wait_planner: None,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    config = quiet_config(owners=8, ticks=32, idle=8)
    prepare = AgentRuntime.prepare_observation
    retrieve = ScopedMemoryRetriever.retrieve
    preparation_ticks: list[int] = []
    recall_ticks: list[int] = []

    async def count_prepare(
        self: AgentRuntime,
        observation: Observation,
        *,
        token: TickToken,
        fidelity_directive: CognitiveFidelityDirective | None = None,
        routine_directive: object | None = None,
        reflection_allowed: bool = True,
    ) -> PreparedObservation | AgentStepResult:
        preparation_ticks.append(observation.tick)
        return await prepare(
            self,
            observation,
            token=token,
            fidelity_directive=fidelity_directive,
            routine_directive=routine_directive,  # type: ignore[arg-type]
            reflection_allowed=reflection_allowed,
        )

    async def count_recall(
        self: ScopedMemoryRetriever,
        data: CognitiveLoopInput,
        perception: InterpretedPerception,
    ) -> RetrievedMemoryContext:
        recall_ticks.append(data.observation.tick)
        return await retrieve(self, data, perception)

    monkeypatch.setattr(AgentRuntime, "prepare_observation", count_prepare)
    monkeypatch.setattr(ScopedMemoryRetriever, "retrieve", count_recall)
    twins = []
    for index in range(3):
        caplog.set_level(
            logging.DEBUG if index == 1 else logging.INFO, logger="simulation.runner"
        )
        caplog.clear()
        arm = replace(config, event_driven_cognition=None) if index == 0 else config
        preparation_ticks.clear()
        recall_ticks.clear()
        async with await SimulationRunner.from_config(
            arm, run_id=RunId(f"work-{index}")
        ) as runner:
            result = await runner.run()
            checkpoint = runner.export_runtime_checkpoint()
        assert result.ticks_committed == len(checkpoint.finalized_tick_receipts) == 32
        expected_ticks = list(range(32)) if index == 0 else [0, 8, 16, 24]
        assert (
            preparation_ticks
            == recall_ticks
            == [tick for tick in expected_ticks for _ in range(8)]
        )
        assert result.cognition_counters.cognition_invocations == len(preparation_ticks)
        assert sum(
            not tick.resolutions for tick in checkpoint.finalized_tick_receipts
        ) == (0 if index == 0 else 28)
        assert all(tick.event_count for tick in checkpoint.finalized_tick_receipts)
        total_actions = sum(
            len(tick.resolutions) for tick in checkpoint.finalized_tick_receipts
        )
        total_events = sum(
            tick.event_count for tick in checkpoint.finalized_tick_receipts
        )
        assert total_actions == (256 if index == 0 else 32)
        assert total_events == (768 if index == 0 else 544)
        if index:
            doc = build_runner_result_document(result=result, config=arm)
            twins.append(doc.replica_normalized_trajectory_hash)
        if index == 1:
            wake_logs = [
                record
                for record in caplog.records
                if str(record.msg).startswith("event_driven_tick_finalized")
            ]
            assert len(wake_logs) == 32
            assert sum("woken_count=8" in row.getMessage() for row in wake_logs) == 4
            assert "'first_observation': 8" in wake_logs[0].getMessage()
            assert sum("'max_idle': 8" in row.getMessage() for row in wake_logs) == 3
    assert twins[0] == twins[1]


async def test_addressed_delivery_wakes_idle_recipient_on_next_observation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base = quiet_config(owners=3, ticks=4, idle=16)
    sender, recipient, _ = base.scenario.bodies
    config = replace(
        base,
        scenario=replace(
            base.scenario,
            bodies=(replace(sender, hunger=Hunger(75)), *base.scenario.bodies[1:]),
        ),
        cognitive_lod=CognitiveLodSpec(
            (CognitiveLodTransition(0, CognitiveFidelityLevel.LOW),)
        ),
    )
    assert recipient.entity_id == EntityId("body-2")

    async def plan(
        _self: CommandPlanner, data: CognitiveLoopInput, *args: object, **kwargs: object
    ) -> ActionPlan:
        body = data.observation.observer_id
        if body == sender.entity_id and data.observation.tick == 1:
            return ActionPlan(
                data.agent_id,
                Talk(
                    recipient.entity_id,
                    origin_utterance(text="Cue", speaker_id=body),
                ),
                1.0,
            )
        return ActionPlan(data.agent_id, Wait(), 1.0)

    monkeypatch.setattr(CommandPlanner, "plan", plan)

    class Collector:
        frames: list[CognitiveLodFinalizedTick]

        def __init__(self) -> None:
            self.frames = []

        def publish(self, frame: CognitiveLodFinalizedTick) -> None:
            self.frames.append(frame)

    collector = Collector()
    trajectories = []
    for replica in range(2):
        async with await SimulationRunner.from_config(
            config, run_id=RunId(f"wake-delivery-{replica}")
        ) as runner:
            if replica:
                runner.set_cognitive_lod_sink(collector)
            for expected in (3, 1, 2, 1):
                assert (await runner.run_tick()).submission_count == expected
            counts = [
                owner.internal_state.invocation_count
                for owner in runner.export_runtime_checkpoint().runtime_states
            ]
            assert counts == [4, 2, 1]
            result = await runner.finish_run(RunnerStopReasonCode.MAX_TICKS)
            doc = build_runner_result_document(result=result, config=config)
            trajectories.append(doc.replica_normalized_trajectory_hash)
    assert trajectories[0] == trajectories[1]
    assert [len(frame.owners) for frame in collector.frames] == [3, 1, 2, 1]


async def test_lod_capture_records_idle_ticks_without_false_owner_transition(
    wait_planner: None,
) -> None:
    config = replace(
        quiet_config(ticks=3, idle=2),
        cognitive_lod=CognitiveLodSpec(
            (
                CognitiveLodTransition(0, CognitiveFidelityLevel.HIGH),
                CognitiveLodTransition(2, CognitiveFidelityLevel.LOW),
            )
        ),
    )
    runner = await SimulationRunner.from_config(config)
    outcome = await run_with_cognitive_lod_capture(runner, capture=True)
    assert outcome.report.status == "complete"
    assert outcome.report.captured_ranges == ((0, 3),)
    assert outcome.report.observed_transitions == ()
    assert dict(outcome.report.level_owner_ticks) == {"high": 1, "low": 1}


async def test_idle_windows_do_not_call_assisted_provider(wait_planner: None) -> None:
    class CountingProvider:
        calls = 0

        async def generate(self, request: object) -> object:
            self.calls += 1
            raise LLMError(LLMErrorCode.TIMEOUT, attempts=1)

        async def close(self) -> None:
            pass

    provider = CountingProvider()
    base = quiet_config(ticks=5, idle=2)
    owner = base.agents[0]
    config = replace(
        base,
        agents=(
            replace(
                owner,
                cognition=replace(
                    owner.cognition,
                    memory_mode=MemoryMode.RECONSTRUCTIVE,
                ),
            ),
        ),
        provider=RunnerProviderSettings(
            adapter_kind=ProviderAdapterKind.OPENAI_COMPATIBLE,
            model="counting",
            recording_policy=RecordingPolicy.LIVE,
            exact_reproducibility=ExactReproducibilityMode.NOT_REQUIRED,
        ),
    )
    async with await SimulationRunner.from_config(
        config,
        factories=RunnerDependencyFactories(
            provider_factory=lambda _settings, _credentials: provider,
        ),
    ) as runner:
        for tick in range(5):
            previous = provider.calls
            receipt = await runner.run_tick()
            assert receipt.submission_count == int(tick % 2 == 0)
            if tick % 2:
                assert provider.calls == previous
        assert provider.calls > 0
