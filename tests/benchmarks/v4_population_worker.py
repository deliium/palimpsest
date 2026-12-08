"""Child process for one uncovered-by-parent, individually covered attempt."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from collections import Counter
from contextlib import AsyncExitStack
from pathlib import Path
from time import perf_counter
from typing import Any, cast
from unittest.mock import patch

from sqlalchemy import text

from api.durable_runner import make_durable_runner_factory
from api.schemas import MAX_CONFIG_BYTES
from experiments import civilization_benchmark_execution
from experiments.civilization_analytics_capture import (
    CivilizationAnalyticsStudy,
    run_with_civilization_analytics_capture,
)
from infrastructure.database import create_database_resources
from infrastructure.logging import configure_logging
from infrastructure.settings import LogLevel, Settings, load_runtime_settings
from llm.recording.provider import RecordingMode
from persistence import create_run_control_repository
from simulation.run_control import (
    ConfigAvailability,
    RunControlRecord,
    RunLifecycleState,
)
from simulation.runner import SimulationRunner
from simulation.runner_models import (
    RunnerAttemptReceipt,
    RunnerAttemptStatus,
    SimulationRunnerResult,
)
from simulation.runner_serialization import decode_runner_config, encode_runner_config
from tests.benchmarks.v3_profiling import SqlCounter
from tests.benchmarks.v3_supervisor import write_heartbeat
from tests.benchmarks.v4_population_parity import (
    canonical_json,
    detached_digest,
    digest,
    fingerprint_population_outcome,
)
from tests.benchmarks.v4_population_profiling import PopulationProbe
from tests.benchmarks.v4_population_provider import (
    PopulationProvider,
    run_selector_transport_probe,
    runner_provider_binding,
)
from tests.benchmarks.v4_population_workloads import (
    SHAPE,
    PopulationCell,
    PopulationLane,
    build_population_config,
)
from world.events import AgentCreated, Died
from world.lifecycle import AgentLifecycleRecord
from world.models import LifeStatus

_LOG = logging.getLogger(__name__)
REQUEST_SCHEMA = "v4-population-scale-request-v1"
RESULT_SCHEMA = "v4-population-scale-worker-v1"
MODES = ("reference", "profiled", "capture-off")


def load_request(path: Path) -> tuple[PopulationCell, str]:
    with path.open("rb") as stream:
        payload = stream.read(4097)
    if len(payload) > 4096:
        raise ValueError("request_too_large")
    request = json.loads(payload)
    if (
        canonical_json(request) != payload
        or type(request) is not dict
        or set(request)
        != {
            "schema",
            "shape",
            "lane",
            "founders",
            "seed",
            "ticks",
            "mode",
        }
    ):
        raise ValueError("invalid_population_request")
    if request["schema"] != REQUEST_SCHEMA or request["shape"] != SHAPE:
        raise ValueError("invalid_population_request_schema")
    cell = PopulationCell(
        PopulationLane(request["lane"]),
        request["founders"],
        request["seed"],
        request["ticks"],
    )
    mode = request["mode"]
    if mode not in MODES or (
        mode == "capture-off"
        and (cell.lane is not PopulationLane.RESEARCH or cell.founders != 32)
    ):
        raise ValueError("invalid_population_worker_mode")
    return cell, mode


def _census(runner: SimulationRunner) -> dict[str, Any]:
    registered = {row.entity_id for row in runner.engine.ordered_registrations}
    bodies = runner.engine.detached_bodies()
    live = {
        body.entity_id
        for body in bodies
        if body.entity_id in registered and body.life_status is LifeStatus.ALIVE
    }
    lifecycle = tuple(
        record
        for record in runner.engine.lifecycle_records
        if isinstance(record, AgentLifecycleRecord) and record.body_id in live
    )
    if len(lifecycle) != len(live) or len(live) > len(registered):
        raise ValueError("population_census_unreconciled")
    return {
        "registered": len(registered),
        "bodies": len(bodies),
        "live": len(live),
        "life_stage": dict(Counter(record.stage.value for record in lifecycle)),
        "age_ticks": dict(
            Counter(str(runner.engine.tick.value - row.entry_tick) for row in lifecycle)
        ),
    }


async def execute_population(
    cell: PopulationCell, mode: str, output: Path
) -> dict[str, Any]:
    from tests.benchmarks.v4_population_reads import (
        collect_read_evidence,
        observation_oracle,
    )

    started = perf_counter()
    config = build_population_config(cell)
    fixture = cell.manifest(config)
    fixture["api_create_eligible"] = (
        cast(int, fixture["config_bytes"]) <= MAX_CONFIG_BYTES
    )
    probe = PopulationProbe(profiled=mode == "profiled")
    settings = None
    resources = None
    sql = None
    backend = None
    provider = None
    provider_probe = None
    provider_binding = (
        runner_provider_binding(config) if cell.lane.provider_diagnostic else None
    )
    async with AsyncExitStack() as cleanup:
        if cell.lane.durable:
            url = os.environ["PALIMPSEST_TEST_DATABASE_URL"]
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
                if None in backend or backend[2] != "0017":
                    raise ValueError("population_database_not_migrated")
            payload = encode_runner_config(config)
            control = RunControlRecord(
                run_id=cell.run_id,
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
            control_repo = create_run_control_repository(resources.session_factory)
            await control_repo.upsert_configured(control)
            loaded = await control_repo.get(cell.run_id)
            if (
                loaded is None
                or loaded.config_payload != payload
                or loaded.config_fingerprint != control.config_fingerprint
                or encode_runner_config(decode_runner_config(loaded.config_payload))
                != payload
            ):
                raise ValueError("population_durable_config_mismatch")
            sql = cleanup.enter_context(SqlCounter(resources.engine))
        elif cell.lane.provider_diagnostic:
            from tempfile import TemporaryDirectory

            recordings = cleanup.enter_context(
                TemporaryDirectory(prefix="recording-", dir=output)
            )
            recording_root = Path(recordings)
            provider_probe = await run_selector_transport_probe(
                recording_root, cell.run_id, probe
            )
            with (output / "provider_diagnostic.json").open("xb") as stream:
                stream.write(
                    canonical_json(
                        {
                            "schema": "v4-population-provider-diagnostic-v1",
                            "lane": cell.lane.value,
                            "binding": provider_binding,
                            "probe": provider_probe,
                        }
                    )
                )
            if cell.lane is PopulationLane.LLM_REPLAY:
                recorder = PopulationProvider(
                    RecordingMode.RECORD, recording_root, cell.run_id, probe
                )
                setup = await SimulationRunner.from_config(
                    config, run_id=cell.run_id, factories=recorder.factories
                )
                try:
                    await setup.run()
                finally:
                    await setup.aclose()
                probe.spans.clear()
            provider = PopulationProvider(
                RecordingMode.REPLAY
                if cell.lane is PopulationLane.LLM_REPLAY
                else None,
                recording_root,
                cell.run_id,
                probe,
            )
            runner = await SimulationRunner.from_config(
                config, run_id=cell.run_id, factories=provider.factories
            )
            cleanup.push_async_callback(runner.aclose)
        else:
            runner = await SimulationRunner.from_config(config, run_id=cell.run_id)
            cleanup.push_async_callback(runner.aclose)
        run_tick = SimulationRunner.run_tick
        notify = civilization_benchmark_execution._notify
        initial = _census(runner)
        ticks: list[dict[str, Any]] = []
        durations: list[float] = []
        callbacks: dict[int, float] = {}
        live_oracles: dict[int, str] = {}
        # The first interval may be on either side of the boundary depending on
        # entry policy ordering. Keep the neighboring live observations.
        interval = cell.ticks // 4
        observation_targets = {
            31,
            32,
            63,
            cell.ticks,
            interval - 1,
            interval,
            interval + 1,
        }
        first_admission = None
        research_enabled = (
            cell.lane is PopulationLane.RESEARCH and mode != "capture-off"
        )

        async def measured_tick(current: SimulationRunner) -> RunnerAttemptReceipt:
            nonlocal first_admission
            if not durations and not ticks:
                (output / "measurement_started").touch(exist_ok=False)
            before = perf_counter()
            receipt = await run_tick(current)
            elapsed = (perf_counter() - before) * 1000
            if receipt.status is not RunnerAttemptStatus.FINALIZED:
                return receipt
            boundary = receipt.tick + 1
            if current.ticks_committed != boundary or len(ticks) != receipt.tick:
                raise ValueError("population_finalized_tick_gap")
            with probe.measure("worker.census"):
                census = _census(current)
            with probe.measure("worker.verification"):
                resolved = current.engine.last_tick_result
                if resolved is None or resolved.resulting_tick.value != boundary:
                    raise ValueError("population_tick_resolution_missing")
                admissions = sum(
                    type(row.event.details) is AgentCreated for row in resolved.events
                )
                deaths = sum(type(row.event.details) is Died for row in resolved.events)
                previous = ticks[-1] if ticks else initial
                if (
                    census["registered"] != previous["registered"] + admissions
                    or census["live"] != previous["live"] + admissions - deaths
                ):
                    raise ValueError("population_event_census_mismatch")
                if admissions and first_admission is None:
                    first_admission = boundary
                ticks.append(
                    {
                        **census,
                        "tick": receipt.tick,
                        "eligible": len(probe.eligible),
                        "active": len(probe.completed),
                        "submitted": receipt.submission_count,
                        "finalized": receipt.finalized_count,
                        "resolved": len(resolved.resolutions),
                        "admissions": admissions,
                        "deaths": deaths,
                        "events": len(resolved.events),
                        "receipt": detached_digest(receipt),
                        "resolution_order": detached_digest(resolved.resolutions),
                        "decisions": detached_digest(tuple(sorted(probe.completed))),
                    }
                )
                if resources is not None and boundary in observation_targets:
                    live_oracles[boundary] = observation_oracle(current.engine)
            probe.eligible.clear()
            probe.completed.clear()
            durations.append(elapsed)
            with probe.measure("worker.heartbeat"):
                write_heartbeat(
                    output / "heartbeat.json", last_verified_boundary=boundary
                )
            return receipt

        async def measured_notify(
            current: SimulationRunner,
            receipt: RunnerAttemptReceipt | None,
            observer: civilization_benchmark_execution.BoundaryObserver | None,
            failures: list[str],
        ) -> None:
            began = perf_counter()
            await notify(current, receipt, observer, failures)
            if receipt is not None and receipt.status is RunnerAttemptStatus.FINALIZED:
                elapsed = (perf_counter() - began) * 1000
                if receipt.tick in callbacks:
                    raise ValueError("duplicate_population_capture_callback")
                callbacks[receipt.tick] = elapsed

        setup_ms = (perf_counter() - started) * 1000
        with probe.install() as patches:
            patches.enter_context(
                patch.object(SimulationRunner, "run_tick", measured_tick)
            )
            if research_enabled:
                if probe.profiled:
                    for attribute, name in (
                        (
                            "_publish_civilization_boundary_if_complete",
                            "analytics.inline_physical",
                        ),
                        (
                            "_publish_cultural_boundary_if_complete",
                            "analytics.inline_cultural",
                        ),
                    ):
                        probe.wrap(patches, SimulationRunner, attribute, name)
                patches.enter_context(
                    patch.object(
                        civilization_benchmark_execution, "_notify", measured_notify
                    )
                )
                capture = await run_with_civilization_analytics_capture(
                    runner,
                    study=CivilizationAnalyticsStudy("population-v1", ("east", "west")),
                )
                result = cast(SimulationRunnerResult, capture.result)
            else:
                capture = None
                result = await runner.run()
            if result.ticks_committed != len(ticks):
                raise ValueError("population_result_tick_mismatch")
            with probe.measure("worker.verification"):
                science = await fingerprint_population_outcome(runner, result, ticks)
            evidence = await collect_read_evidence(
                runner,
                capture=capture,
                resources=resources,
                settings=cast(Settings, settings),  # None only for memory lanes
                output=output,
                probe=probe,
                live_oracles=live_oracles,
                first_admission=first_admission,
            )
        teardown_started = perf_counter()
    return {
        "schema": RESULT_SCHEMA,
        "fixture": fixture,
        "mode": mode,
        "initial": initial,
        "ticks": ticks,
        "tick_ms": durations,
        "callback_ms": [callbacks.get(tick) for tick in range(len(ticks))]
        if research_enabled
        else [],
        "setup_ms": setup_ms,
        "teardown_ms": (perf_counter() - teardown_started) * 1000,
        "worker_ms": (perf_counter() - started) * 1000,
        "science": science,
        "stop_reason": result.stop_reason.value,
        "spans": {
            name: {"scope": name.partition(".")[0], "inclusive": True, **span.summary()}
            for name, span in sorted(probe.spans.items())
        },
        "counters": dict(probe.counters),
        "terminal_skips": probe.terminal_skips,
        "terminal_decisions": probe.terminal_decisions,
        "database": None
        if backend is None
        else dict(zip(("postgresql", "pgvector", "alembic"), backend, strict=True)),
        "sql_statements": None if sql is None else sql.calls,
        "sql_positive_row_count": None if sql is None else sql.rows,
        "sql_bytes": None,
        "sql_bytes_reason": "driver_counter_unavailable" if sql else "memory_backend",
        "provider": None if provider is None else provider.summary(),
        "provider_binding": provider_binding,
        "provider_probe": provider_probe,
        **evidence,
    }


def main() -> int:
    if len(sys.argv) != 2:
        return 2
    configure_logging(Settings(log_level=LogLevel.ERROR))
    _LOG.setLevel(logging.DEBUG)
    request = Path(sys.argv[1]).absolute()
    try:
        cell, mode = load_request(request)
        result = asyncio.run(execute_population(cell, mode, request.parent))
        with (request.parent / "worker.json").open("xb") as stream:
            stream.write(canonical_json(result))
    except Exception as error:
        # Arbitrary driver/domain exceptions can carry payloads and credentials.
        message = str(error)
        safe_code = (
            message
            if message.startswith("population_")
            and message.isascii()
            and message.replace("_", "").isalnum()
            and len(message) < 100
            else type(error).__name__
        )
        _LOG.error("population_worker_failed reason=%s", safe_code)
        with (request.parent / "failure.json").open("xb") as stream:
            stream.write(canonical_json({"reason": safe_code}))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
