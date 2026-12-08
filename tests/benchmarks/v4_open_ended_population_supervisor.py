"""Seal one open-ended population attempt, including unsuccessful attempts."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import sys
from dataclasses import asdict
from pathlib import Path
from time import monotonic
from typing import Any

from tests.benchmarks.v3_supervisor import read_heartbeat_boundary
from tests.benchmarks.v4_open_ended_population import (
    ATTEMPT_SCHEMA,
    REQUEST_SCHEMA,
    PopulationMeasurementCell,
)
from tests.benchmarks.v4_population_supervisor import (
    Budgets,
    isolated_database,
    load_document,
    seal,
    supervise,
)

_LOG = logging.getLogger(__name__)


def measurement_attempt_path(
    root: Path, cell: PopulationMeasurementCell
) -> Path:
    durability = "durable" if cell.durable else "memory"
    return root / (
        f"{cell.tier}-{cell.arm_id}-{cell.founders}-{cell.seed}-{durability}"
    )


def _launch(
    directory: Path, budgets: Budgets, database_url: str | None
) -> dict[str, Any]:
    environment = dict(os.environ)
    environment.pop("PALIMPSEST_TEST_DATABASE_URL", None)
    environment.pop("COVERAGE_PROCESS_START", None)
    environment["COVERAGE_FILE"] = str(directory / "coverage.data")
    if database_url is not None:
        environment["PALIMPSEST_TEST_DATABASE_URL"] = database_url
    return supervise(
        directory,
        (
            sys.executable,
            "-m",
            "coverage",
            "run",
            "-m",
            "tests.benchmarks.v4_open_ended_population_worker",
            str(directory / "request.json"),
        ),
        environment,
        budgets,
    )


def _worker_result(
    directory: Path, cell: PopulationMeasurementCell, boundary: int
) -> tuple[dict[str, Any], str]:
    result, checksum = load_document(directory / "worker.json")
    if (
        result.get("schema") != "v4-open-ended-population-worker-v1"
        or not isinstance(result.get("fixture"), dict)
        or any(
            result["fixture"].get(key) != value
            for key, value in cell.identity().items()
        )
        or not isinstance(result.get("ticks"), list)
        or len(result["ticks"]) != boundary
        or not 0 <= boundary <= cell.ticks
    ):
        raise ValueError("measurement_worker_result_invalid")
    return result, checksum


async def run_measurement_attempt(
    root: Path,
    cell: PopulationMeasurementCell,
    *,
    budgets: Budgets,
    source_digest: str,
    database_url: str | None,
    skip: str | None = None,
) -> tuple[dict[str, Any], str]:
    directory = measurement_attempt_path(root, cell)
    directory.mkdir(exist_ok=False)
    seal(
        directory / "request.json",
        {"schema": REQUEST_SCHEMA, **cell.identity()},
    )
    status = "not_run" if skip else "setup_failure"
    reason = skip
    checksums = None
    counters = None
    cleanup_failure: list[str] = []
    before = monotonic()
    if skip is None:
        _LOG.info("open_ended_population_attempt_start id=%s", directory.name)
        try:
            if cell.durable and not database_url:
                reason = "database_unconfigured"
            elif cell.durable:
                assert database_url is not None
                async with isolated_database(database_url, cleanup_failure) as target:
                    counters = await asyncio.to_thread(
                        _launch, directory, budgets, target
                    )
            else:
                counters = await asyncio.to_thread(
                    _launch, directory, budgets, None
                )
        except Exception as exc:
            reason = f"setup_{type(exc).__name__}"
    boundary = read_heartbeat_boundary(directory / "heartbeat.json")
    if boundary > cell.ticks:
        boundary = -1
    started = (directory / "measurement_started").is_file()
    if counters is not None:
        if counters["limit"] is not None:
            status = reason = counters["limit"]
        elif counters["exit_code"] != 0:
            status = "worker_failure" if started else "setup_failure"
            reason = "worker_nonzero_exit"
            try:
                failure, _ = load_document(directory / "failure.json")
                code = failure.get("reason")
                if isinstance(code, str) and re.fullmatch(
                    r"[A-Za-z0-9_]{1,99}", code
                ):
                    reason = code
            except (ValueError, OSError):
                pass
        else:
            try:
                if not started:
                    raise ValueError("measurement_marker_missing")
                _, checksums = _worker_result(directory, cell, boundary)
                status = "completed"
            except (ValueError, OSError, TypeError, KeyError):
                status = "invalid_result"
                reason = "worker_record_invalid"
    record = {
        "schema": ATTEMPT_SCHEMA,
        "id": directory.name,
        "source_digest": source_digest,
        "cell": cell.identity(),
        "status": status,
        "reason": reason,
        "measurement_started": started,
        "last_finalized_boundary": boundary,
        "worker_digest": checksums,
        "limits": asdict(budgets),
        "supervisor": counters,
        "outer_seconds": monotonic() - before,
        "cleanup_failure": cleanup_failure,
    }
    checksum = seal(directory / "attempt.json", record)
    _LOG.log(
        logging.INFO if status == "completed" else logging.WARNING,
        "open_ended_population_attempt_end id=%s status=%s reason=%s boundary=%s",
        directory.name,
        status,
        reason,
        boundary,
    )
    return record, checksum


__all__ = [
    "measurement_attempt_path",
    "run_measurement_attempt",
]
