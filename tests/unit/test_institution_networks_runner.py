# mypy: ignore-errors
"""Institution-network capture parity against scientific-institutions fixture."""

from __future__ import annotations

import dataclasses

import pytest

from experiments.catalog import experiment_scientific_institutions
from experiments.institution_networks_capture import (
    run_with_institution_network_capture,
)
from simulation.engine import WorldEngine
from simulation.models import RunId
from simulation.runner import RunnerDependencyFactories, SimulationRunner
from simulation.runner_models import MortalityMode
from tests.unit.test_scientific_institutions_scenario import _base

pytestmark = pytest.mark.unit

_RUN = "run-inet-capture"


def _combined_config(*, max_ticks: int = 96):
    definition = experiment_scientific_institutions(_base(), max_ticks=max_ticks)
    conditions = {
        condition.condition_id: condition.runner_config
        for condition in definition.conditions
    }
    return conditions["institutions-combined-v56"]


@pytest.mark.asyncio
async def test_capture_off_on_parity_and_baselines() -> None:
    config = _combined_config()
    off_runner = await SimulationRunner.from_config(
        config,
        run_id=RunId(_RUN + "-off"),
        factories=RunnerDependencyFactories(),
    )
    async with off_runner:
        off = await run_with_institution_network_capture(off_runner, capture=False)
    assert off.status == "disabled"
    assert off.report is None

    on_runner = await SimulationRunner.from_config(
        config,
        run_id=RunId(_RUN + "-on"),
        factories=RunnerDependencyFactories(),
    )
    async with on_runner:
        on = await run_with_institution_network_capture(on_runner, capture=True)
    assert on.status in {"captured", "partial", "unavailable"}
    assert on.result.ticks_committed == off.result.ticks_committed == 96
    assert on.result.stop_reason == off.result.stop_reason
    assert on.result.objective_state_hash == off.result.objective_state_hash
    assert on.result.cognition_counters == off.result.cognition_counters
    if on.report is not None:
        assert on.report.selected_baseline_end in {64, 96, None}
        if on.report.selected_baseline_end is not None:
            assert on.report.selected_baseline_end == 96
            rejected_ends = {
                row["baseline_end"] for row in on.report.rejected_baselines
            }
            assert rejected_ends <= {64, 96}


@pytest.mark.asyncio
async def test_disabled_capture_skips_boundary_export(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = _combined_config(max_ticks=96)
    runner = await SimulationRunner.from_config(
        config,
        run_id=RunId(_RUN + "-skip"),
        factories=RunnerDependencyFactories(),
    )

    async def _boom(self, *args, **kwargs):
        raise AssertionError("disabled capture must not export boundary")

    monkeypatch.setattr(
        SimulationRunner,
        "export_institution_network_boundary",
        _boom,
    )
    async with runner:
        captured = await run_with_institution_network_capture(runner, capture=False)
    assert captured.status == "disabled"


@pytest.mark.asyncio
async def test_capture_forbids_full_history_export(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = _combined_config(max_ticks=96)

    def _forbid_export_events(self: WorldEngine) -> None:
        raise AssertionError("capture must not call export_events()")

    monkeypatch.setattr(WorldEngine, "export_events", _forbid_export_events)
    runner = await SimulationRunner.from_config(
        config,
        run_id=RunId(_RUN + "-no-history"),
        factories=RunnerDependencyFactories(),
    )
    async with runner:
        captured = await run_with_institution_network_capture(runner, capture=True)
    assert captured.status in {"captured", "partial", "unavailable"}


@pytest.mark.asyncio
async def test_injected_report_failure_preserves_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = _combined_config(max_ticks=96)
    runner = await SimulationRunner.from_config(
        config,
        run_id=RunId(_RUN + "-report-fail"),
        factories=RunnerDependencyFactories(),
    )

    def _boom(*args, **kwargs):
        raise RuntimeError("encode_failed")

    monkeypatch.setattr(
        "experiments.institution_networks_capture.build_institution_network_report",
        _boom,
    )
    async with runner:
        captured = await run_with_institution_network_capture(runner, capture=True)
    assert captured.status == "unavailable"
    assert captured.report is None
    assert captured.result.ticks_committed == 96


@pytest.mark.asyncio
async def test_orgs_off_is_unsupported() -> None:
    config = dataclasses.replace(
        _combined_config(max_ticks=96),
        mortality_mode=MortalityMode.DISABLED,
    )
    flags = dataclasses.replace(config.v4_capability_flags, organizations=False)
    config = dataclasses.replace(config, v4_capability_flags=flags)
    runner = await SimulationRunner.from_config(
        config,
        run_id=RunId(_RUN + "-unsupported"),
        factories=RunnerDependencyFactories(),
    )
    async with runner:
        captured = await run_with_institution_network_capture(runner, capture=True)
    assert captured.status == "unsupported"
    assert captured.report is None
