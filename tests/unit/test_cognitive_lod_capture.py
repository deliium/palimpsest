"""Finalized cognitive-fidelity capture, coverage, and failure isolation."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace

import pytest

from agents.cognition.fidelity import CognitiveFidelityLevel
from agents.models import AgentId
from experiments.cognitive_lod_capture import (
    MAX_COGNITIVE_LOD_FRAMES,
    _CognitiveLodCollector,
    encode_cognitive_lod_report,
    run_with_cognitive_lod_capture,
)
from simulation.cognitive_lod import CognitiveLodSpec, CognitiveLodTransition
from simulation.cognitive_lod_evidence import (
    MAX_COGNITIVE_LOD_REPORT_OWNER_ROWS,
    CognitiveLodCaptureQuotaExceeded,
    CognitiveLodCoverage,
    CognitiveLodFinalizedTick,
    CognitiveLodOwnerRow,
)
from simulation.memory_finalization import InMemoryPendingFinalizationRepository
from simulation.models import RunId
from simulation.run_control import RunnerCrashInjected, RunnerCrashPoint
from simulation.runner import (
    RunnerConstructionError,
    RunnerDependencyFactories,
    SimulationRunner,
)
from simulation.runner_models import (
    RunnerAttemptStatus,
    RunnerStopPolicy,
    SimulationRunnerConfig,
)
from simulation.runner_serialization import build_runner_result_document
from tests.unit.test_simulation_runner_e2e import _config


def _lod_config(*, max_ticks: int = 3) -> SimulationRunnerConfig:
    return replace(
        _config(),
        stop_policy=RunnerStopPolicy(max_ticks=max_ticks),
        cognitive_lod=CognitiveLodSpec(
            default_schedule=(
                CognitiveLodTransition(0, CognitiveFidelityLevel.HIGH),
                CognitiveLodTransition(1, CognitiveFidelityLevel.LOW),
                CognitiveLodTransition(2, CognitiveFidelityLevel.MEDIUM),
            )
        ),
    )


@pytest.mark.asyncio
async def test_capture_reports_complete_finalized_coverage() -> None:
    config = _lod_config()
    runner = await SimulationRunner.from_config(
        config, run_id=RunId("run-lod-capture")
    )
    outcome = await run_with_cognitive_lod_capture(runner, capture=True)
    report = outcome.report
    assert report.status == "complete"
    assert report.reason_code is None
    assert report.frame_count == 3
    assert report.owner_row_count == 3
    assert report.captured_ranges == ((0, 3),)
    assert dict(report.level_owner_ticks) == {"high": 1, "low": 1, "medium": 1}
    assert dict(report.observed_transitions) == {
        "high->low": 1,
        "low->medium": 1,
    }
    assert outcome.result.ticks_committed == 3


@pytest.mark.asyncio
async def test_capture_disabled_still_runs_native_science() -> None:
    config = _lod_config()
    runner = await SimulationRunner.from_config(
        config, run_id=RunId("run-lod-disabled")
    )
    outcome = await run_with_cognitive_lod_capture(runner, capture=False)
    assert outcome.report.status == "disabled"
    assert outcome.report.frame_count == 0
    assert outcome.result.ticks_committed == 3


@pytest.mark.asyncio
async def test_capture_without_lod_is_unavailable() -> None:
    config = replace(_config(), stop_policy=RunnerStopPolicy(max_ticks=2))
    runner = await SimulationRunner.from_config(
        config, run_id=RunId("run-lod-unconfigured")
    )
    outcome = await run_with_cognitive_lod_capture(runner, capture=True)
    assert outcome.report.status == "unavailable"
    assert outcome.report.reason_code == "not_configured"
    assert outcome.result.ticks_committed == 2


@pytest.mark.asyncio
async def test_capture_on_off_keeps_native_result_identical() -> None:
    config = _lod_config()
    async with await SimulationRunner.from_config(
        config, run_id=RunId("run-lod-parity")
    ) as runner:
        off = await run_with_cognitive_lod_capture(runner, capture=False)
    async with await SimulationRunner.from_config(
        config, run_id=RunId("run-lod-parity")
    ) as runner:
        on = await run_with_cognitive_lod_capture(runner, capture=True)
    off_doc = build_runner_result_document(result=off.result, config=config)
    on_doc = build_runner_result_document(result=on.result, config=config)
    assert off_doc.exact_trajectory_hash == on_doc.exact_trajectory_hash
    assert off_doc.config_fingerprint == on_doc.config_fingerprint
    assert on.report.status == "complete"


@pytest.mark.asyncio
async def test_sink_failure_is_isolated_from_scientific_execution() -> None:
    class _BrokenSink:
        def publish(self, frame: object) -> None:
            raise RuntimeError("payload that must never be logged")

    config = _lod_config()
    runner = await SimulationRunner.from_config(
        config, run_id=RunId("run-lod-broken-sink")
    )
    try:
        runner.set_cognitive_lod_sink(_BrokenSink())
        result = await runner.run()
    finally:
        await runner.aclose()
    assert result.ticks_committed == 3
    assert runner.cognitive_lod_capture_fault == ("capture_sink_failed", 0)
    assert runner.cognitive_lod_capture_fault is not None
    assert runner.cognitive_lod_capture_fault[0] == "capture_sink_failed"


@pytest.mark.asyncio
async def test_prior_start_request_returns_unavailable_after_native_run() -> None:
    config = _lod_config(max_ticks=4)
    runner = await SimulationRunner.from_config(
        config, run_id=RunId("run-lod-prior-start")
    )
    try:
        await runner.run_tick()
        outcome = await run_with_cognitive_lod_capture(runner, capture=True)
    finally:
        await runner.aclose()
    assert outcome.report.status == "unavailable"
    assert outcome.report.reason_code == "runner_already_started"
    assert outcome.result.ticks_committed == 4


@pytest.mark.asyncio
async def test_transitions_do_not_cross_a_captured_evidence_gap() -> None:
    def _crash(
        point: RunnerCrashPoint,
    ) -> Callable[[RunnerCrashPoint, int | None], None]:
        def _hook(seen: RunnerCrashPoint, _ordinal: int | None) -> None:
            if seen is point:
                raise RunnerCrashInjected(seen)

        return _hook

    config = _lod_config(max_ticks=4)
    runner = await SimulationRunner.from_config(
        config,
        run_id=RunId("run-lod-gap"),
        factories=RunnerDependencyFactories(
            pending_finalizations=InMemoryPendingFinalizationRepository()
        ),
    )
    collector = _CognitiveLodCollector()
    try:
        runner.set_cognitive_lod_sink(collector)
        await runner.run_tick()  # tick 0 -> finalized frame
        runner.set_crash_hook(_crash(RunnerCrashPoint.AFTER_OBJECTIVE_COMMIT))
        with pytest.raises(RunnerCrashInjected):
            await runner.run_tick()  # tick 1 committed, never finalized
        runner.set_crash_hook(None)
        receipt = await runner.recover_pending_finalizations()
        assert receipt.status is RunnerAttemptStatus.FINALIZED
        await runner.run_tick()  # tick 2 -> finalized frame after a gap
        result = await runner.run()  # tick 3
    finally:
        await runner.aclose()
    report = collector.build_report(
        runner=runner,
        result=result,
        coverage=CognitiveLodCoverage(
            committed_through_boundary=4, finalized_through_boundary=4
        ),
        fault=runner.cognitive_lod_capture_fault,
    )
    assert report.status == "partial"
    assert report.reason_code == "missing_finalized_frames"
    assert report.captured_ranges == ((0, 1), (2, 4))
    # HIGH at tick 0 and MEDIUM at tick 2 are not adjacent captured ticks.
    assert dict(report.observed_transitions) == {}


@pytest.mark.asyncio
async def test_report_encoding_is_canonical_and_sorted() -> None:
    config = _lod_config()
    runner = await SimulationRunner.from_config(
        config, run_id=RunId("run-lod-encode")
    )
    outcome = await run_with_cognitive_lod_capture(runner, capture=True)
    payload = encode_cognitive_lod_report(outcome.report)
    document = json.loads(payload.decode("utf-8"))
    assert document["schema_version"] == "cognitive-lod-report-v1"
    assert document == outcome.report.to_document()
    assert payload == json.dumps(
        document,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def test_collector_frame_quota_is_inclusive_then_rejects() -> None:
    collector = _CognitiveLodCollector()
    for tick in range(MAX_COGNITIVE_LOD_FRAMES):
        collector.publish(CognitiveLodFinalizedTick(tick, tick + 1, ()))
    with pytest.raises(CognitiveLodCaptureQuotaExceeded):
        collector.publish(
            CognitiveLodFinalizedTick(
                MAX_COGNITIVE_LOD_FRAMES, MAX_COGNITIVE_LOD_FRAMES + 1, ()
            )
        )


def test_collector_owner_row_quota_is_inclusive_then_rejects() -> None:
    first = tuple(
        CognitiveLodOwnerRow(
            AgentId(f"a-{index:06d}"), CognitiveFidelityLevel.HIGH, True
        )
        for index in range(MAX_COGNITIVE_LOD_REPORT_OWNER_ROWS - 40_000)
    )
    second = tuple(
        CognitiveLodOwnerRow(
            AgentId(f"b-{index:06d}"), CognitiveFidelityLevel.LOW, False
        )
        for index in range(40_000)
    )
    collector = _CognitiveLodCollector()
    collector.publish(CognitiveLodFinalizedTick(0, 1, first))
    collector.publish(CognitiveLodFinalizedTick(1, 2, second))
    with pytest.raises(CognitiveLodCaptureQuotaExceeded):
        collector.publish(
            CognitiveLodFinalizedTick(
                2,
                3,
                (
                    CognitiveLodOwnerRow(
                        AgentId("c-1"), CognitiveFidelityLevel.HIGH, True
                    ),
                ),
            )
        )


def test_collector_byte_quota_rejects_without_dropping_prior_frames(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import experiments.cognitive_lod_capture as capture_module

    empty = CognitiveLodFinalizedTick(0, 1, ())
    frame_bytes = len(capture_module._encode_frame(empty))
    monkeypatch.setattr(capture_module, "_FRAME_BYTE_LIMIT", frame_bytes)
    collector = _CognitiveLodCollector()
    collector.publish(empty)
    with pytest.raises(CognitiveLodCaptureQuotaExceeded):
        collector.publish(CognitiveLodFinalizedTick(1, 2, ()))
    assert len(collector.frames) == 1


def test_empty_finalized_tick_still_completes_coverage() -> None:
    class _Runner:
        config_fingerprint = "fp"

    class _Result:
        run_id = RunId("run-lod-empty")
        stop_reason = type("Stop", (), {"value": "max_ticks"})()

    collector = _CognitiveLodCollector()
    collector.publish(CognitiveLodFinalizedTick(0, 1, ()))
    report = collector.build_report(
        runner=_Runner(),  # type: ignore[arg-type]
        result=_Result(),  # type: ignore[arg-type]
        coverage=CognitiveLodCoverage(1, 1),
        fault=None,
    )
    assert report.status == "complete"
    assert report.frame_count == 1
    assert report.owner_row_count == 0
    assert report.captured_ranges == ((0, 1),)


@pytest.mark.asyncio
async def test_duplicate_capture_sink_registration_fails_closed() -> None:
    config = _lod_config()
    runner = await SimulationRunner.from_config(
        config, run_id=RunId("run-lod-dup-sink")
    )
    try:
        runner.set_cognitive_lod_sink(_CognitiveLodCollector())
        with pytest.raises(RunnerConstructionError):
            runner.set_cognitive_lod_sink(_CognitiveLodCollector())
    finally:
        await runner.aclose()


@pytest.mark.asyncio
async def test_capture_request_with_existing_sink_is_unavailable() -> None:
    config = _lod_config()
    runner = await SimulationRunner.from_config(
        config, run_id=RunId("run-lod-sink-taken")
    )
    runner.set_cognitive_lod_sink(_CognitiveLodCollector())
    outcome = await run_with_cognitive_lod_capture(runner, capture=True)
    assert outcome.report.status == "unavailable"
    assert outcome.report.reason_code == "sink_registration_failed"
    assert outcome.result.ticks_committed == 3


def test_finalized_tick_rejects_duplicate_or_unsorted_owner_rows() -> None:
    first = CognitiveLodOwnerRow(AgentId("b"), CognitiveFidelityLevel.HIGH, True)
    second = CognitiveLodOwnerRow(AgentId("a"), CognitiveFidelityLevel.LOW, True)
    with pytest.raises(ValueError):
        CognitiveLodFinalizedTick(0, 1, (first, second))
    with pytest.raises(ValueError):
        CognitiveLodFinalizedTick(0, 1, (first, first))


@pytest.mark.asyncio
async def test_dead_owner_finalizes_an_empty_frame() -> None:
    from tests.simulation_helpers import alive_body
    from world.models import LifeStatus
    from world.values import Health

    base = _config()
    dead = replace(alive_body(), life_status=LifeStatus.DEAD, health=Health(0))
    config = replace(
        base,
        scenario=replace(base.scenario, bodies=(dead,)),
        stop_policy=RunnerStopPolicy(max_ticks=1),
        cognitive_lod=CognitiveLodSpec(
            default_schedule=(
                CognitiveLodTransition(0, CognitiveFidelityLevel.LOW),
            )
        ),
    )
    runner = await SimulationRunner.from_config(
        config, run_id=RunId("run-lod-dead")
    )
    outcome = await run_with_cognitive_lod_capture(runner, capture=True)
    assert outcome.result.ticks_committed == 1
    assert outcome.report.status == "complete"
    assert outcome.report.frame_count == 1
    assert outcome.report.owner_row_count == 0
    assert outcome.report.captured_ranges == ((0, 1),)
