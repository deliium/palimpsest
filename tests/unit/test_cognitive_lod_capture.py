"""Finalized cognitive-fidelity capture, coverage, and failure isolation."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from agents.cognition.fidelity import CognitiveFidelityLevel
from experiments.cognitive_lod_capture import (
    encode_cognitive_lod_report,
    run_with_cognitive_lod_capture,
)
from simulation.cognitive_lod import CognitiveLodSpec, CognitiveLodTransition
from simulation.models import RunId
from simulation.runner import SimulationRunner
from simulation.runner_models import RunnerStopPolicy
from simulation.runner_serialization import build_runner_result_document
from tests.unit.test_simulation_runner_e2e import _config


def _lod_config(*, max_ticks: int = 3):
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
        runner.set_cognitive_lod_sink(_BrokenSink())  # type: ignore[arg-type]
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
