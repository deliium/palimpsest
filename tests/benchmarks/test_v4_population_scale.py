"""Opt-in serial driver for the V4 live-population baseline."""

from __future__ import annotations

import asyncio
import os
import platform
import subprocess
import sys
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from typing import Any

import pytest

from tests.benchmarks.v4_population_envelope import (
    MANIFEST_SCHEMA,
    THRESHOLDS,
    build_envelope,
    evaluate_tier,
)
from tests.benchmarks.v4_population_parity import (
    canonical_json,
    compare_population_science,
    compare_population_twins,
    digest,
)
from tests.benchmarks.v4_population_supervisor import (
    PAIR_SCHEMA,
    Budgets,
    isolated_database,
    load_document,
    run_attempt,
    seal,
    supervise,
)
from tests.benchmarks.v4_population_workloads import (
    BASELINE_TICKS,
    CAPACITY_LANES,
    SEEDS,
    SMOKE_FOUNDERS,
    SMOKE_TICKS,
    TIERS,
    PopulationCell,
    PopulationLane,
)

pytestmark = [pytest.mark.integration, pytest.mark.scale]
_ROOT = Path(__file__).resolve().parents[2]


def _git(*command: str) -> bytes:
    return subprocess.check_output(("git", *command), cwd=_ROOT)


def _optional_counter(path: str) -> str | None:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def _preflight(
    root: Path, mode: str, database_url: str | None, coverage_active: bool
) -> dict[str, Any]:
    allowed = (
        "src",
        "alembic",
        "pyproject.toml",
        "alembic.ini",
        "tests/benchmarks",
        "tests/simulation_helpers.py",
        "tests/unit/test_v4_population_scale.py",
        "tests/unit/test_infrastructure_experiment.py",
        "tests/unit/test_scientific_institutions_scenario.py",
        "tests/unit/test_supply_chain_mechanics.py",
        "tests/integration/test_episodic_memory_pgvector.py",
        "tests/fakes/resilience_disaster_fixture.py",
    )
    paths = _git(
        "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *allowed
    )
    files: dict[str, str] = {}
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
            "parent_pytest_coverage_active": coverage_active,
            "child_coverage": "per_attempt",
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
            "database_resource_limit": "external_not_measured",
            "production_log_level": "ERROR",
        },
        "thresholds": THRESHOLDS,
        "budgets": asdict(Budgets()),
    }


def _make_root(root: Path, mode: str) -> None:
    if mode not in ("smoke", "baseline") or root.resolve().is_relative_to(_ROOT):
        raise ValueError("population_output_or_mode_invalid")
    root.mkdir(exist_ok=False)


async def _diagnostic(
    root: Path,
    name: str,
    args: tuple[str, ...],
    *,
    budgets: Budgets,
    database_url: str | None = None,
    result_name: str,
) -> dict[str, Any]:
    directory = root / f"diagnostic-{name}"
    await asyncio.to_thread(directory.mkdir, exist_ok=False)
    env = dict(os.environ)
    env.pop("COVERAGE_PROCESS_START", None)
    env.pop("PALIMPSEST_TEST_DATABASE_URL", None)
    env["COVERAGE_FILE"] = str(directory / "coverage.data")
    command = (sys.executable, "-m", "coverage", "run", "-m", *args)
    cleanup: list[str] = []
    counters = None
    report = None
    reason = None
    try:
        if database_url is not None:
            async with isolated_database(database_url, cleanup) as target:
                env["PALIMPSEST_TEST_DATABASE_URL"] = target
                counters = await asyncio.to_thread(
                    supervise, directory, command, env, budgets
                )
        else:
            counters = await asyncio.to_thread(
                supervise, directory, command, env, budgets
            )
        if counters["limit"] or counters["exit_code"] != 0:
            reason = counters["limit"] or "diagnostic_nonzero_exit"
        else:
            report_path = directory / result_name
            if name == "v3-suite":
                report = {"suite_digest": digest(report_path.read_bytes())}
            else:
                report, _ = load_document(report_path)
    except Exception as exc:
        reason = type(exc).__name__
    return {
        "status": "measured" if reason is None and not cleanup else "unverified",
        "reason": reason,
        "supervisor": counters,
        "cleanup_failure": cleanup,
        "result": report,
    }


async def run_population_matrix(
    root: Path, mode: str, database_url: str | None, coverage_active: bool
) -> tuple[
    dict[str, Any],
    dict[PopulationLane, list[tuple[dict[str, Any], dict[str, Any] | None]]],
]:
    """Schedule isolated baseline cells in predeclared order and seal evidence."""
    await asyncio.to_thread(_make_root, root, mode)
    preflight = _preflight(root, mode, database_url, coverage_active)
    preflight_digest = seal(root / "preflight.json", preflight)
    attempts: list[dict[str, Any]] = []
    pairs: list[dict[str, Any]] = []
    comparisons: dict[str, Any] = {}
    diagnostics: dict[str, Any] = {}
    budgets = Budgets()

    async def attempt(
        cell: PopulationCell, worker_mode: str, skip: str | None = None
    ) -> tuple[dict[str, Any], dict[str, Any] | None, str]:
        record, checksum = await run_attempt(
            root,
            cell,
            worker_mode,
            budgets=budgets,
            source_digest=preflight["source_digest"],
            database_url=database_url,
            skip=skip,
        )
        attempts.append({"path": f"{record['id']}/attempt.json", "digest": checksum})
        worker = None
        if record["status"] == "completed":
            worker, _ = load_document(root / record["id"] / "worker.json")
        return record, worker, checksum

    async def twins(
        cell: PopulationCell, seed_index: int = 0, skip: str | None = None
    ) -> list[tuple[dict[str, Any], dict[str, Any] | None]]:
        order = ("reference", "profiled")
        if seed_index % 2:
            order = order[::-1]
        results = {mode: await attempt(cell, mode, skip) for mode in order}
        reference, left, first = results["reference"]
        profiled, right, second = results["profiled"]
        mismatches = (
            list(compare_population_twins(left, right))
            if left and right
            else ["twin_unavailable"]
        )
        path = root / f"{reference['id']}-pair.json"
        pair_checksum = seal(
            path,
            {
                "schema": PAIR_SCHEMA,
                "reference": reference["id"],
                "reference_digest": first,
                "profiled": profiled["id"],
                "profiled_digest": second,
                "mismatches": mismatches,
            },
        )
        pairs.append({"path": path.name, "digest": pair_checksum})
        return [(reference, left), (profiled, right)]

    smoke = {
        lane: await twins(PopulationCell(lane, SMOKE_FOUNDERS, SEEDS[0], SMOKE_TICKS))
        for lane in CAPACITY_LANES
    }
    _, capture_off, _ = await attempt(
        PopulationCell(PopulationLane.RESEARCH, SMOKE_FOUNDERS, SEEDS[0], SMOKE_TICKS),
        "capture-off",
    )
    core = smoke[PopulationLane.CORE][0][1]
    durable = smoke[PopulationLane.DURABLE][0][1]
    research = smoke[PopulationLane.RESEARCH][0][1]
    for name, left, right in (
        ("core_durable", core, durable),
        ("capture_on_off", research, capture_off),
    ):
        if left is None or right is None:
            comparisons[name] = {
                "status": "unverified",
                "mismatches": ["attempt_unavailable"],
            }
        else:
            mismatches = compare_population_science(
                left, right, cross_backend=name == "core_durable"
            )
            comparisons[name] = {
                "status": "mismatch" if mismatches else "verified",
                "mismatches": list(mismatches),
            }
    if mode == "baseline":
        for lane in CAPACITY_LANES:
            left, right = (worker for _, worker in smoke[lane])
            paired_smoke = (
                left is not None
                and right is not None
                and not compare_population_twins(left, right)
            )
            proof = {
                PopulationLane.DURABLE: "core_durable",
                PopulationLane.RESEARCH: "capture_on_off",
            }.get(lane)
            advance = bool(
                paired_smoke
                and (proof is None or comparisons[proof]["status"] == "verified")
                and (
                    not lane.durable
                    or (
                        left is not None
                        and left["replay"]["status"] == "verified"
                    )
                )
            )
            skip_reason = "smoke_unverified"
            for size in TIERS:
                tier: list[tuple[dict[str, Any], dict[str, Any] | None]] = []
                for seed_index, seed in enumerate(SEEDS):
                    tier.extend(
                        await twins(
                            PopulationCell(lane, size, seed, BASELINE_TICKS),
                            seed_index,
                            None if advance else skip_reason,
                        )
                    )
                if advance and evaluate_tier(tier)["status"] != "qualified":
                    advance = False
                    skip_reason = "not_reached"
    for founders, ticks in (
        ((32, 64), (128, 128), (512, 128)) if mode == "baseline" else ((32, 64),)
    ):
        fake_cell = PopulationCell(PopulationLane.LLM_FAKE, founders, 23, ticks)
        replay_cell = PopulationCell(PopulationLane.LLM_REPLAY, founders, 23, ticks)
        fake_record, fake, _ = await attempt(fake_cell, "profiled")
        replay_record, replay, _ = await attempt(replay_cell, "profiled")
        evidence: dict[str, tuple[dict[str, Any] | None, str | None]] = {}
        for name, record in (("fake", fake_record), ("replay", replay_record)):
            path = root / record["id"] / "provider_diagnostic.json"
            try:
                value, checksum = load_document(path)
            except (OSError, ValueError):
                evidence[name] = (None, None)
            else:
                evidence[name] = (value, checksum)
        if any(value is None for value, _ in evidence.values()):
            diagnostics[f"provider-{founders}"] = {
                "status": "unverified",
                "reason": "probe_unavailable",
                "runner_status": [fake_record["status"], replay_record["status"]],
            }
        else:
            fake_diag, replay_diag = (evidence[name][0] for name in ("fake", "replay"))
            assert fake_diag is not None and replay_diag is not None
            fake_probe = fake_diag.get("probe")
            replay_probe = replay_diag.get("probe")
            bindings = [fake_diag.get("binding"), replay_diag.get("binding")]
            probes_verified = bool(
                type(fake_probe) is dict
                and type(replay_probe) is dict
                and fake_probe.get("status") == replay_probe.get("status") == "verified"
                and fake_probe.get("call_count") == replay_probe.get("call_count")
                and fake_probe.get("call_count")
            )
            diagnostics[f"provider-{founders}"] = {
                "status": "verified"
                if probes_verified
                and bindings[0] == bindings[1]
                and bindings[0] in {"runner_provider_bound", "runner_provider_unbound"}
                else "unverified",
                "runner_binding": bindings,
                "probe_digests": {
                    name: evidence[name][1] for name in ("fake", "replay")
                },
                "runner_status": [fake_record["status"], replay_record["status"]],
                "runner_science_equal": (
                    fake["science"] == replay["science"]
                    if fake is not None and replay is not None
                    else None
                ),
                "probe": {"fake": fake_probe, "replay": replay_probe},
            }
    if mode == "baseline":
        module = "tests.benchmarks.v4_population_diagnostics"
        for count in (128, 512):
            name = f"pgvector-{count}"
            diagnostics[name] = (
                await _diagnostic(
                    root,
                    name,
                    (
                        module,
                        str(count),
                        str(root / f"diagnostic-{name}" / "result.json"),
                    ),
                    budgets=budgets,
                    database_url=database_url,
                    result_name="result.json",
                )
                if database_url
                else {"status": "unverified", "reason": "database_unconfigured"}
            )
        diagnostics["native-fixtures"] = await _diagnostic(
            root,
            "native-fixtures",
            (
                module,
                "fixtures",
                str(root / "diagnostic-native-fixtures" / "result.json"),
            ),
            budgets=budgets,
            result_name="result.json",
        )
        diagnostics["v3-suite"] = await _diagnostic(
            root,
            "v3-suite",
            (
                "research_runner",
                "civilization-benchmark",
                "run",
                "--profile",
                "smoke",
                "--lane",
                "mechanism",
                "--timeout-seconds",
                str(budgets.wall_seconds),
                "--output",
                str(root / "diagnostic-v3-suite" / "suite"),
                "--code-revision",
                preflight["source_revision"],
                "--source-artifact-digest",
                preflight["source_digest"],
            ),
            budgets=budgets,
            result_name="suite/suite.json",
        )
    index: dict[str, Any] = {
        **preflight,
        "preflight_digest": preflight_digest,
        "attempts": attempts,
        "pairs": pairs,
        "smoke_comparisons": comparisons,
        "diagnostics": diagnostics,
    }
    observed_source = _preflight(root, mode, database_url, coverage_active)[
        "source_digest"
    ]
    if preflight["source_digest"] != observed_source:
        raise ValueError("population_measured_source_changed")
    seal(root / "manifest.json", index)
    return build_envelope(root / "manifest.json"), smoke


@pytest.mark.asyncio
async def test_population_scale() -> None:
    if os.environ.get("PALIMPSEST_POP_SCALE") != "1":
        pytest.skip("set PALIMPSEST_POP_SCALE=1 to run the population benchmark")
    output = os.environ.get("PALIMPSEST_POP_SCALE_OUTPUT")
    if not output:
        pytest.fail("PALIMPSEST_POP_SCALE_OUTPUT is required")
    from coverage import Coverage

    mode = os.environ.get("PALIMPSEST_POP_SCALE_MODE", "smoke")
    envelope, smoke = await run_population_matrix(
        await asyncio.to_thread(Path(output).absolute),
        mode,
        os.environ.get("PALIMPSEST_TEST_DATABASE_URL"),
        Coverage.current() is not None,
    )
    assert envelope["mode"] == mode
    assert all(
        record["status"] == "completed" for record, _ in smoke[PopulationLane.CORE]
    )
    reference, profiled = [worker for _, worker in smoke[PopulationLane.CORE]]
    assert reference is not None and profiled is not None
    assert compare_population_twins(reference, profiled) == ()
