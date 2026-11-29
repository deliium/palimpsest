"""Runner-bound routed cognition: actual sends, trace receipts and guard abort."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from agents.cognition.fidelity import CognitiveFidelityLevel
from llm.factory import ProviderAdapterKind
from llm.routing import CognitiveModelTask, ModelRoutingSpec
from simulation.cognition_trace import InMemoryCognitionTraceRepository
from simulation.cognitive_lod import CognitiveLodSpec, CognitiveLodTransition
from simulation.hierarchical_scheduler import SchedulerDispatchClass
from simulation.models import RunId
from simulation.runner import (
    RunnerDependencyFactories,
    SimulationRunner,
    recording_store_settings,
)
from simulation.runner_models import (
    CognitionTraceSpec,
    ExactReproducibilityMode,
    ProspectiveImaginationMode,
    RecordingPolicy,
    RunnerAttemptStatus,
    SimulationRunnerConfig,
)
from tests.unit.test_hierarchical_scheduler_runner import (
    adjacent_config,
    inject_evidence,
    v67_config,
)

_TASKS = ModelRoutingSpec(
    models=(
        (CognitiveModelTask.ROUTINE_SOCIAL, "social-model-v1"),
        (CognitiveModelTask.PLANNING, "plan-model-v1"),
        (CognitiveModelTask.REFLECTION, "reflect-model-v1"),
        (CognitiveModelTask.INSTITUTIONAL_REASONING, "inst-model-v1"),
        (CognitiveModelTask.CRITICAL_DECISION, "critical-model-v1"),
    )
)


async def _noop_sleep(_seconds: float) -> None:
    return None


def _config(
    *,
    policy: RecordingPolicy,
    trace: CognitionTraceSpec | None = None,
    lod: CognitiveLodSpec | None = None,
) -> SimulationRunnerConfig:
    base = v67_config(owners=1, ticks=2, idle=1, routine=False, lod=lod)
    agents = tuple(
        replace(
            agent,
            cognition=replace(
                agent.cognition,
                prospective_mode=ProspectiveImaginationMode.LLM_ASSISTED,
            ),
        )
        for agent in base.agents
    )
    adapter = (
        ProviderAdapterKind.DISABLED
        if policy is RecordingPolicy.DETERMINISTIC_FAKE
        else ProviderAdapterKind.OPENAI_COMPATIBLE
    )
    return replace(
        base,
        schema_version="runner-config-v7",
        agents=agents,
        provider=replace(
            base.provider,
            adapter_kind=adapter,
            model="base-model-v1",
            recording_policy=policy,
            exact_reproducibility=ExactReproducibilityMode.REQUIRED,
        ),
        model_routing=_TASKS,
        cognition_trace=CognitionTraceSpec() if trace is None else trace,
    )


@pytest.mark.asyncio
async def test_routed_fake_sends_planning_call_and_records_trace() -> None:
    config = _config(
        policy=RecordingPolicy.DETERMINISTIC_FAKE,
        trace=CognitionTraceSpec(enabled=True),
    )
    repo = InMemoryCognitionTraceRepository()
    run_id = RunId("run-routed-fake")
    async with await SimulationRunner.from_config(
        config,
        run_id=run_id,
        factories=RunnerDependencyFactories(cognition_trace_repository=repo),
    ) as runner:
        receipt = await runner.run_tick()
    assert receipt.status in {
        RunnerAttemptStatus.COMMITTED_AWAITING_FINALIZATION,
        RunnerAttemptStatus.FINALIZED,
    }
    page = await repo.list_invocations(run_id=run_id)
    rows = [
        row
        for invocation in page.items
        for row in invocation.model_selections
    ]
    assert any(row.component == "prospective" for row in rows)
    assert any(row.model_name == "plan-model-v1" for row in rows)


@pytest.mark.asyncio
async def test_restrictive_lod_suppresses_routed_planning_call() -> None:
    low = CognitiveLodSpec(
        default_schedule=(
            CognitiveLodTransition(0, CognitiveFidelityLevel.LOW),
        )
    )
    config = _config(
        policy=RecordingPolicy.DETERMINISTIC_FAKE,
        trace=CognitionTraceSpec(enabled=True),
        lod=low,
    )
    repo = InMemoryCognitionTraceRepository()
    run_id = RunId("run-routed-low")
    async with await SimulationRunner.from_config(
        config,
        run_id=run_id,
        factories=RunnerDependencyFactories(cognition_trace_repository=repo),
    ) as runner:
        await runner.run_tick()
    page = await repo.list_invocations(run_id=run_id)
    rows = [
        row
        for invocation in page.items
        for row in invocation.model_selections
    ]
    assert not any(row.component == "prospective" for row in rows)


@pytest.mark.asyncio
async def test_routine_shortcut_bypasses_routed_planning_call() -> None:
    base = adjacent_config()
    agents = tuple(
        replace(
            agent,
            cognition=replace(
                agent.cognition,
                prospective_mode=ProspectiveImaginationMode.LLM_ASSISTED,
            ),
        )
        for agent in base.agents
    )
    config = replace(
        base,
        schema_version="runner-config-v7",
        agents=agents,
        provider=replace(
            base.provider,
            adapter_kind=ProviderAdapterKind.DISABLED,
            model="base-model-v1",
            recording_policy=RecordingPolicy.DETERMINISTIC_FAKE,
        ),
        model_routing=_TASKS,
        cognition_trace=CognitionTraceSpec(enabled=True),
    )
    repo = InMemoryCognitionTraceRepository()
    run_id = RunId("run-routed-shortcut")
    async with await SimulationRunner.from_config(
        config,
        run_id=run_id,
        factories=RunnerDependencyFactories(cognition_trace_repository=repo),
    ) as runner:
        for _ in range(3):
            await runner.run_tick()
        inject_evidence(runner)
        receipt = await runner.run_tick()
    assert receipt.scheduler_decision is not None
    assert (
        receipt.scheduler_decision.owners[0].dispatch
        is SchedulerDispatchClass.ROUTINE_SHORTCUT
    )
    page = await repo.list_invocations(run_id=run_id)
    shortcut_rows = [
        row
        for invocation in page.items
        if invocation.tick == 3
        for row in invocation.model_selections
    ]
    assert not any(row.component == "prospective" for row in shortcut_rows)


@pytest.mark.asyncio
async def test_routed_required_replay_miss_aborts_before_commit(
    tmp_path: Path,
) -> None:
    config = _config(policy=RecordingPolicy.REPLAY)
    factories = RunnerDependencyFactories(
        recording_store=recording_store_settings(
            root_dir=tmp_path,
            cache_namespace="routed-miss",
            lookup_mode="by_cache_key",
        ),
        monotonic=lambda: 0.0,
        sleep=_noop_sleep,
    )
    async with await SimulationRunner.from_config(
        config,
        run_id=RunId("run-routed-miss"),
        factories=factories,
    ) as runner:
        receipt = await runner.run_tick()
        assert receipt.status is RunnerAttemptStatus.ABORTED
        assert runner.ticks_committed == 0
        assert runner.engine.tick.value == 0
