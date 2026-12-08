"""Isolate and seal one population attempt, including unsuccessful attempts."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import signal
import subprocess
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from secrets import token_hex
from tempfile import NamedTemporaryFile
from threading import Thread
from time import monotonic, sleep
from typing import Any

import asyncpg
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url

from infrastructure.settings import load_runtime_settings
from tests.benchmarks.v3_supervisor import (
    _drain_bounded,
    _process_tree_rss_bytes,
    _rss_supported,
    read_heartbeat_boundary,
)
from tests.benchmarks.v4_population_parity import canonical_json, digest
from tests.benchmarks.v4_population_worker import REQUEST_SCHEMA, RESULT_SCHEMA
from tests.benchmarks.v4_population_workloads import (
    PopulationCell,
    build_population_config,
)

ATTEMPT_SCHEMA = "v4-population-scale-attempt-v1"
PAIR_SCHEMA = "v4-population-scale-pair-v1"
MAX_DOCUMENT_BYTES = 4 * 1024 * 1024
_ROOT = Path(__file__).resolve().parents[2]
_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Budgets:
    wall_seconds: float = 900
    rss_bytes: int = 4 * 1024**3
    artifact_bytes: int = 2 * 1024**3


def seal(path: Path, value: object) -> str:
    """Write canonical evidence atomically without replacing an existing record."""
    bytedata = canonical_json(value)
    with NamedTemporaryFile(dir=path.parent, prefix=".seal-", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(bytedata)
            stream.flush()
            os.fsync(stream.fileno())
            os.link(temporary, path)
        finally:
            temporary.unlink()
    return digest(bytedata)


def load_document(path: Path) -> tuple[dict[str, Any], str]:
    with path.open("rb") as stream:
        payload = stream.read(MAX_DOCUMENT_BYTES + 1)
    if len(payload) > MAX_DOCUMENT_BYTES:
        raise ValueError("population_document_limit")
    value = json.loads(payload)
    if type(value) is not dict or canonical_json(value) != payload:
        raise ValueError("population_document_invalid")
    return value, digest(payload)


def disposable_database_name(base_url: str) -> str:
    load_runtime_settings(
        env_file=False, database_url=base_url, test_database_url=base_url
    )
    base = make_url(base_url).database
    if (
        not base
        or "palimpsest_test" not in base
        or re.fullmatch(r"[a-zA-Z0-9_]+", base) is None
    ):
        raise ValueError("population_database_name_invalid")
    return f"palimpsest_test_{base[:24]}_v448_{token_hex(8)}"


@asynccontextmanager
async def isolated_database(
    base_url: str, cleanup_failure: list[str]
) -> AsyncIterator[str]:
    name = disposable_database_name(base_url)
    url = make_url(base_url)
    admin = url.set(drivername="postgresql", database="postgres").render_as_string(
        hide_password=False
    )
    target = url.set(database=name).render_as_string(hide_password=False)
    connection = await asyncpg.connect(admin, timeout=10, command_timeout=30)
    created = False
    try:
        await connection.execute(f'CREATE DATABASE "{name}"')
        created = True
        config = Config(str(_ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(_ROOT / "alembic"))
        config.set_main_option("sqlalchemy.url", target.replace("%", "%%"))
        await asyncio.to_thread(command.upgrade, config, "head")
        yield target
    finally:
        try:
            if created:
                await connection.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
        except Exception as exc:
            cleanup_failure.append(type(exc).__name__)
        finally:
            await connection.close()


def attempt_path(root: Path, cell: PopulationCell, mode: str) -> Path:
    return root / f"{cell.lane.value}-{cell.founders}-{cell.seed}-{mode}"


def _size(root: Path) -> int:
    total = 0
    for folder, _, files in os.walk(root):
        for name in files:
            item = Path(folder) / name
            try:
                if not item.is_symlink():
                    total += item.stat().st_size
            except FileNotFoundError:
                # Native atomic publication and temporary-store teardown race scans.
                continue
    return total


def _stop_group(process: subprocess.Popen[bytes]) -> None:
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        pass
    try:
        # The group can still contain descendants after the leader exits.
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait(timeout=2)


def supervise(
    directory: Path,
    arguments: tuple[str, ...],
    environment: dict[str, str],
    budgets: Budgets,
) -> dict[str, Any]:
    before = monotonic()
    supported = _rss_supported()
    peak = None
    reason = None
    artifact_bytes = 0
    process = subprocess.Popen(
        arguments,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
        env=environment,
    )
    logs: tuple[list[bytes], list[bytes]] = ([], [])
    readers = [
        Thread(target=_drain_bounded, args=(stream, chunks), daemon=True)
        for stream, chunks in zip((process.stdout, process.stderr), logs, strict=True)
    ]
    for reader in readers:
        reader.start()
    try:
        while True:
            observed = _process_tree_rss_bytes(process.pid) if supported else None
            if observed is not None:
                peak = max(peak or 0, observed)
            artifact_bytes = max(artifact_bytes, _size(directory))
            if artifact_bytes > budgets.artifact_bytes:
                reason = "artifact_limit"
            elif peak is not None and peak > budgets.rss_bytes:
                reason = "rss_limit"
            elif monotonic() - before > budgets.wall_seconds:
                reason = "timeout"
            if reason or process.poll() is not None:
                break
            sleep(0.05)
    finally:
        _stop_group(process)
        for reader in readers:
            reader.join(timeout=2)
        for stream in (process.stdout, process.stderr):
            if stream is not None:
                stream.close()
    return {
        "limit": reason,
        "exit_code": process.returncode,
        "rss_peak_bytes": peak,
        "rss_enforcement": "enforced"
        if supported and peak is not None
        else "unenforced",
        "peak_artifact_bytes": artifact_bytes,
        "supervised_seconds": monotonic() - before,
    }


def _launch(
    directory: Path, budgets: Budgets, database_url: str | None
) -> dict[str, Any]:
    env = dict(os.environ)
    env.pop("PALIMPSEST_TEST_DATABASE_URL", None)
    env.pop("COVERAGE_PROCESS_START", None)
    env["COVERAGE_FILE"] = str(directory / "coverage.data")
    if database_url is not None:
        env["PALIMPSEST_TEST_DATABASE_URL"] = database_url
    return supervise(
        directory,
        (
            sys.executable,
            "-m",
            "coverage",
            "run",
            "-m",
            "tests.benchmarks.v4_population_worker",
            str(directory / "request.json"),
        ),
        env,
        budgets,
    )


def _worker_result(
    directory: Path, cell: PopulationCell, mode: str, boundary: int
) -> tuple[dict[str, Any], str]:
    result, checksum = load_document(directory / "worker.json")
    fixture = cell.manifest(build_population_config(cell))
    if (
        result.get("schema") != RESULT_SCHEMA
        or result.get("mode") != mode
        or not isinstance(result.get("fixture"), dict)
        or any(result["fixture"].get(key) != value for key, value in fixture.items())
        or not isinstance(result.get("ticks"), list)
        or len(result["ticks"]) != boundary
        or not 0 <= boundary <= cell.ticks
        or not isinstance(result.get("science"), dict)
    ):
        raise ValueError("population_worker_result_invalid")
    return result, checksum


async def run_attempt(
    root: Path,
    cell: PopulationCell,
    mode: str,
    *,
    budgets: Budgets,
    source_digest: str,
    database_url: str | None,
    skip: str | None = None,
) -> tuple[dict[str, Any], str]:
    directory = attempt_path(root, cell, mode)
    directory.mkdir(exist_ok=False)
    seal(
        directory / "request.json",
        {"schema": REQUEST_SCHEMA, "mode": mode, **cell.identity()},
    )
    status = "not_run" if skip else "setup_failure"
    reason = skip
    checksums = None
    counters = None
    cleanup_failure: list[str] = []
    before = monotonic()
    if skip is None:
        _LOG.info("population_attempt_start id=%s", directory.name)
        try:
            if cell.lane.durable and not database_url:
                reason = "database_unconfigured"
            elif cell.lane.durable:
                assert database_url is not None
                async with isolated_database(database_url, cleanup_failure) as target:
                    counters = await asyncio.to_thread(
                        _launch, directory, budgets, target
                    )
            else:
                counters = await asyncio.to_thread(_launch, directory, budgets, None)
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
                if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9_]{1,99}", code):
                    reason = code
            except (ValueError, OSError):
                pass
        else:
            try:
                if not started:
                    raise ValueError("population_measurement_marker_missing")
                _, checksums = _worker_result(directory, cell, mode, boundary)
                status = "completed"
            except (ValueError, OSError, TypeError, KeyError):
                status = "invalid_result"
                reason = "worker_record_invalid"
    record = {
        "schema": ATTEMPT_SCHEMA,
        "id": directory.name,
        "source_digest": source_digest,
        "cell": cell.identity(),
        "mode": mode,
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
        "population_attempt_end id=%s status=%s reason=%s boundary=%s",
        directory.name,
        status,
        reason,
        boundary,
    )
    return record, checksum
