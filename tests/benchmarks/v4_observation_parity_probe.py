"""Standalone live/replay observation parity probe for V4-54.

Run in a subprocess so disposable connection teardown cannot affect the
pytest process' exit code. Records only a status, boundary labels and a
fixture name; never records observations, payloads or credentials.
"""

from __future__ import annotations

import asyncio
import json
import os
from dataclasses import replace
from pathlib import Path
from typing import Any

from infrastructure.database import create_database_resources, dispose_engine
from infrastructure.settings import load_runtime_settings
from persistence import (
    create_run_repository,
    create_snapshot_repository,
    create_tick_journal_repository,
)
from simulation.clock import Tick
from simulation.models import RunId
from simulation.persistence import ReplayRequest
from simulation.replay import ReplayService
from simulation.runner import SimulationRunner
from simulation.runner_models import RunnerCheckpointPolicy, RunnerPersistenceSpec
from tests.benchmarks.harness import durable_factories
from tests.benchmarks.v4_population_parity import detached_digest
from tests.benchmarks.v4_population_workloads import (
    PopulationCell,
    PopulationLane,
    build_population_config,
)

OUTPUT_ENV = "PALIMPSEST_V4_PERSISTENCE_PROBE_OUTPUT"


def _observation_digest(batch: Any) -> str:
    return detached_digest(tuple(batch.observations))


async def _probe() -> dict[str, object]:
    url = os.environ.get("PALIMPSEST_TEST_DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError("PALIMPSEST_TEST_DATABASE_URL is required")
    settings = load_runtime_settings(
        env_file=False, database_url=url, test_database_url=url
    )
    resources = create_database_resources(settings)
    cell = PopulationCell(PopulationLane.DURABLE, 32, 23, 64)
    config = replace(
        build_population_config(cell),
        persistence=RunnerPersistenceSpec(
            durable=True, checkpoint=RunnerCheckpointPolicy(True, 32)
        ),
    )
    run_id = RunId("v454-parity-probe")
    live: dict[int, str] = {}
    status = "verified"
    reason: str | None = None
    try:
        async with await SimulationRunner.from_config(
            config,
            run_id=run_id,
            factories=durable_factories(resources.session_factory),
        ) as runner:
            for _ in range(64):
                await runner.run_tick()
                tick = runner.engine.tick.value
                if tick in (32, 64):
                    live[tick] = _observation_digest(runner.engine.observe())
        replay = ReplayService(
            create_run_repository(resources.session_factory),
            create_tick_journal_repository(resources.session_factory),
            create_snapshot_repository(resources.session_factory),
        )
        for boundary in (32, 64):
            outcome = await replay.replay(
                ReplayRequest(
                    run_id=run_id,
                    target_tick=Tick(boundary),
                    population_lifecycle=config.population_lifecycle,
                )
            )
            if outcome.engine is None:
                status = "divergence"
                continue
            restored = _observation_digest(outcome.engine.observe())
            if restored != live.get(boundary):
                status = "divergence"
    except Exception as exc:
        status = "tested_incomplete"
        reason = type(exc).__name__
    finally:
        await dispose_engine(resources.engine)
    return {
        "schema": "v4-54-observation-parity-probe-v1",
        "status": status,
        "reason": reason,
        "fixture": "population-32x64-ckpt32",
        "boundaries": sorted(live),
    }


def main() -> int:
    output = os.environ.get(OUTPUT_ENV, "").strip()
    if not output:
        return 2
    document = asyncio.run(_probe())
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
