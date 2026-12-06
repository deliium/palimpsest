# mypy: ignore-errors
"""Real finalized-boundary capture smoke for comparison evidence."""

from __future__ import annotations

import pytest

from experiments.observer_comparison_capture import (
    run_with_observer_comparison_capture,
)
from simulation.models import RunId
from simulation.runner import RunnerDependencyFactories, SimulationRunner
from tests.unit.test_resilience_capture import _v63_config

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_capture_on_and_off_share_objective_result() -> None:
    config_on = _v63_config(max_ticks=3)
    config_off = _v63_config(max_ticks=3)
    async with await SimulationRunner.from_config(
        config_on,
        run_id=RunId("run-comparison-on"),
        factories=RunnerDependencyFactories(),
    ) as runner_on:
        captured = await run_with_observer_comparison_capture(runner_on, capture=True)
    async with await SimulationRunner.from_config(
        config_off,
        run_id=RunId("run-comparison-off"),
        factories=RunnerDependencyFactories(),
    ) as runner_off:
        ordinary = await run_with_observer_comparison_capture(runner_off, capture=False)

    assert ordinary.status == "disabled"
    assert captured.status in {"captured", "sealed"}
    assert captured.evidence is not None
    assert captured.evidence.head_boundary == 3
    assert len(captured.evidence.frames) == 4
    assert captured.result.objective_state_hash == ordinary.result.objective_state_hash
