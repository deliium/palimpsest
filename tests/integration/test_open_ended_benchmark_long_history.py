"""Integration smoke for the V4-67 long-history composition."""

from __future__ import annotations

from dataclasses import replace

import pytest
from tests.unit.open_ended_helpers import assignment

from experiments.open_ended_benchmark_execution import (
    execute_open_ended_assignment,
    verify_objective_twin,
)
from experiments.open_ended_benchmark_long_history import (
    SMOKE_HORIZON_TICKS,
    extractors,
    resolve_history_config,
)
from experiments.open_ended_benchmark_models import OpenEndedCheckStatus
from experiments.open_ended_benchmark_suite import get_case

pytestmark = pytest.mark.integration


async def test_long_history_smoke_replays_and_rejects_short_coverage() -> None:
    case = get_case("open-ended-history")
    assert [variant.variant_id for variant in case.variants] == ["autonomous"]
    base_assignment = assignment("open-ended-history", "autonomous")
    smoke_assignment = replace(base_assignment, horizon_ticks=SMOKE_HORIZON_TICKS)
    config = resolve_history_config(
        seed=smoke_assignment.seed, horizon_ticks=SMOKE_HORIZON_TICKS
    )
    assert config.experiment is None
    assert config.regions_migration is not None
    assert len(config.regions_migration.regions) >= 2

    first = await execute_open_ended_assignment(smoke_assignment, config)
    second = await execute_open_ended_assignment(smoke_assignment, config)
    verify_objective_twin(first, second)
    assert first.ticks_committed == SMOKE_HORIZON_TICKS
    assert first.boundaries
    assert len(first.boundaries) == SMOKE_HORIZON_TICKS + 1

    horizon = extractors()["open-ended-history-horizon"]
    receipt = horizon(first)
    assert receipt.status is OpenEndedCheckStatus.FAIL
    assert receipt.reason_code == "horizon_or_replay_short"
