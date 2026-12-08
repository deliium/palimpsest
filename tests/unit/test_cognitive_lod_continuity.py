"""Owner continuity and treatment parity across fidelity transitions."""

from __future__ import annotations

from dataclasses import replace
from typing import cast

import pytest

from agents.cognition.fidelity import CognitiveFidelityLevel
from agents.cognition.theory_of_mind import TheoryOfMind
from simulation.branch_service import rematerialize_snapshot
from simulation.clock import Tick
from simulation.cognitive_lod import (
    CognitiveLodSpec,
    CognitiveLodTransition,
)
from simulation.engine import WorldEngine
from simulation.models import RunId
from simulation.persistence import SnapshotId
from simulation.runner import RunnerDependencyFactories, SimulationRunner
from simulation.runner_models import RunnerAttemptStatus, RunnerStopPolicy
from simulation.runner_serialization import (
    build_runner_result_document,
    decode_runner_config,
    encode_runner_config,
)
from tests.unit.test_simulation_runner_e2e import _config


def _mixed_spec() -> CognitiveLodSpec:
    return CognitiveLodSpec(
        default_schedule=(
            CognitiveLodTransition(0, CognitiveFidelityLevel.HIGH),
            CognitiveLodTransition(1, CognitiveFidelityLevel.LOW),
            CognitiveLodTransition(2, CognitiveFidelityLevel.MEDIUM),
            CognitiveLodTransition(3, CognitiveFidelityLevel.HIGH),
        )
    )


@pytest.mark.asyncio
async def test_transitions_keep_owner_runtime_and_state_monotone() -> None:
    config = replace(
        _config(),
        stop_policy=RunnerStopPolicy(max_ticks=4),
        cognitive_lod=_mixed_spec(),
    )
    runner = await SimulationRunner.from_config(config, run_id=RunId("run-lod-state"))
    try:
        runtime = runner._runtimes[0]
        agent_object = runtime._agent
        memory_count = len(runtime._memory_reader.snapshot())
        resolver = runner._cognitive_lod_resolver
        assert resolver is not None
        for tick in range(4):
            receipt = await runner.run_tick()
            assert receipt.submission_count == 1
            assert runner._runtimes[0] is runtime
            assert runtime._agent is agent_object
            assert runtime._internal_state.invocation_count == tick + 1
            current = len(runtime._memory_reader.snapshot())
            assert current >= memory_count
            memory_count = current
            directive = resolver.directive_for(runtime.agent_id, tick)
            assert directive.level is (
                CognitiveFidelityLevel.HIGH,
                CognitiveFidelityLevel.LOW,
                CognitiveFidelityLevel.MEDIUM,
                CognitiveFidelityLevel.HIGH,
            )[tick]
        assert runner._engine.tick.value == 4
    finally:
        await runner.aclose()


@pytest.mark.asyncio
async def test_explicit_high_matches_bare_native_except_fingerprints() -> None:
    bare = replace(_config(), stop_policy=RunnerStopPolicy(max_ticks=3))
    explicit = replace(
        bare,
        cognitive_lod=CognitiveLodSpec(
            default_schedule=(CognitiveLodTransition(0, CognitiveFidelityLevel.HIGH),)
        ),
    )
    async with await SimulationRunner.from_config(
        bare, run_id=RunId("run-lod-parity")
    ) as runner:
        bare_result = await runner.run()
    async with await SimulationRunner.from_config(
        explicit, run_id=RunId("run-lod-parity")
    ) as runner:
        explicit_result = await runner.run()
    bare_doc = build_runner_result_document(result=bare_result, config=bare)
    explicit_doc = build_runner_result_document(
        result=explicit_result, config=explicit
    )
    assert bare_doc.exact_trajectory_hash == explicit_doc.exact_trajectory_hash
    assert bare_doc.replica_normalized_trajectory_hash == (
        explicit_doc.replica_normalized_trajectory_hash
    )
    assert bare_doc.config_fingerprint != explicit_doc.config_fingerprint
    assert bare_doc.cognition_fingerprint != explicit_doc.cognition_fingerprint


@pytest.mark.asyncio
async def test_wrapped_config_round_trips_through_runner_codec() -> None:
    config = replace(
        _config(),
        stop_policy=RunnerStopPolicy(max_ticks=4),
        cognitive_lod=_mixed_spec(),
    )
    decoded = decode_runner_config(encode_runner_config(config))
    assert decoded.cognitive_lod == config.cognitive_lod
    assert decoded.wire_schema_version == "runner-config-v64"
    runner = await SimulationRunner.from_config(
        decoded, run_id=RunId("run-lod-decoded")
    )
    try:
        await runner.run_tick()
        await runner.run_tick()
    finally:
        await runner.aclose()


@pytest.mark.asyncio
async def test_held_ticks_keep_stored_theory_of_mind_and_audit_extent() -> None:
    base = _config()
    config = replace(
        base,
        stop_policy=RunnerStopPolicy(max_ticks=4),
        capability_flags=replace(
            base.capability_flags, advanced_social_inference=True
        ),
        cognitive_lod=_mixed_spec(),
    )
    runner = await SimulationRunner.from_config(
        config, run_id=RunId("run-lod-tom")
    )
    try:
        runtime = runner._runtimes[0]
        await runner.run_tick()  # tick 0 HIGH
        stored = cast(TheoryOfMind, runtime._theory_of_mind)
        audits = len(runtime._mind_audits)
        assert stored is not None
        assert audits == 1

        await runner.run_tick()  # tick 1 LOW: ToM held
        assert runtime._theory_of_mind is stored
        assert len(runtime._mind_audits) == audits

        await runner.run_tick()  # tick 2 MEDIUM due: ToM updated, epistemic held
        assert runtime._theory_of_mind is not stored
        assert len(runtime._mind_audits) == audits + 1
        assert runtime._theory_of_mind.attributions == ()

        await runner.run_tick()  # tick 3 HIGH: epistemic refresh resumes
        assert len(runtime._mind_audits) == audits + 2
        assert runtime._theory_of_mind.attributions
    finally:
        await runner.aclose()


@pytest.mark.asyncio
async def test_same_config_fork_continues_at_absolute_tick_level() -> None:
    config = replace(
        _config(),
        stop_policy=RunnerStopPolicy(max_ticks=4),
        cognitive_lod=_mixed_spec(),
    )
    parent = await SimulationRunner.from_config(
        config,
        run_id=RunId("run-lod-fork-parent"),
        factories=RunnerDependencyFactories(),
    )
    try:
        await parent.initialize_finalized_boundary()
        await parent.run_tick()  # tick 0 HIGH
        await parent.run_tick()  # tick 1 LOW
        checkpoint = await parent.capture_fork_checkpoint()
    finally:
        await parent.aclose()

    child_run = RunId("run-lod-fork-child")
    engine = WorldEngine.restore_from_snapshot(
        rematerialize_snapshot(
            checkpoint.snapshot,
            child_run_id=child_run,
            snapshot_id=SnapshotId(f"child-{child_run.value}"),
            predecessor_commit_hash=None,
            next_tick=Tick(2),
        )
    )
    child = await SimulationRunner.from_fork_checkpoint(
        config,
        run_id=child_run,
        checkpoint=checkpoint,
        restored_engine=engine,
        factories=RunnerDependencyFactories(),
    )
    try:
        assert child._cognitive_lod_resolver is not None
        directive = child._cognitive_lod_resolver.directive_for(
            child._runtimes[0].agent_id, 2
        )
        assert directive.level is CognitiveFidelityLevel.MEDIUM
        assert directive.expanded_pass_due is True
        receipt = await child.run_tick()
        assert receipt.status is RunnerAttemptStatus.FINALIZED
        assert child.engine.tick.value == 3
    finally:
        await child.aclose()


@pytest.mark.asyncio
async def test_new_admission_follows_default_schedule() -> None:
    from tests.unit.test_generational_population_runner import _v55_config

    config = replace(
        _v55_config(),
        cognitive_lod=CognitiveLodSpec(
            default_schedule=(CognitiveLodTransition(0, CognitiveFidelityLevel.LOW),)
        ),
    )
    runner = await SimulationRunner.from_config(config, run_id=RunId("run-lod-newborn"))
    try:
        initial = len(runner._runtimes)
        for _ in range(3):
            await runner.run_tick()
        assert len(runner._runtimes) > initial
        assert runner._cognitive_lod_resolver is not None
        for runtime in runner._runtimes[initial:]:
            assert (
                runner._cognitive_lod_resolver.directive_for(
                    runtime.agent_id, runner._engine.tick.value
                ).level
                is CognitiveFidelityLevel.LOW
            )
    finally:
        await runner.aclose()
