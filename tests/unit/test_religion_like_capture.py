"""Capture lifecycle and failure isolation for religion-like analysis."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

import experiments.religion_like_systems_capture as capture_module
from experiments.reference_scenario import build_reference_scenario
from experiments.religion_like_systems_capture import (
    run_with_religion_like_systems_capture,
)
from simulation.models import RunId
from simulation.religion_like_evidence import (
    ReligionLikeProfile,
    ReligionLikeSelector,
    ReligionLikeStudy,
)
from simulation.runner import SimulationRunner

pytestmark = pytest.mark.unit


def _study() -> ReligionLikeStudy:
    return ReligionLikeStudy(
        selectors=(
            ReligionLikeSelector("myth", "myths", ("a" * 64,)),
            ReligionLikeSelector(
                "rite",
                "rituals",
                ("timed_gathering", "wait", None, "day", "none", None),
            ),
            ReligionLikeSelector(
                "norm", "norms", ("return_transfer", "give_back", None, None)
            ),
            ReligionLikeSelector(
                "symbol",
                "symbols",
                ("attributive", "red", "stone", "location"),
            ),
        ),
        profiles=(
            ReligionLikeProfile(
                "p",
                ("myth", "rite", "norm", "symbol"),
                ("myths", "rituals", "norms", "symbols"),
                4,
                1,
                2,
                ("myths", "symbols"),
            ),
        ),
    )


async def _reference_runner(
    run_id: str, *, max_ticks: int | None = None
) -> SimulationRunner:
    bundle = build_reference_scenario()
    config = bundle.config
    if max_ticks is not None:
        config = replace(
            config,
            stop_policy=replace(
                config.stop_policy, max_ticks=max_ticks
            ),
        )
    runner = await SimulationRunner.from_config(config, run_id=RunId(run_id))
    runner.set_intervention_arbiter(bundle.arbiter)
    return runner


@pytest.mark.asyncio
async def test_capture_off_runs_once_without_reading_study() -> None:
    runner = await _reference_runner("run-religion-off")
    async with runner:
        result = await run_with_religion_like_systems_capture(
            runner, capture=False, study=object()  # type: ignore[arg-type]
        )
    assert result.status == "disabled"
    assert result.reason_code == "capture_disabled"
    assert result.report is None
    assert result.result.ticks_committed == 48


@pytest.mark.asyncio
async def test_invalid_study_is_rejected_before_running() -> None:
    runner = await _reference_runner("run-religion-invalid")
    async with runner:
        with pytest.raises(ValueError):
            await run_with_religion_like_systems_capture(
                runner, capture=True, study=None
            )
        with pytest.raises(TypeError):
            await run_with_religion_like_systems_capture(
                runner, capture=True, study=object()  # type: ignore[arg-type]
            )
        assert runner.ticks_committed == 0


@pytest.mark.asyncio
async def test_unsupported_runner_falls_back_to_ordinary_run() -> None:
    runner = await _reference_runner("run-religion-unsupported", max_ticks=16)
    async with runner:
        result = await run_with_religion_like_systems_capture(
            runner, capture=True, study=_study()
        )
    assert result.status == "unsupported"
    assert result.reason_code == "horizon_unsupported"
    assert result.result.ticks_committed == 16


@pytest.mark.asyncio
async def test_baseline_export_failure_seals_without_changing_science(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def boom(self: SimulationRunner, *, study: Any) -> Any:
        raise RuntimeError("private detail must not leak")

    monkeypatch.setattr(
        SimulationRunner, "export_religion_like_boundary", boom
    )
    runner = await _reference_runner("run-religion-baseline-failure")
    async with runner:
        result = await run_with_religion_like_systems_capture(
            runner, capture=True, study=_study()
        )
    assert result.status == "unavailable"
    assert result.reason_code == "capture_failed"
    assert result.report is None
    assert result.result.ticks_committed == 48


@pytest.mark.asyncio
async def test_quota_seal_keeps_scientific_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        capture_module, "MAX_RELIGION_LIKE_ATOMIC_ROWS", 0
    )
    runner = await _reference_runner("run-religion-quota")
    async with runner:
        result = await run_with_religion_like_systems_capture(
            runner, capture=True, study=_study()
        )
    assert result.status == "unavailable"
    assert result.reason_code == "capture_cap"
    assert result.result.ticks_committed == 48


@pytest.mark.asyncio
async def test_report_failure_returns_same_scientific_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import analysis.religion_like_systems as systems

    def boom(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("private detail must not leak")

    monkeypatch.setattr(
        systems, "build_religion_like_systems_report", boom
    )
    runner = await _reference_runner("run-religion-report-failure")
    async with runner:
        result = await run_with_religion_like_systems_capture(
            runner, capture=True, study=_study()
        )
    assert result.status == "report_error"
    assert result.reason_code == "report_failed"
    assert result.report is None
    assert result.result.ticks_committed == 48


@pytest.mark.asyncio
async def test_capture_available_with_one_window_and_trailing_ticks() -> None:
    runner = await _reference_runner("run-religion-available")
    async with runner:
        result = await run_with_religion_like_systems_capture(
            runner, capture=True, study=_study()
        )
    assert result.status == "available"
    assert result.report is not None
    report = result.report
    assert len(report.profile_windows) == 1
    assert report.trailing_ticks == 16
    assert report.profile_windows[0].outcome == "insufficient_coverage"
    assert result.result.ticks_committed == 48
