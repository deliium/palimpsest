"""Detached attribution cells. These can neither qualify nor veto a tier."""

from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from time import perf_counter
from typing import Any

from experiments.coordinator import materialize_assignments
from experiments.disaster_scenario import (
    bind_disasters_experiment_runner,
    disasters_arbiter,
    disasters_scenario,
)
from experiments.infrastructure_networks_scenario import (
    infrastructure_networks_scenario,
)
from experiments.scientific_institutions_scenario import (
    scientific_institutions_scenario,
)
from experiments.supply_chain_scenario import supply_chain_scenario
from infrastructure.database import create_database_resources
from infrastructure.settings import load_runtime_settings
from memory.models import (
    MemoryEmbedding,
    MemoryMutationBatch,
    MemoryQueryContext,
    MemoryQueryFilters,
    MemoryRetrieveRequest,
    MemoryScope,
)
from memory.service import InMemoryMemoryService
from persistence import create_memory_service
from simulation.runner import SimulationRunner
from simulation.runner_models import SimulationRunnerConfig
from simulation.runner_serialization import runner_config_fingerprint
from tests.benchmarks.v3_profiling import SqlCounter
from tests.benchmarks.v4_population_parity import canonical_json, detached_digest
from tests.fakes.resilience_disaster_fixture import (
    drought_schedule_entry,
    drought_stock_base,
)
from tests.integration.test_episodic_memory_pgvector import (
    _policy,
    _prepare_run,
    _trace,
)
from tests.unit.test_infrastructure_experiment import _base as infrastructure_base
from tests.unit.test_scientific_institutions_scenario import _base as institutions_base
from tests.unit.test_supply_chain_mechanics import _v56_config as supply_base

# The imported helper fixtures are untyped; bind them through typed aliases.
_supply_base: Callable[[], SimulationRunnerConfig] = supply_base
_institutions_base: Callable[[], SimulationRunnerConfig] = institutions_base


async def memory_retrieval(traces: int) -> dict[str, Any]:
    if traces not in (128, 512):
        raise ValueError("unsupported_population_memory_size")
    url = os.environ["PALIMPSEST_TEST_DATABASE_URL"]
    resources = create_database_resources(
        load_runtime_settings(env_file=False, database_url=url, test_database_url=url)
    )
    from agents.models import AgentId
    from memory.models import MemoryRunId

    try:
        run_id = await _prepare_run(resources)
        policy = _policy(semantic=True)
        scope = MemoryScope(run_id=MemoryRunId(run_id), owner_id=AgentId("agent-1"))
        sql = create_memory_service(
            scope=scope,
            session_factory=resources.session_factory,
            scoring_policy=policy,
            max_candidates=4096,
        )
        reference = InMemoryMemoryService(scope)
        near = MemoryEmbedding(vector=(1.0, 0.0), model="fake", version="1")
        far = MemoryEmbedding(vector=(0.0, 1.0), model="fake", version="1")
        for start in range(0, traces, 128):
            batch = MemoryMutationBatch(
                writes=tuple(
                    _trace(
                        memory_id=f"memory-{index:04d}",
                        owner_id="agent-1",
                        tick=index,
                        embedding=near if index == traces - 1 else far,
                    )
                    for index in range(start, min(start + 128, traces))
                )
            )
            await sql.apply(batch)
            await reference.apply(batch)
        request = MemoryRetrieveRequest(
            current_tick=traces,
            scoring_policy=policy,
            filters=MemoryQueryFilters(),
            context=MemoryQueryContext(),
            query_embedding=near,
            limit=8,
        )
        times: dict[str, list[float]] = {"memory": [], "postgresql_pgvector": []}
        ordered_digest = None
        with SqlCounter(resources.engine) as counts:
            for _ in range(33):
                results = []
                for name, service in (
                    ("memory", reference),
                    ("postgresql_pgvector", sql),
                ):
                    began = perf_counter()
                    result = await service.retrieve(request)
                    times[name].append((perf_counter() - began) * 1000)
                    results.append(
                        tuple(
                            (hit.trace.memory_id.value, hit.score)
                            for hit in result.hits
                        )
                    )
                if (
                    results[0] != results[1]
                    or len(results[0]) != request.limit
                    or results[0][0] != (f"memory-{traces - 1:04d}", 1.0)
                ):
                    raise ValueError("population_pgvector_ranking_mismatch")
                checksum = detached_digest(results[0])
                if ordered_digest is not None and checksum != ordered_digest:
                    raise ValueError("population_pgvector_repeat_mismatch")
                ordered_digest = checksum
        return {
            "status": "verified",
            "traces": traces,
            "query_candidates_maximum": 4096,
            "hits": request.limit,
            "ordered_score_digest": ordered_digest,
            "cold_ms": {key: value[0] for key, value in times.items()},
            "warm_ms": {key: value[1:] for key, value in times.items()},
            "sql_statements": counts.calls,
        }
    finally:
        await resources.engine.dispose()


async def fixture_attribution() -> dict[str, Any]:
    definitions = (
        (supply_chain_scenario(replace(_supply_base(), seed=23)), "supply-chain-on"),
        (
            infrastructure_networks_scenario(replace(infrastructure_base(), seed=23)),
            "infra-treatment",
        ),
        (
            scientific_institutions_scenario(replace(_institutions_base(), seed=23)),
            "institutions-combined-v56",
        ),
        (
            disasters_scenario(
                replace(drought_stock_base(), seed=23),
                treatment_entry=drought_schedule_entry(),
            ),
            None,
        ),
    )
    observations: dict[str, Any] = {}
    for definition, condition in definitions:
        assignments = materialize_assignments(definition)
        assignment = (
            next(row for row in assignments if row.condition_id == condition)
            if condition is not None
            else next(
                row
                for row in assignments
                if row.runner_config.disasters is not None
                and row.runner_config.disasters.schedule
            )
        )
        config = assignment.runner_config
        runner = await SimulationRunner.from_config(config, run_id=assignment.run_id)
        try:
            if condition is None:
                runner.set_intervention_arbiter(
                    disasters_arbiter(
                        assignment.condition_id, config, run_id=assignment.run_id
                    )
                )
                bind_disasters_experiment_runner(runner, config)
            start = perf_counter()
            result = await runner.run()
            observations[definition.experiment_id] = {
                "condition": assignment.condition_id,
                "seed": config.seed,
                "native_horizon": config.stop_policy.max_ticks,
                "ticks": result.ticks_committed,
                "stop_reason": result.stop_reason.value,
                "wall_ms": (perf_counter() - start) * 1000,
                "config_fingerprint": runner_config_fingerprint(config),
                "event_count": len(runner.engine.export_events().events),
            }
        finally:
            await runner.aclose()
    return {"status": "measured", "conditions": observations}


def main() -> int:
    if len(sys.argv) != 3:
        return 2
    command, path = sys.argv[1:]
    if command == "fixtures":
        result = asyncio.run(fixture_attribution())
    elif command in ("128", "512"):
        result = asyncio.run(memory_retrieval(int(command)))
    else:
        return 2
    with Path(path).open("xb") as stream:
        stream.write(canonical_json(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
