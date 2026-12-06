# mypy: ignore-errors
"""Durable comparison publication over a real finalized run."""

from __future__ import annotations

import pytest
from tests.unit.test_resilience_capture import _v63_config

from experiments.observer_comparison_capture import (
    run_with_observer_comparison_capture,
)
from experiments.observer_comparison_publication import publish_observer_comparison
from persistence.observer_comparison_filesystem import (
    FilesystemComparisonPublisher,
    FilesystemComparisonReader,
)
from simulation.models import RunId
from simulation.observer_comparison import ComparisonView
from simulation.runner import RunnerDependencyFactories, SimulationRunner

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_real_capture_publishes_both_view_projections(tmp_path) -> None:
    config = _v63_config(max_ticks=3)
    async with await SimulationRunner.from_config(
        config,
        run_id=RunId("run-comparison-integration"),
        factories=RunnerDependencyFactories(),
    ) as runner:
        captured = await run_with_observer_comparison_capture(runner, capture=True)
    assert captured.evidence is not None
    publisher = FilesystemComparisonPublisher(tmp_path)
    objective, researcher = publish_observer_comparison(
        evidence=captured.evidence,
        port=publisher,
        created_at_utc="2026-12-05T00:00:00+00:00",
    )
    reader = FilesystemComparisonReader(tmp_path)
    assert (
        reader.latest(captured.evidence.run_id, ComparisonView.OBJECTIVE).revision
        == objective.revision
    )
    assert (
        reader.latest(captured.evidence.run_id, ComparisonView.RESEARCHER).revision
        == researcher.revision
    )
    assert objective.revision != researcher.revision
