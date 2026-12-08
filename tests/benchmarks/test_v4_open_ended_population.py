"""Opt-in driver for the V4-67 open-ended population measurement suite.

Modes:
- ``preflight``: small, fast native execution to validate every code path.
- ``smoke``: one seed, all reviewed arms and routing diagnostics at reduced
  horizons. Not a capacity claim.
- ``pilot``: bounded three-seed diagnostic that runs the durable 256-founder
  high-fidelity cell at the release horizon plus seed-23 reference cells. It
  seals an honest capacity outcome without claiming the full release matrix.
- ``release``: the frozen 256-tick, three-seed matrix. Durable cells require a
  disposable PostgreSQL target; higher tiers run only after 256 qualifies.
"""

from __future__ import annotations

import asyncio
import json
import os
import platform
import subprocess
import sys
import time
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from typing import Any, cast

import pytest

from simulation.models import RunId
from simulation.runner import SimulationRunner
from simulation.runner_models import RunnerStopReasonCode
from tests.benchmarks.v4_open_ended_fidelity import build_fidelity_arms
from tests.benchmarks.v4_open_ended_population import (
    BUDGETS,
    HIGHER_TIERS,
    MANIFEST_SCHEMA,
    POPULATION_SEEDS,
    POPULATION_TICKS,
    PROVIDER_ARMS,
    REFERENCE_SIZES,
    REPORT_SCHEMA,
    TARGET_SIZES,
    PopulationMeasurementCell,
    arm_order,
    build_measurement_config,
    plan_document,
)
from tests.benchmarks.v4_open_ended_population_report import build_report
from tests.benchmarks.v4_open_ended_population_supervisor import (
    run_measurement_attempt,
)
from tests.benchmarks.v4_population_parity import canonical_json, digest
from tests.benchmarks.v4_population_supervisor import Budgets, seal

pytestmark = [pytest.mark.integration, pytest.mark.scale]
_ROOT = Path(__file__).resolve().parents[2]
_ENV = "PALIMPSEST_POP_SCALE"
_OUTPUT = "PALIMPSEST_POP_SCALE_OUTPUT"
_MODE = "PALIMPSEST_OPEN_ENDED_POP_MODE"
_TICKS = "PALIMPSEST_OPEN_ENDED_POP_TICKS"


def _git(*command: str) -> bytes:
    return subprocess.check_output(("git", *command), cwd=_ROOT)


def _optional_counter(path: str) -> str | None:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def _preflight(
    root: Path, mode: str, database_url: str | None
) -> dict[str, Any]:
    allowed = (
        "src",
        "alembic",
        "pyproject.toml",
        "alembic.ini",
        "tests/benchmarks",
        "tests/simulation_helpers.py",
    )
    paths = _git(
        "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *allowed
    )
    files = {}
    for relative in sorted(set(os.fsdecode(paths).split("\x00")) - {""}):
        path = _ROOT / relative
        if (
            path.is_file()
            and not path.is_symlink()
            and path.suffix in (".py", ".ini", ".toml", ".json")
        ):
            files[relative] = digest(path.read_bytes())
    dirty = bool(_git("status", "--porcelain", "--", *allowed))
    cpu = next(
        (
            line.partition(":")[2].strip()
            for line in (_optional_counter("/proc/cpuinfo") or "").splitlines()
            if line.startswith("model name")
        ),
        platform.machine(),
    )
    return {
        "schema": MANIFEST_SCHEMA,
        "mode": mode,
        "source_revision": _git("rev-parse", "HEAD").decode().strip(),
        "source_digest": digest(canonical_json(files)),
        "source_dirty": dirty,
        "source_files": files,
        "environment": {
            "python": sys.version.split()[0],
            "coverage": version("coverage"),
            "os": platform.platform(),
            "cpu": cpu,
            "allowed_cores": sorted(os.sched_getaffinity(0))
            if hasattr(os, "sched_getaffinity")
            else None,
            "cpu_quota": _optional_counter("/sys/fs/cgroup/cpu.max"),
            "memory_limit": _optional_counter("/sys/fs/cgroup/memory.max"),
            "memory_bytes": os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE"),
            "artifact_filesystem_device": root.stat().st_dev,
            "database_configured": bool(database_url),
            "production_log_level": "ERROR",
        },
        "thresholds": BUDGETS,
        "budgets": asdict(Budgets()),
    }


def _make_root(root: Path, mode: str) -> None:
    if mode not in (
        "preflight",
        "smoke",
        "pilot",
        "release",
    ) or root.resolve().is_relative_to(_ROOT):
        raise ValueError("measurement_output_or_mode_invalid")
    root.mkdir(exist_ok=False)


def _cells(mode: str, ticks: int) -> tuple[PopulationMeasurementCell, ...]:
    if mode == "preflight":
        return (
            PopulationMeasurementCell(
                "reference-32", "reviewed-high", "reviewed_v4", 32, 23, ticks
            ),
            PopulationMeasurementCell(
                "target-128", "reviewed-event", "reviewed_v4", 128, 23, ticks
            ),
            PopulationMeasurementCell(
                "target-128", "reviewed-routine", "reviewed_v4", 128, 23, ticks
            ),
            PopulationMeasurementCell(
                "target-128", "reviewed-scheduler", "reviewed_v4", 128, 23, ticks
            ),
            PopulationMeasurementCell(
                "routing-128", "routing", "provider_capable", 128, 23, ticks
            ),
        )
    seeds = POPULATION_SEEDS if mode in ("release", "pilot") else (POPULATION_SEEDS[0],)
    if mode == "pilot":
        pilot_cells: list[PopulationMeasurementCell] = []
        for size in REFERENCE_SIZES:
            for seed in (POPULATION_SEEDS[0],):
                pilot_cells.append(
                    PopulationMeasurementCell(
                        f"reference-{size}",
                        "reviewed-high",
                        "reviewed_v4",
                        size,
                        seed,
                        ticks,
                    )
                )
        for seed in seeds:
            pilot_cells.append(
                PopulationMeasurementCell(
                    "target-256",
                    "reviewed-high",
                    "reviewed_v4",
                    256,
                    seed,
                    ticks,
                    durable=True,
                )
            )
        return tuple(pilot_cells)
    cells: list[PopulationMeasurementCell] = []
    for size in REFERENCE_SIZES:
        for seed in seeds:
            cells.append(
                PopulationMeasurementCell(
                    f"reference-{size}",
                    "reviewed-high",
                    "reviewed_v4",
                    size,
                    seed,
                    ticks,
                )
            )
    for size in TARGET_SIZES:
        for seed in seeds:
            for arm in arm_order(seed):
                cells.append(
                    PopulationMeasurementCell(
                        f"target-{size}",
                        arm,
                        "reviewed_v4",
                        size,
                        seed,
                        ticks,
                        durable=mode == "release",
                    )
                )
    for seed in seeds:
        for arm in PROVIDER_ARMS:
            cells.append(
                PopulationMeasurementCell(
                    "routing-128", arm, "provider_capable", 128, seed, ticks
                )
            )
    return tuple(cells)


async def _self_twin() -> dict[str, Any]:
    cell = PopulationMeasurementCell(
        "twin", "reviewed-high", "reviewed_v4", 32, 23, 8
    )
    hashes: list[dict[str, Any]] = []
    for _ in range(2):
        config = build_measurement_config(cell)
        async with await SimulationRunner.from_config(
            config, run_id=RunId("run-v467-twin")
        ) as runner:
            result = await runner.run()
        hashes.append(
            {
                "objective_state_hash": result.objective_state_hash,
                "ticks_committed": result.ticks_committed,
            }
        )
    return {
        "status": "verified" if hashes[0] == hashes[1] else "mismatch",
        "runs": hashes,
    }


async def run_measurement_matrix(
    root: Path, mode: str, database_url: str | None
) -> dict[str, Any]:
    await asyncio.to_thread(_make_root, root, mode)
    preflight = await asyncio.to_thread(_preflight, root, mode, database_url)
    preflight_digest = seal(root / "preflight.json", preflight)
    ticks = int(
        os.environ.get(
            _TICKS, "256" if mode in ("release", "pilot") else "32"
        )
    )
    if mode == "preflight":
        ticks = min(ticks, 16)
    if not 1 <= ticks <= POPULATION_TICKS:
        raise ValueError("measurement_horizon_invalid")
    budgets = Budgets(
        wall_seconds=cast(float, BUDGETS["wall_seconds"]),
        rss_bytes=cast(int, BUDGETS["process_tree_hard_cap_bytes"]),
        artifact_bytes=cast(int, BUDGETS["artifact_bytes"]),
    )
    attempts: list[dict[str, Any]] = []
    for cell in _cells(mode, ticks):
        record, checksum = await run_measurement_attempt(
            root,
            cell,
            budgets=budgets,
            source_digest=preflight["source_digest"],
            database_url=database_url,
            skip=None
            if (not cell.durable or database_url)
            else "database_unconfigured",
        )
        attempts.append({"path": f"{record['id']}/attempt.json", "digest": checksum})
    twin = await _self_twin()
    manifest: dict[str, Any] = {
        "schema": MANIFEST_SCHEMA,
        "plan": plan_document(),
        "preflight": preflight,
        "preflight_digest": preflight_digest,
        "mode": mode,
        "ticks": ticks,
        "attempts": attempts,
        "self_twin": twin,
        "higher_tiers": [],
    }
    manifest_path = root / "manifest.json"
    manifest_digest = seal(manifest_path, manifest)
    report = build_report(manifest_path)
    if mode == "release" and report["status"] == "qualified":
        for size in HIGHER_TIERS:
            rows: list[Any] = []
            for seed in POPULATION_SEEDS:
                cell = PopulationMeasurementCell(
                    f"higher-{size}",
                    "reviewed-high",
                    "reviewed_v4",
                    size,
                    seed,
                    POPULATION_TICKS,
                    durable=True,
                )
                record, checksum = await run_measurement_attempt(
                    root,
                    cell,
                    budgets=budgets,
                    source_digest=preflight["source_digest"],
                    database_url=database_url,
                )
                attempts.append(
                    {"path": f"{record['id']}/attempt.json", "digest": checksum}
                )
                rows.append(record["id"])
            manifest["higher_tiers"].append({"founders": size, "attempts": rows})
        manifest_path = root / "manifest-v2.json"
        manifest_digest = seal(manifest_path, manifest)
        report = build_report(manifest_path)
    report_digest = seal(root / "report.json", report)
    observed_source = await asyncio.to_thread(_preflight, root, mode, database_url)
    if preflight["source_digest"] != observed_source["source_digest"]:
        raise ValueError("measurement_measured_source_changed")
    return {
        "manifest": manifest,
        "manifest_digest": manifest_digest,
        "report": report,
        "report_digest": report_digest,
    }


async def test_open_ended_population_measurement() -> None:
    if os.environ.get(_ENV) != "1":
        pytest.skip("set PALIMPSEST_POP_SCALE=1 to run the open-ended population suite")
    output = os.environ.get(_OUTPUT) or os.environ.get(
        "PALIMPSEST_OPEN_ENDED_SCALE_ROOT"
    )
    if not output:
        pytest.fail("PALIMPSEST_POP_SCALE_OUTPUT is required")
    mode = os.environ.get(_MODE, "smoke")
    root = await asyncio.to_thread(lambda: Path(output).absolute())
    artifact = await run_measurement_matrix(
        root,
        mode,
        os.environ.get("PALIMPSEST_TEST_DATABASE_URL"),
    )
    report = artifact["report"]
    assert report["schema"] == REPORT_SCHEMA
    assert report["manifest_digest"] == artifact["manifest_digest"]
    assert artifact["manifest"]["self_twin"]["status"] == "verified"
    if mode == "release":
        assert report["status"] == "qualified", report["capacity"]
    else:
        assert report["status"] in {"tested_incomplete", "unverified"}


@pytest.mark.skipif(
    not os.environ.get("PALIMPSEST_OPEN_ENDED_SCALE"),
    reason="opt-in lower-tier diagnostic",
)
async def test_lower_tier_fidelity_diagnostic(tmp_path: Path) -> None:
    arms = build_fidelity_arms(founders=32, ticks=16)
    rows: list[dict[str, object]] = []
    for arm in arms:
        started = time.monotonic()
        async with await SimulationRunner.from_config(
            arm.config, run_id=RunId(f"run-fid-{arm.arm_id}")
        ) as runner:
            result = await runner.run()
        elapsed = time.monotonic() - started
        rows.append(
            {
                "arm_id": arm.arm_id,
                "family": arm.family,
                "wire_schema_version": arm.config.wire_schema_version,
                "ticks_committed": result.ticks_committed,
                "objective_state_hash": result.objective_state_hash,
                "agent_count": len(arm.config.agents),
                "elapsed_seconds": elapsed,
                "seconds_per_agent_tick": elapsed
                / max(1, result.ticks_committed * len(arm.config.agents)),
            }
        )
        assert result.ticks_committed == 16
        assert len(arm.config.agents) == 32
    assert {row["arm_id"] for row in rows} == {arm.arm_id for arm in arms}
    root = Path(os.environ.get("PALIMPSEST_OPEN_ENDED_SCALE_ROOT", str(tmp_path)))
    await asyncio.to_thread(root.mkdir, parents=True, exist_ok=True)
    payload = (
        json.dumps(
            {
                "schema": "open-ended-fidelity-diagnostic-v1",
                "tier": "lower",
                "founders": 32,
                "ticks": 16,
                "rows": rows,
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    await asyncio.to_thread(
        (root / "lower-tier-diagnostic.json").write_text, payload, encoding="utf-8"
    )


@pytest.mark.skipif(
    not os.environ.get("PALIMPSEST_OPEN_ENDED_SCALE_256"),
    reason="opt-in 256-founder live-owner diagnostic",
)
async def test_256_founder_live_owner_diagnostic(tmp_path: Path) -> None:
    """In-memory 256-founder/256-tick diagnostic; not the durable release gate."""
    config = build_measurement_config(
        PopulationMeasurementCell(
            "twin", "reviewed-high", "reviewed_v4", 256, 23, 256
        )
    )
    async with await SimulationRunner.from_config(
        config, run_id=RunId("run-fid-256-live")
    ) as runner:
        await runner.initialize_finalized_boundary()
        counts: list[int] = []
        aborted = False
        for _ in range(256):
            receipt = await runner.run_tick()
            if receipt.status.value == "aborted":
                aborted = True
                break
            counts.append(runner.active_runtime_count)
        stop = (
            RunnerStopReasonCode.MAX_TICKS
            if not aborted
            else RunnerStopReasonCode.COGNITION_FAILURE
        )
        result = await runner.finish_run(stop)
        qualified = not aborted and result.ticks_committed == 256 and min(counts) >= 200
        assert qualified or aborted
        payload = {
            "schema": "open-ended-live-owner-diagnostic-v1",
            "fixture": "open-ended-population-sites-v1",
            "founders": 256,
            "requested_ticks": 256,
            "ticks_committed": result.ticks_committed,
            "minimum_live_owners": min(counts) if counts else 0,
            "maximum_live_owners": max(counts) if counts else 0,
            "objective_state_hash": result.objective_state_hash,
            "mode": "in_memory",
            "status": "qualified" if qualified else "unqualified_cognition_failure",
        }
    root = Path(os.environ.get("PALIMPSEST_OPEN_ENDED_SCALE_ROOT", str(tmp_path)))
    await asyncio.to_thread(root.mkdir, parents=True, exist_ok=True)
    await asyncio.to_thread(
        (root / "live-owner-256-diagnostic.json").write_text,
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
