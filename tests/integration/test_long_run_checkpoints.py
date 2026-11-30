"""Durable checkpoint cadence + long-run preset proofs (PostgreSQL)."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import replace
from pathlib import Path

import pytest
from tests.benchmarks.harness import (
    CheckpointCadenceMetrics,
    build_scale_config,
    count_snapshots,
    durable_factories,
    measure_checkpoint_cadence_variants,
    unique_run_id,
)

from infrastructure.database import DatabaseResources
from persistence import (
    create_run_repository,
    create_snapshot_repository,
    create_tick_journal_repository,
)
from simulation.clock import Tick
from simulation.replay import ReplayService, scene_at_tick
from simulation.runner import SimulationRunner
from simulation.runner_models import (
    LONG_RUN_CHECKPOINT_CADENCE_100,
    RunnerCheckpointPolicy,
    RunnerPersistenceSpec,
    long_run_persistence_spec,
)

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_checkpoint_disabled_remains_default_short_run(
    database_resources: DatabaseResources,
) -> None:
    config = build_scale_config(max_ticks=30, checkpoint_cadence=None)
    assert config.persistence.checkpoint.enabled is False
    assert config.persistence.checkpoint.cadence_ticks is None
    run_id = unique_run_id("ckpt-off")
    async with await SimulationRunner.from_config(
        config,
        run_id=run_id,
        factories=durable_factories(database_resources.session_factory),
    ) as runner:
        result = await runner.run()
    assert result.ticks_committed == 30
    snapshots = await count_snapshots(database_resources.session_factory, run_id)
    assert snapshots == 1  # bootstrap only


@pytest.mark.asyncio
async def test_long_run_preset_writes_snapshots_at_cadence(
    database_resources: DatabaseResources,
    caplog: pytest.LogCaptureFixture,
) -> None:
    cadence = LONG_RUN_CHECKPOINT_CADENCE_100
    max_ticks = 250
    config = replace(
        build_scale_config(max_ticks=max_ticks, checkpoint_cadence=None),
        persistence=long_run_persistence_spec(cadence_ticks=cadence),
    )
    assert config.persistence.checkpoint.enabled is True
    assert config.persistence.checkpoint.cadence_ticks == cadence
    run_id = unique_run_id("ckpt-on")
    with caplog.at_level(logging.INFO, logger="simulation.runner"):
        async with await SimulationRunner.from_config(
            config,
            run_id=run_id,
            factories=durable_factories(database_resources.session_factory),
        ) as runner:
            result = await runner.run()
    assert result.ticks_committed == max_ticks
    snapshots = await count_snapshots(database_resources.session_factory, run_id)
    # bootstrap + one snapshot per cadence hit
    assert snapshots == 1 + (max_ticks // cadence)
    messages = " ".join(record.getMessage() for record in caplog.records)
    assert "runner_checkpoint_committed" in messages


@pytest.mark.asyncio
async def test_cadence_seek_matches_fold_from_earlier_snapshot(
    database_resources: DatabaseResources,
    caplog: pytest.LogCaptureFixture,
) -> None:
    max_ticks = 200
    cadence = 50
    config = build_scale_config(max_ticks=max_ticks, checkpoint_cadence=cadence)
    run_id = unique_run_id("ckpt-seek")
    async with await SimulationRunner.from_config(
        config,
        run_id=run_id,
        factories=durable_factories(database_resources.session_factory),
    ) as runner:
        await runner.run()

    session_factory = database_resources.session_factory
    runs = create_run_repository(session_factory)
    journal = create_tick_journal_repository(session_factory)
    snapshots = create_snapshot_repository(session_factory)
    replay = ReplayService(runs, journal, snapshots)

    target = Tick(175)
    with caplog.at_level(logging.DEBUG, logger="simulation.replay"):
        history = await scene_at_tick(replay, run_id, target_tick=target)
    assert history.scene.tick == target.value

    nearest = await snapshots.get_latest_at_or_before(run_id, target)
    assert nearest is not None
    assert nearest.next_tick.value == 150

    messages = " ".join(record.getMessage() for record in caplog.records)
    assert "seek_snapshot_selected" in messages
    assert f"target_tick={target.value}" in messages
    assert "snapshot_next_tick=150" in messages

    again = await scene_at_tick(replay, run_id, target_tick=target)
    assert len(again.events) == len(history.events)
    assert again.scene.tick == history.scene.tick
    # Cadence-assisted seek must fold fewer commits than bootstrap-only would.
    assert nearest.next_tick.value > 0


def test_runner_checkpoint_policy_rejects_cadence_without_durable() -> None:
    with pytest.raises(ValueError, match="checkpoints require durable"):
        RunnerPersistenceSpec(
            durable=False,
            checkpoint=RunnerCheckpointPolicy(enabled=True, cadence_ticks=100),
        )


@pytest.mark.scale
@pytest.mark.asyncio
async def test_checkpoint_cadences_measure_identical_histories(
    database_resources: DatabaseResources,
) -> None:
    rows = await measure_checkpoint_cadence_variants(
        database_resources,
        max_ticks=600,
        cadences=(None, 32, 100),
    )
    assert len({row.projection_hash for row in rows}) == 1
    assert len({row.events for row in rows}) == 1
    assert len({row.ticks for row in rows}) == 1
    assert all(row.snapshot_serialization_ms >= 0.0 for row in rows)
    by_cadence = {row.cadence: row for row in rows}
    assert by_cadence[None].snapshots == 1
    assert by_cadence[32].snapshots == 1 + 600 // 32
    assert by_cadence[100].snapshots == 1 + 600 // 100
    _write_cadence_artifact(rows, max_ticks=600)


def _write_cadence_artifact(
    rows: tuple[CheckpointCadenceMetrics, ...], *, max_ticks: int
) -> None:
    """Write a metadata-only checkpoint-cadence measurement artifact."""
    root = Path(
        os.environ.get("PALIMPSEST_SCALE_BENCH_OUTPUT", "/tmp/opencode/v3-43-scale")
    )
    target = root / "task9-cadence" / "checkpoint-cadence.json"
    candidates = [row for row in rows if row.cadence is not None]
    recommended = min(candidates, key=lambda row: row.seek_ms)
    document = {
        "schema": "v3-checkpoint-cadence-v1",
        "max_ticks": max_ticks,
        "projection_hash_count": len({row.projection_hash for row in rows}),
        "rows": [
            {
                "cadence": row.cadence,
                "ticks": row.ticks,
                "events": row.events,
                "snapshots": row.snapshots,
                "run_ms": round(row.run_ms, 3),
                "snapshot_read_ms": round(row.snapshot_read_ms, 3),
                "snapshot_serialization_ms": round(row.snapshot_serialization_ms, 3),
                "seek_ms": round(row.seek_ms, 3),
            }
            for row in rows
        ],
        "recommendation": {
            "cadence_ticks": recommended.cadence,
            "metric": "lowest measured seek_ms among tested candidates",
            "default_changed": False,
        },
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.tmp-{os.getpid()}")
    temporary.write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    os.replace(temporary, target)
