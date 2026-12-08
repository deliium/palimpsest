"""Matched fidelity arms over the native experiment-J prospective fixture."""

from __future__ import annotations

from dataclasses import replace

import pytest

from agents.cognition.fidelity import CognitiveFidelityLevel
from experiments.catalog import experiment_j_prospective
from experiments.cognitive_lod_capture import (
    CognitiveLodCaptureResult,
    run_with_cognitive_lod_capture,
)
from llm.errors import LLMError, LLMErrorCode
from llm.factory import ProviderAdapterKind
from simulation.cognitive_lod import CognitiveLodSpec, CognitiveLodTransition
from simulation.models import RunId
from simulation.runner import RunnerDependencyFactories, SimulationRunner
from simulation.runner_models import (
    ExactReproducibilityMode,
    MemoryMode,
    RecordingPolicy,
    RunnerProviderSettings,
    RunnerStopPolicy,
    SimulationRunnerConfig,
)
from simulation.runner_serialization import build_runner_result_document
from tests.unit.test_simulation_runner_e2e import _config


def _deep_base() -> SimulationRunnerConfig:
    definition = experiment_j_prospective(_config())
    condition = next(
        item for item in definition.conditions if item.condition_id == "j-deep"
    )
    return replace(
        condition.runner_config,
        stop_policy=RunnerStopPolicy(max_ticks=12),
    )


def _arm(level: CognitiveFidelityLevel | None) -> SimulationRunnerConfig:
    base = _deep_base()
    if level is None:
        return base
    return replace(
        base,
        cognitive_lod=CognitiveLodSpec(
            default_schedule=(CognitiveLodTransition(0, level),)
        ),
    )


def _mixed() -> SimulationRunnerConfig:
    return replace(
        _deep_base(),
        cognitive_lod=CognitiveLodSpec(
            default_schedule=(
                CognitiveLodTransition(0, CognitiveFidelityLevel.HIGH),
                CognitiveLodTransition(2, CognitiveFidelityLevel.LOW),
                CognitiveLodTransition(6, CognitiveFidelityLevel.MEDIUM),
                CognitiveLodTransition(10, CognitiveFidelityLevel.HIGH),
            )
        ),
    )


async def _run(
    config: SimulationRunnerConfig, *, run_id: str, capture: bool = False
) -> CognitiveLodCaptureResult:
    runner = await SimulationRunner.from_config(
        replace(config, seed=config.seed), run_id=RunId(run_id)
    )
    outcome = await run_with_cognitive_lod_capture(runner, capture=capture)
    return outcome


@pytest.mark.asyncio
@pytest.mark.parametrize("seed", (23, 47, 89))
async def test_bare_and_explicit_high_share_exact_objective_history(seed: int) -> None:
    bare = replace(_arm(None), seed=seed)
    high = replace(_arm(CognitiveFidelityLevel.HIGH), seed=seed)
    bare_outcome = await _run(bare, run_id=f"run-lod-exp-{seed}")
    high_outcome = await _run(high, run_id=f"run-lod-exp-{seed}")
    bare_doc = build_runner_result_document(
        result=bare_outcome.result, config=bare
    )
    high_doc = build_runner_result_document(
        result=high_outcome.result, config=high
    )
    assert bare_doc.exact_trajectory_hash == high_doc.exact_trajectory_hash
    assert bare_doc.replica_normalized_trajectory_hash == (
        high_doc.replica_normalized_trajectory_hash
    )
    assert bare_doc.config_fingerprint != high_doc.config_fingerprint
    assert bare_doc.cognition_fingerprint != high_doc.cognition_fingerprint


@pytest.mark.asyncio
async def test_lower_arms_reduce_imagined_work_at_matched_denominators() -> None:
    seed = 23
    high = await _run(
        replace(_arm(CognitiveFidelityLevel.HIGH), seed=seed),
        run_id="run-lod-work",
    )
    medium = await _run(
        replace(_arm(CognitiveFidelityLevel.MEDIUM), seed=seed),
        run_id="run-lod-work",
    )
    low = await _run(
        replace(_arm(CognitiveFidelityLevel.LOW), seed=seed),
        run_id="run-lod-work",
    )
    mixed = await _run(
        replace(_mixed(), seed=seed), run_id="run-lod-work", capture=True
    )
    for outcome in (high, medium, low, mixed):
        assert outcome.result.ticks_committed == 12
        assert outcome.result.cognition_counters.cognition_invocations == 12
    high_work = len(high.result.prospective_audits)
    medium_work = len(medium.result.prospective_audits)
    low_work = len(low.result.prospective_audits)
    assert high_work == 12
    assert medium_work == 6
    assert low_work == 3
    assert high.result.cognition_counters.imagination_evaluations == 12
    assert low.result.cognition_counters.imagination_evaluations == 12
    assert mixed.report.status == "complete"
    assert mixed.report.frame_count == 12
    assert dict(mixed.report.level_owner_ticks)["high"] > 0
    assert dict(mixed.report.level_owner_ticks)["low"] > 0
    assert dict(mixed.report.level_owner_ticks)["medium"] > 0
    # One owner's due ticks under the mixed schedule: HIGH 0-1, LOW 2-5,
    # MEDIUM 6-9, HIGH 10-11 -> 2 + 1 + 2 + 2 expanded passes.
    assert len(mixed.result.prospective_audits) == 7
    assert dict(mixed.report.level_due_owner_ticks)["low"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("level", "expects_provider"),
    (
        (CognitiveFidelityLevel.HIGH, True),
        (CognitiveFidelityLevel.MEDIUM, False),
        (CognitiveFidelityLevel.LOW, False),
    ),
)
async def test_provider_use_follows_the_fidelity_level(
    level: CognitiveFidelityLevel, expects_provider: bool
) -> None:
    class _CountingProvider:
        def __init__(self) -> None:
            self.calls = 0

        async def generate(self, request: object) -> object:
            self.calls += 1
            raise LLMError(LLMErrorCode.TIMEOUT, attempts=1)

        async def close(self) -> None:
            return None

    provider = _CountingProvider()
    base = _config()
    config = replace(
        base,
        stop_policy=RunnerStopPolicy(max_ticks=3),
        agents=(
            replace(
                base.agents[0],
                cognition=replace(
                    base.agents[0].cognition,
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
        cognitive_lod=CognitiveLodSpec(
            default_schedule=(CognitiveLodTransition(0, level),)
        ),
    )
    runner = await SimulationRunner.from_config(
        config,
        run_id=RunId(f"run-lod-provider-{level.value}"),
        factories=RunnerDependencyFactories(
            provider_factory=lambda _settings, _credentials: provider
        ),
    )
    result = await runner.run()
    assert result.ticks_committed == 3
    if expects_provider:
        assert provider.calls > 0
    else:
        assert provider.calls == 0


@pytest.mark.asyncio
async def test_generational_base_admits_owners_under_default_schedule() -> None:
    from experiments.generational_comparison_base import generational_comparison_base

    config = replace(
        generational_comparison_base(seed=23, max_ticks=8),
        cognitive_lod=CognitiveLodSpec(
            default_schedule=(CognitiveLodTransition(0, CognitiveFidelityLevel.LOW),)
        ),
    )
    runner = await SimulationRunner.from_config(
        config, run_id=RunId("run-lod-generational")
    )
    try:
        initial = len(runner._runtimes)
        for _ in range(8):
            await runner.run_tick()
        assert runner._engine.tick.value == 8
        assert len(runner._runtimes) >= initial
        resolver = runner._cognitive_lod_resolver
        assert resolver is not None
        for runtime in runner._runtimes:
            directive = resolver.directive_for(runtime.agent_id, 3)
            assert directive.level is CognitiveFidelityLevel.LOW
    finally:
        await runner.aclose()


@pytest.mark.asyncio
async def test_lower_arms_keep_normal_submissions_and_owner_identity() -> None:
    base = replace(_arm(CognitiveFidelityLevel.LOW), seed=23)
    runner = await SimulationRunner.from_config(
        base, run_id=RunId("run-lod-submissions")
    )
    try:
        agent = runner._runtimes[0]._agent
        submissions = []
        for _ in range(12):
            receipt = await runner.run_tick()
            submissions.append(receipt.submission_count)
            assert runner._runtimes[0]._agent is agent
        assert sum(submissions) == 12
    finally:
        await runner.aclose()
