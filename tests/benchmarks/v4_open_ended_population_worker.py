"""Supervised child for one V4-67 population measurement cell.

The worker only builds an ordinary runner from a frozen config, samples public
committed boundaries, and verifies durable replay. It never mutates the runner
after observation, never feeds evidence back into cognition and never reads
private world storage.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import resource
import sys
from collections import Counter
from collections.abc import Iterator
from contextlib import AsyncExitStack, ExitStack, contextmanager
from functools import wraps
from pathlib import Path
from time import perf_counter
from typing import Any
from unittest.mock import patch

from sqlalchemy import text

from agents.cognition.fidelity import CognitiveFidelityDirective
from agents.cognition.routine_policies import RoutineDirective
from api.durable_runner import make_durable_runner_factory
from infrastructure.database import DatabaseResources, create_database_resources
from infrastructure.logging import configure_logging
from infrastructure.settings import LogLevel, load_runtime_settings, load_settings
from persistence import (
    create_pending_finalization_repository,
    create_run_control_repository,
    create_run_repository,
    create_snapshot_repository,
    create_tick_journal_repository,
)
from simulation.agent_runtime import (
    AgentRuntime,
    AgentStepResult,
    PreparedObservation,
)
from simulation.clock import Tick
from simulation.cognition_trace import (
    CognitionTraceRepository,
    InMemoryCognitionTraceRepository,
)
from simulation.engine import WorldEngine
from simulation.lifecycle import TickResult, TickToken
from simulation.models import RunId
from simulation.persistence import ReplayRequest, ReplayStatus
from simulation.replay import ReplayService
from simulation.run_control import (
    ConfigAvailability,
    RunControlRecord,
    RunLifecycleState,
)
from simulation.runner import RunnerDependencyFactories, SimulationRunner
from simulation.runner_models import (
    RunnerAttemptReceipt,
    RunnerAttemptStatus,
    RunnerStopReasonCode,
)
from simulation.runner_serialization import (
    decode_runner_config,
    encode_runner_config,
    objective_projection_hash,
)
from simulation.serialization import encode_domain
from tests.benchmarks.v3_supervisor import write_heartbeat
from tests.benchmarks.v4_open_ended_population import (
    ATTEMPT_SCHEMA,
    POPULATION_SEEDS,
    REPLAY_BOUNDARIES,
    REQUEST_SCHEMA,
    WARMUP_TICKS,
    WORKER_SCHEMA,
    PopulationMeasurementCell,
    build_measurement_config,
)
from tests.benchmarks.v4_population_parity import (
    canonical_json,
    detached_digest,
    digest,
)
from tests.benchmarks.v4_population_profiling import nearest_rank
from world.events import (
    AgentCreated,
    CraftStarted,
    Died,
    Drunk,
    Eaten,
    ExchangeCompleted,
    Fled,
    Given,
    ItemCrafted,
    Moved,
    ResourceHarvested,
    Transported,
)
from world.models import LifeStatus
from world.observations import Observation

_LOG = logging.getLogger(__name__)
_EVENT_GROUPS = {
    "movement": (Moved, Transported, Fled),
    "consumption": (Eaten, Drunk),
    "exchange": (ExchangeCompleted, Given),
    "harvest": (ResourceHarvested,),
    "craft": (CraftStarted, ItemCrafted),
}
_EVENT_NAMES: dict[type[object], str] = {
    details: name for name, group in _EVENT_GROUPS.items() for details in group
}
_HEAD_BYTES_LIMIT = 8192


class DispatchProbe:
    """Count cognition preparations without forbidding event-driven re-entry."""

    def __init__(self) -> None:
        self.eligible: Counter[tuple[int, str]] = Counter()
        self.completed: Counter[tuple[int, str]] = Counter()

    @contextmanager
    def install(self) -> Iterator[ExitStack]:
        original = AgentRuntime.prepare_observation

        @wraps(original)
        async def prepare(
            runtime: AgentRuntime,
            observation: Observation,
            *,
            token: TickToken,
            fidelity_directive: CognitiveFidelityDirective | None = None,
            routine_directive: RoutineDirective | None = None,
            reflection_allowed: bool = True,
        ) -> PreparedObservation | AgentStepResult:
            key = (observation.tick, runtime.agent_id.value)
            self.eligible[key] += 1
            result = await original(
                runtime,
                observation,
                token=token,
                fidelity_directive=fidelity_directive,
                routine_directive=routine_directive,
                reflection_allowed=reflection_allowed,
            )
            if type(result) is PreparedObservation:
                self.completed[key] += 1
            return result

        with ExitStack() as stack:
            stack.enter_context(
                patch.object(AgentRuntime, "prepare_observation", prepare)
            )
            yield stack


def load_request(path: Path) -> PopulationMeasurementCell:
    with path.open("rb") as stream:
        payload = stream.read(_HEAD_BYTES_LIMIT + 1)
    if len(payload) > _HEAD_BYTES_LIMIT:
        raise ValueError("measurement_request_too_large")
    request = json.loads(payload)
    if type(request) is not dict or set(request) != {
        "schema",
        "layout",
        "tier",
        "family",
        "arm_id",
        "founders",
        "seed",
        "ticks",
        "durable",
    }:
        raise ValueError("invalid_measurement_request")
    if request["schema"] != REQUEST_SCHEMA:
        raise ValueError("invalid_measurement_request_schema")
    if request["seed"] not in POPULATION_SEEDS:
        raise ValueError("invalid_measurement_request_seed")
    return PopulationMeasurementCell(
        tier=request["tier"],
        arm_id=request["arm_id"],
        family=request["family"],
        founders=request["founders"],
        seed=request["seed"],
        ticks=request["ticks"],
        durable=request["durable"],
    )


def _census(engine: WorldEngine) -> dict[str, Any]:
    registered = {row.entity_id for row in engine.ordered_registrations}
    bodies = engine.detached_bodies()
    live = {
        body.entity_id
        for body in bodies
        if body.entity_id in registered and body.life_status is LifeStatus.ALIVE
    }
    if len(live) > len(registered):
        raise ValueError("measurement_census_unreconciled")
    registered_ids = tuple(
        sorted(row.agent_id.value for row in engine.ordered_registrations)
    )
    if len(set(registered_ids)) != len(registered_ids):
        raise ValueError("measurement_duplicate_registered_owner")
    return {
        "registered": len(registered),
        "bodies": len(bodies),
        "live": len(live),
        "registered_ids": registered_ids,
        "live_agent_ids": tuple(
            sorted(
                row.agent_id.value
                for row in engine.ordered_registrations
                if row.entity_id in live
            )
        ),
    }


def _stock_pressure(engine: WorldEngine) -> dict[str, Any]:
    resources = engine.detached_objective_facts().resources
    ratios = [
        row.quantity / row.maximum_quantity
        for row in resources
        if row.maximum_quantity > 0
    ]
    return {
        "resource_count": len(resources),
        "total_quantity_tenths": round(sum(row.quantity for row in resources) * 10),
        "minimum_ratio_milli": min(
            (round(value * 1000) for value in ratios), default=None
        ),
    }


def _event_counts(resolved: TickResult) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for row in resolved.events:
        name = _EVENT_NAMES.get(type(row.event.details))
        if name is not None:
            counts[name] += 1
    return dict(counts)


def _cpu_seconds() -> float:
    usage = resource.getrusage(resource.RUSAGE_SELF)
    return usage.ru_utime + usage.ru_stime


def _max_rss_bytes() -> int:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024


async def _durable_evidence(
    runner: SimulationRunner,
    resources: DatabaseResources,
    cell: PopulationMeasurementCell,
) -> dict[str, object]:
    runs = create_run_repository(resources.session_factory)
    journal = create_tick_journal_repository(resources.session_factory)
    snapshots = create_snapshot_repository(resources.session_factory)
    service = ReplayService(runs, journal, snapshots)
    horizon = runner.ticks_committed
    checkpoint = runner.export_runtime_checkpoint()
    live_index = {
        row.tick + 1: row.objective_state_hash
        for row in checkpoint.finalized_tick_receipts
    }
    targets = sorted(
        {boundary for boundary in REPLAY_BOUNDARIES if boundary <= horizon}
        | ({1} if horizon else set())
    )
    rows = []
    mismatches = []
    for boundary in targets:
        outcome = await service.replay(
            ReplayRequest(run_id=runner.run_id, target_tick=Tick(boundary))
        )
        if outcome.result.status is not ReplayStatus.OK or outcome.engine is None:
            mismatches.append(f"{boundary}:status")
            rows.append({"boundary": boundary, "status": outcome.result.status.value})
            continue
        restored = outcome.engine
        objective = objective_projection_hash(restored.detached_objective_projection())
        expected = live_index.get(boundary)
        if expected is None or objective != expected:
            mismatches.append(f"{boundary}:objective")
        census = _census(restored)
        rows.append(
            {
                "boundary": boundary,
                "status": "verified",
                "objective_match": objective == expected,
                "registered": census["registered"],
                "live": census["live"],
            }
        )
    head = await service.head(runner.run_id)
    bootstrap = await journal.get_tick_commit(runner.run_id, Tick(0))
    pending = await create_pending_finalization_repository(
        resources.session_factory
    ).list_pending_for_run(run_id=runner.run_id)
    events = runner.engine.export_events().events
    if (
        pending
        or head.next_tick.value != horizon
        or head.last_commit_hash is None
        or not events
        or head.latest_event_sequence != events[-1].sequence
    ):
        raise ValueError("measurement_durable_head_unverified")
    return {
        "status": "verified" if not mismatches else "mismatch",
        "mismatches": mismatches,
        "targets": rows,
        "head": detached_digest(head),
        "bootstrap_commit_hash": None
        if bootstrap is None
        else bootstrap.commit_hash.value,
        "pending_finalizations": len(pending),
        "event_count": len(events),
        "event_digest": digest(
            canonical_json([digest(encode_domain(event)) for event in events])
        ),
    }


async def _journal_sizes(resources: DatabaseResources) -> dict[str, object]:
    statement = text(
        "SELECT pg_total_relation_size('world_events'), "
        "pg_total_relation_size('tick_commits'), "
        "pg_total_relation_size('world_snapshots')"
    )
    try:
        async with resources.session_factory() as session:
            row = (await session.execute(statement)).one()
    except Exception:
        return {"status": "unavailable", "reason": "relation_size_unavailable"}
    return {
        "status": "measured",
        "world_events_bytes": int(row[0]),
        "tick_commits_bytes": int(row[1]),
        "world_snapshots_bytes": int(row[2]),
    }


async def _routing_evidence(
    repository: CognitionTraceRepository, run_id: RunId
) -> dict[str, object]:
    page = await repository.list_invocations(run_id=run_id)
    rows = [
        selection
        for invocation in page.items
        for selection in invocation.model_selections
    ]
    truncated = any(invocation.model_selections_truncated for invocation in page.items)
    components = Counter(row.component for row in rows)
    models = Counter(row.model_name for row in rows)
    tasks = Counter(row.task.value for row in rows if row.task is not None)
    return {
        "status": "measured" if rows else "no_effective_selection",
        "selection_count": len(rows),
        "truncated": truncated,
        "components": dict(sorted(components.items())),
        "models": dict(sorted(models.items())),
        "tasks": dict(sorted(tasks.items())),
        "provider_transport": "unmeasured_offline_transport",
        "external_latency_or_billing": "unmeasured_offline_transport",
    }


async def execute_measurement(
    cell: PopulationMeasurementCell, output: Path
) -> dict[str, object]:
    started = perf_counter()
    cpu_started = _cpu_seconds()
    config = build_measurement_config(cell)
    fixture = cell.manifest(config)
    settings = None
    resources = None
    backend = None
    trace_repository = None
    probe = DispatchProbe()
    async with AsyncExitStack() as cleanup:
        if cell.durable:
            url = os.environ.get("PALIMPSEST_TEST_DATABASE_URL")
            if not url:
                raise ValueError("measurement_database_unconfigured")
            settings = load_runtime_settings(
                env_file=False, database_url=url, test_database_url=url
            )
            resources = create_database_resources(settings)
            cleanup.push_async_callback(resources.engine.dispose)
            async with resources.session_factory() as session:
                backend = (
                    await session.execute(
                        text(
                            "SELECT current_setting('server_version'), "
                            "(SELECT extversion FROM pg_extension "
                            "WHERE extname = 'vector'), "
                            "(SELECT version_num FROM alembic_version)"
                        )
                    )
                ).one()
                if None in backend or backend[2] != "0018":
                    raise ValueError("measurement_database_not_migrated")
            payload = encode_runner_config(config)
            control = RunControlRecord(
                run_id=RunId(cell.run_id),
                lifecycle_state=RunLifecycleState.CONFIGURED,
                lifecycle_version=0,
                config_availability=ConfigAvailability.AVAILABLE,
                ticks_committed=0,
                progress_cursor=0,
                config_schema_version=config.schema_version,
                config_fingerprint=digest(payload),
                config_payload=payload,
            )
            runner = await make_durable_runner_factory(
                resources.session_factory, settings
            )(control)
            cleanup.push_async_callback(runner.aclose)
            control_repository = create_run_control_repository(
                resources.session_factory
            )
            await control_repository.upsert_configured(control)
            loaded = await control_repository.get(control.run_id)
            if (
                loaded is None
                or loaded.config_payload != payload
                or loaded.config_fingerprint != control.config_fingerprint
                or encode_runner_config(decode_runner_config(loaded.config_payload))
                != payload
            ):
                raise ValueError("measurement_durable_config_mismatch")
        else:
            factories = None
            if cell.family == "provider_capable":
                trace_repository = InMemoryCognitionTraceRepository()
                factories = RunnerDependencyFactories(
                    cognition_trace_repository=trace_repository
                )
            runner = await SimulationRunner.from_config(
                config, run_id=RunId(cell.run_id), factories=factories
            )
            cleanup.push_async_callback(runner.aclose)

        initial = _census(runner.engine)
        initial_founders = set(initial["live_agent_ids"])
        ticks: list[dict[str, Any]] = []
        durations: list[float] = []
        aborted_at = None
        run_tick = SimulationRunner.run_tick

        async def measured_tick(current: SimulationRunner) -> RunnerAttemptReceipt:
            nonlocal aborted_at
            if not ticks:
                (output / "measurement_started").touch(exist_ok=False)
            before = perf_counter()
            receipt = await run_tick(current)
            elapsed = (perf_counter() - before) * 1000
            if receipt.status is not RunnerAttemptStatus.FINALIZED:
                aborted_at = receipt.tick
                return receipt
            boundary = receipt.tick + 1
            if current.ticks_committed != boundary or len(ticks) != receipt.tick:
                raise ValueError("measurement_finalized_tick_gap")
            resolved = current.engine.last_tick_result
            if resolved is None or resolved.resulting_tick.value != boundary:
                raise ValueError("measurement_tick_resolution_missing")
            census = _census(current.engine)
            previous = ticks[-1] if ticks else initial
            admissions = sum(
                type(row.event.details) is AgentCreated for row in resolved.events
            )
            deaths = sum(type(row.event.details) is Died for row in resolved.events)
            if (
                census["registered"] != previous["registered"] + admissions
                or census["live"] != previous["live"] + admissions - deaths
            ):
                raise ValueError("measurement_event_census_mismatch")
            stock = _stock_pressure(current.engine)
            ticks.append(
                {
                    "tick": receipt.tick,
                    "registered": census["registered"],
                    "live": census["live"],
                    "admissions": admissions,
                    "deaths": deaths,
                    "active_dispatch": sum(probe.completed.values()),
                    "eligible_dispatch": sum(probe.eligible.values()),
                    "events": _event_counts(resolved),
                    "stock_minimum_ratio_milli": stock["minimum_ratio_milli"],
                    "stock_total_quantity_tenths": stock["total_quantity_tenths"],
                    "receipt": detached_digest(receipt),
                    "resolution": detached_digest(resolved.resolutions),
                }
            )
            probe.eligible.clear()
            probe.completed.clear()
            durations.append(elapsed)
            write_heartbeat(output / "heartbeat.json", last_verified_boundary=boundary)
            return receipt

        setup_ms = (perf_counter() - started) * 1000
        with probe.install(), ExitStack() as patches:
            patches.enter_context(
                patch.object(SimulationRunner, "run_tick", measured_tick)
            )
            for _ in range(cell.ticks):
                receipt = await runner.run_tick()
                if receipt.status is not RunnerAttemptStatus.FINALIZED:
                    break
            stop_reason = (
                RunnerStopReasonCode.MAX_TICKS
                if aborted_at is None
                else RunnerStopReasonCode.COGNITION_FAILURE
            )
            result = await runner.finish_run(stop_reason)
        teardown_started = perf_counter()
        science = {
            "ticks": digest(canonical_json(ticks)),
            "result": detached_digest(result),
            "projection": objective_projection_hash(
                runner.final_objective_projection()
            ),
            "objective_facts": detached_digest(
                runner.engine.detached_objective_facts()
            ),
            "events": digest(
                canonical_json(
                    [
                        digest(encode_domain(event))
                        for event in runner.engine.export_events().events
                    ]
                )
            ),
        }
        final = _census(runner.engine)
        durable = (
            await _durable_evidence(runner, resources, cell)
            if resources is not None
            else {"status": "unavailable", "reason": "memory_backend"}
        )
        journal = (
            await _journal_sizes(resources)
            if resources is not None
            else {"status": "unavailable", "reason": "memory_backend"}
        )
        routing = (
            await _routing_evidence(trace_repository, runner.run_id)
            if trace_repository is not None
            else {"status": "not_applicable"}
        )
        teardown_ms = (perf_counter() - teardown_started) * 1000

    warmup = min(WARMUP_TICKS, len(ticks) // 4)
    warm = ticks[warmup:]
    timed = durations[warmup:]
    eligible_agent_ticks = sum(int(row["live"]) for row in warm)
    movements = sum(int(row["events"].get("movement", 0)) for row in warm)
    exchanges = sum(int(row["events"].get("exchange", 0)) for row in warm)
    consumption = sum(int(row["events"].get("consumption", 0)) for row in warm)
    return {
        "schema": WORKER_SCHEMA,
        "attempt_schema": ATTEMPT_SCHEMA,
        "cell": cell.identity(),
        "fixture": fixture,
        "initial": {
            key: initial[key] for key in ("registered", "bodies", "live")
        },
        "final": {
            key: final[key] for key in ("registered", "bodies", "live")
        },
        "identity": {
            "initial_founders": len(initial_founders),
            "retained_founders": len(initial_founders & set(final["live_agent_ids"])),
            "final_registered": final["registered"],
            "duplicate_owners": final["registered"] - len(set(final["registered_ids"])),
            "admissions": sum(int(row["admissions"]) for row in ticks),
            "deaths": sum(int(row["deaths"]) for row in ticks),
        },
        "ticks": ticks,
        "tick_ms": durations,
        "timed_tick_ms": timed,
        "tick_p50_ms": nearest_rank(timed, 0.50) if timed else None,
        "tick_p95_ms": nearest_rank(timed, 0.95) if timed else None,
        "aborted_at": aborted_at,
        "ticks_committed": result.ticks_committed,
        "stop_reason": result.stop_reason.value,
        "minimum_live": min((int(row["live"]) for row in ticks), default=0),
        "maximum_live": max((int(row["live"]) for row in ticks), default=0),
        "distortion": {
            "window_start_boundary": 1 + warmup,
            "eligible_agent_ticks": eligible_agent_ticks,
            "movement_events": movements,
            "movement_per_agent_tick": (
                movements / eligible_agent_ticks if eligible_agent_ticks else None
            ),
            "exchange_events": exchanges,
            "exchange_per_agent_tick": (
                exchanges / eligible_agent_ticks if eligible_agent_ticks else None
            ),
            "exchange_coverage": (
                "measured"
                if config.scenario.items
                else "fixture_has_no_portable_items"
            ),
            "consumption_events": consumption,
            "minimum_stock_ratio_milli": min(
                (
                    int(row["stock_minimum_ratio_milli"])
                    for row in warm
                    if row["stock_minimum_ratio_milli"] is not None
                ),
                default=None,
            ),
            "final_stock_total_quantity_tenths": (
                int(ticks[-1]["stock_total_quantity_tenths"]) if ticks else None
            ),
            "evidence_learning_endpoints": {
                "status": "unavailable",
                "reason": "fixture_enables_no_science_or_culture_flags",
            },
        },
        "dispatch": {
            "eligible": sum(int(row["eligible_dispatch"]) for row in ticks),
            "completed": sum(int(row["active_dispatch"]) for row in ticks),
        },
        "science": science,
        "replay": durable,
        "journal": journal,
        "routing": routing,
        "database": None
        if backend is None
        else dict(zip(("postgresql", "pgvector", "alembic"), backend, strict=True)),
        "setup_ms": setup_ms,
        "teardown_ms": teardown_ms,
        "worker_ms": (perf_counter() - started) * 1000,
        "cpu_seconds": _cpu_seconds() - cpu_started,
        "worker_max_rss_bytes": _max_rss_bytes(),
        "mode": "durable" if cell.durable else "memory",
    }


def main() -> int:
    if len(sys.argv) != 2:
        return 2
    configure_logging(load_settings(env_file=False, log_level=LogLevel.ERROR))
    _LOG.setLevel(logging.DEBUG)
    request = Path(sys.argv[1]).absolute()
    try:
        cell = load_request(request)
        result = asyncio.run(execute_measurement(cell, request.parent))
        with (request.parent / "worker.json").open("xb") as stream:
            stream.write(canonical_json(result))
    except Exception as error:
        message = str(error)
        safe_code = (
            message
            if message.startswith("measurement_")
            and message.isascii()
            and message.replace("_", "").isalnum()
            and len(message) < 100
            else type(error).__name__
        )
        _LOG.error("measurement_worker_failed reason=%s", safe_code)
        with (request.parent / "failure.json").open("xb") as stream:
            stream.write(canonical_json({"reason": safe_code}))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
