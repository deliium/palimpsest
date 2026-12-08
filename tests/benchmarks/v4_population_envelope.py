"""Derive an auditable population envelope from sealed pre-optimization evidence."""

from __future__ import annotations

import logging
import math
import re
import sys
from pathlib import Path
from typing import Any

from tests.benchmarks.v4_population_parity import (
    canonical_json,
    compare_population_twins,
    digest,
)
from tests.benchmarks.v4_population_profiling import nearest_rank
from tests.benchmarks.v4_population_supervisor import (
    ATTEMPT_SCHEMA,
    PAIR_SCHEMA,
    attempt_path,
    load_document,
    seal,
)
from tests.benchmarks.v4_population_worker import RESULT_SCHEMA
from tests.benchmarks.v4_population_workloads import (
    BASELINE_TICKS,
    CAPACITY_LANES,
    SEEDS,
    SHAPE,
    TIERS,
    WARMUP_TICKS,
    PopulationCell,
    PopulationLane,
)

MANIFEST_SCHEMA = "v4-population-scale-manifest-v1"
ENVELOPE_SCHEMA = "v4-population-scale-envelope-v1"
THRESHOLDS = {
    "warmup_ticks": WARMUP_TICKS,
    "tick_p95_ms": 1000,
    "worker_rss_bytes": 3 * 1024**3,
    "query_p95_ms": 250,
    "query_min_samples": 30,
    "terminal_analytics_ms": 60_000,
    "profiler_ratio_flag": 1.10,
}
_STATUSES = {
    "completed",
    "timeout",
    "rss_limit",
    "artifact_limit",
    "setup_failure",
    "worker_failure",
    "invalid_result",
    "not_run",
}
_QUERY_NAMES = ("observer_state", "analytics_summary", "analytics_windows")
_MODES = ("reference", "profiled")
_LOG = logging.getLogger(__name__)


def _number(value: object) -> bool:
    if type(value) is int:
        return math.isfinite(value) and value >= 0
    if type(value) is float:
        return math.isfinite(value) and value >= 0
    return False


def _reading(
    attempt: dict[str, Any], worker: dict[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    founders = attempt["cell"]["founders"]
    horizon = attempt["cell"]["ticks"]
    lane = PopulationLane(attempt["cell"]["lane"])
    research = lane is PopulationLane.RESEARCH
    floor = (9 * founders + 9) // 10
    reasons: list[str] = []
    ticks = worker["ticks"]
    service = worker["tick_ms"]
    callbacks = worker["callback_ms"]
    if (
        [row["tick"] for row in ticks] != list(range(horizon))
        or attempt["last_finalized_boundary"] != horizon
        or len(service) != horizon
        or not all(_number(value) for value in service)
        or (
            research
            and (
                len(callbacks) != horizon
                or not all(_number(value) for value in callbacks)
            )
        )
        or (not research and callbacks)
    ):
        return {}, ["measurement_window_incomplete"]
    window = ticks[WARMUP_TICKS:]
    sums = [
        service[index] + (callbacks[index] if research else 0)
        for index in range(WARMUP_TICKS, horizon)
    ]
    total = sum(sums)
    if total <= 0 or not _number(total):
        return {}, ["measurement_window_invalid"]
    for key in (
        "live",
        "active",
        "eligible",
        "events",
        "admissions",
        "deaths",
        "finalized",
        "submitted",
        "resolved",
    ):
        if any(type(row.get(key)) is not int or row[key] < 0 for row in ticks):
            raise ValueError("malformed_tick_counter")
    live_min = min(row["live"] for row in window)
    active_min = min(row["active"] for row in window)
    admissions = sum(row["admissions"] for row in ticks)
    if live_min < floor:
        reasons.append("live_floor")
    if active_min < floor:
        reasons.append("active_floor")
    if not admissions:
        reasons.append("no_admitted_entry")
    if worker["terminal_decisions"]:
        reasons.append("terminal_cognition")
    if lane.durable:
        replay = worker.get("replay")
        classification = replay.get("classification") if type(replay) is dict else None
        if (
            type(replay) is not dict
            or replay.get("status") not in ("verified", "divergence")
            or bool(replay.get("missing_observations"))
            or type(classification) is not dict
            or type(classification.get("objective_mismatches")) not in (list, tuple)
            or type(classification.get("observation_divergences")) not in (list, tuple)
            or (replay["status"] == "verified")
            != (
                not classification["objective_mismatches"]
                and not classification["observation_divergences"]
            )
        ):
            reasons.append("durable_evidence_incomplete")
        else:
            if classification["objective_mismatches"]:
                reasons.append("replay_objective_mismatch")
            if classification["observation_divergences"]:
                reasons.append("replay_observation_divergence")
        if not worker["sql_statements"] or attempt["cleanup_failure"]:
            reasons.append("durable_evidence_incomplete")
    if research and not worker["coverage"].get("native_complete"):
        reasons.append("native_research_coverage_incomplete")
    if research and (
        not set(_QUERY_NAMES) <= set(worker["queries"])
        or not _number(worker["analytics_terminal_ms"])
    ):
        reasons.append("research_probe_incomplete")
    rss = attempt["supervisor"].get("rss_peak_bytes")
    stats: dict[str, Any] = {
        "warmup_ticks": WARMUP_TICKS,
        "timed_ticks": len(window),
        "service_ms": total,
        "ticks_per_second": 1000 * len(window) / total,
        "decisions_per_second": 1000 * sum(row["active"] for row in window) / total,
        "p50_ms": nearest_rank(sums, 0.50),
        "p95_ms": nearest_rank(sums, 0.95),
        "founders": founders,
        "required_floor": floor,
        "minimum_live": live_min,
        "minimum_active": active_min,
        "admissions": admissions,
        "deaths": sum(row["deaths"] for row in ticks),
        "worker_ms": worker["worker_ms"],
        "worker_rss_bytes": rss,
        "artifact_bytes": attempt["supervisor"].get("peak_artifact_bytes"),
        "events": sum(row["events"] for row in window),
        "sql_statements_worker": worker["sql_statements"],
        "queries": {},
        "analytics_terminal_ms": worker["analytics_terminal_ms"],
    }
    if attempt["mode"] == "reference":
        if (
            not _number(rss)
            or not rss
            or attempt["supervisor"].get("rss_enforcement") != "enforced"
        ):
            reasons.append("worker_rss_unavailable")
        elif rss > THRESHOLDS["worker_rss_bytes"]:
            reasons.append("worker_rss_budget")
        if stats["p95_ms"] > THRESHOLDS["tick_p95_ms"]:
            reasons.append("tick_p95_budget")
        if _number(stats["analytics_terminal_ms"]) and (
            stats["analytics_terminal_ms"] > THRESHOLDS["terminal_analytics_ms"]
        ):
            reasons.append("analytics_terminal_budget")
    for name in _QUERY_NAMES if research else ():
        samples = worker["queries"].get(name, {}).get("warm", ())
        if any(
            not isinstance(row, (tuple, list))
            or len(row) != 2
            or not _number(row[0])
            or type(row[1]) is not int
            or row[1] <= 0
            for row in samples
        ):
            raise ValueError("population_query_sample_invalid")
        stats["queries"][name] = {"sample_count": len(samples)}
        if len(samples) < THRESHOLDS["query_min_samples"]:
            reasons.append(f"{name}_samples_missing")
            continue
        p95 = nearest_rank([row[0] for row in samples], 0.95)
        stats["queries"][name]["p95_ms"] = p95
        if attempt["mode"] == "reference" and p95 > THRESHOLDS["query_p95_ms"]:
            reasons.append(f"{name}_p95_budget")
    return stats, reasons


def evaluate_tier(
    attempts: list[tuple[dict[str, Any], dict[str, Any] | None]]
) -> dict[str, Any]:
    """Evaluate one fixed lane/tier. Driver and offline publication share this."""
    if not attempts:
        raise ValueError("empty_population_tier")
    first = attempts[0][0]["cell"]
    lane = PopulationLane(first["lane"])
    size = first["founders"]
    if lane not in CAPACITY_LANES or size not in TIERS:
        raise ValueError("diagnostic_cannot_qualify_population_tier")
    by_key: dict[
        tuple[Any, Any], tuple[dict[str, Any], dict[str, Any] | None]
    ] = {}
    for attempt, worker in attempts:
        cell = attempt["cell"]
        key = (cell["seed"], attempt["mode"])
        if (
            cell["lane"] != lane
            or cell["founders"] != size
            or cell["ticks"] != BASELINE_TICKS
            or key in by_key
            or key[0] not in SEEDS
            or key[1] not in _MODES
        ):
            raise ValueError("mixed_or_duplicate_population_tier")
        by_key[key] = (attempt, worker)
    rows: list[dict[str, Any]] = []
    ran = False
    for seed in SEEDS:
        readings: dict[str, dict[str, Any]] = {}
        reasons: dict[str, list[str]] = {}
        workers: dict[str, dict[str, Any]] = {}
        for mode in _MODES:
            if (seed, mode) not in by_key:
                reasons[mode] = ["missing_attempt"]
                continue
            attempt, worker = by_key[seed, mode]
            ran |= attempt["measurement_started"]
            if attempt["status"] != "completed" or worker is None:
                reasons[mode] = [f"{attempt['status']}:{attempt['reason']}"]
                continue
            workers[mode] = worker
            readings[mode], failures = _reading(attempt, worker)
            if failures:
                reasons[mode] = failures
        mismatch = (
            compare_population_twins(workers["reference"], workers["profiled"])
            if len(workers) == 2
            else ("twin_unavailable",)
        )
        if mismatch:
            reasons["parity"] = list(mismatch)
        ratio: float | None = None
        if not mismatch and all(readings.get(mode) for mode in _MODES):
            ratio = (
                readings["profiled"]["service_ms"] / readings["reference"]["service_ms"]
            )
        rows.append(
            {
                "seed": seed,
                "readings": readings,
                "reasons": reasons,
                "profiler_ratio": ratio,
                "profiler_overhead_flag": ratio is not None
                and ratio > THRESHOLDS["profiler_ratio_flag"],
            }
        )
    status = (
        "qualified"
        if all(not row["reasons"] for row in rows)
        else ("tested_incomplete" if ran else "unverified")
    )
    p95s = [
        row["readings"]["reference"]["p95_ms"]
        for row in rows
        if row["readings"].get("reference")
    ]
    return {
        "lane": lane.value,
        "founders": size,
        "status": status,
        "seeds": rows,
        "worst_reference_p95_ms": max(p95s) if p95s else None,
    }


def _verified(root: Path, relative: str, expected: str) -> dict[str, Any]:
    if not isinstance(relative, str):
        raise ValueError("population_artifact_path_invalid")
    fragment = Path(relative)
    if fragment.is_absolute() or ".." in fragment.parts:
        raise ValueError("population_artifact_escape")
    requested = root / relative
    if requested.is_symlink() or not requested.resolve().is_relative_to(root):
        raise ValueError("population_artifact_escape")
    value, actual = load_document(requested)
    if expected != actual:
        raise ValueError("population_artifact_digest_mismatch")
    return value


def build_envelope(manifest_path: Path) -> dict[str, Any]:
    root = manifest_path.resolve().parent
    manifest: dict[str, Any]
    manifest, checksum = load_document(manifest_path)
    if manifest["schema"] != MANIFEST_SCHEMA or manifest["thresholds"] != THRESHOLDS:
        raise ValueError("population_manifest_invalid")
    if manifest["mode"] not in ("baseline", "smoke"):
        raise ValueError("population_manifest_mode_invalid")
    source_digest = manifest["source_digest"]
    preflight = _verified(root, "preflight.json", manifest["preflight_digest"])
    if (
        preflight != {key: manifest[key] for key in preflight}
        or digest(canonical_json(manifest["source_files"])) != source_digest
    ):
        raise ValueError("population_manifest_provenance_mismatch")
    by_id: dict[
        str, tuple[dict[str, Any], dict[str, Any] | None, str]
    ] = {}
    for item in manifest["attempts"]:
        attempt = _verified(root, item["path"], item["digest"])
        identity = attempt["cell"]
        cell = PopulationCell(
            PopulationLane(identity["lane"]),
            identity["founders"],
            identity["seed"],
            identity["ticks"],
        )
        directory = attempt_path(root, cell, attempt["mode"])
        if (
            attempt["schema"] != ATTEMPT_SCHEMA
            or identity["shape"] != SHAPE
            or attempt["id"] in by_id
            or attempt["source_digest"] != source_digest
            or attempt["status"] not in _STATUSES
            or attempt["id"] != directory.name
            or item["path"] != f"{directory.name}/attempt.json"
            or attempt["limits"] != manifest["budgets"]
            or type(attempt["measurement_started"]) is not bool
            or attempt["mode"] not in (*_MODES, "capture-off")
        ):
            raise ValueError("population_attempt_identity_invalid")
        worker: dict[str, Any] | None = None
        if attempt["status"] == "completed":
            if not attempt["measurement_started"]:
                raise ValueError("population_attempt_unstarted")
            worker = _verified(
                root, f"{directory.name}/worker.json", attempt["worker_digest"]
            )
            if (
                worker["schema"] != RESULT_SCHEMA
                or worker["mode"] != attempt["mode"]
                or any(
                    worker["fixture"][key] != value for key, value in identity.items()
                )
                or not all(
                    isinstance(worker["fixture"].get(name), str)
                    and re.fullmatch("[0-9a-f]{64}", worker["fixture"][name])
                    for name in ("config_fingerprint", "scenario_fingerprint")
                )
            ):
                raise ValueError("population_worker_identity_invalid")
        by_id[attempt["id"]] = attempt, worker, item["digest"]
    paired: set[tuple[str, str]] = set()
    for item in manifest["pairs"]:
        pair = _verified(root, item["path"], item["digest"])
        first, second = (pair["reference"], pair["profiled"])
        first_record, first_worker, first_digest = by_id[first]
        second_record, second_worker, second_digest = by_id[second]
        key = (first, second)
        computed = (
            list(compare_population_twins(first_worker, second_worker))
            if first_worker is not None and second_worker is not None
            else ["twin_unavailable"]
        )
        if (
            pair["schema"] != PAIR_SCHEMA
            or key in paired
            or first_record["cell"] != second_record["cell"]
            or (first_record["mode"], second_record["mode"]) != _MODES
            or pair["reference_digest"] != first_digest
            or pair["profiled_digest"] != second_digest
            or pair["mismatches"] != computed
        ):
            raise ValueError("population_pair_invalid")
        paired.add(key)
    tiers: list[dict[str, Any]] = []
    targets: dict[str, dict[str, object]] = {}
    if manifest["mode"] == "baseline":
        for lane in CAPACITY_LANES:
            largest: int | None = None
            first_nonqualifying: int | None = None
            for size in TIERS:
                cases: list[tuple[dict[str, Any], dict[str, Any] | None]] = []
                for seed in SEEDS:
                    cell = PopulationCell(lane, size, seed, BASELINE_TICKS)
                    pair_names = tuple(
                        attempt_path(root, cell, mode).name for mode in _MODES
                    )
                    if pair_names not in paired:
                        raise ValueError("population_required_pair_missing")
                    cases.extend(by_id[name][:2] for name in pair_names)
                tier = evaluate_tier(cases)
                tiers.append(tier)
                if tier["status"] == "qualified" and first_nonqualifying is None:
                    largest = size
                elif first_nonqualifying is None:
                    first_nonqualifying = size
            targets[lane.value] = {
                "largest_consecutive_qualified_founders": largest,
                "first_nonqualifying_founders": first_nonqualifying,
            }
    return {
        "schema": ENVELOPE_SCHEMA,
        "manifest_digest": checksum,
        "mode": manifest["mode"],
        "thresholds": THRESHOLDS,
        "targets": targets,
        "tiers": tiers,
        "attempt_counts": {
            status: sum(row[0]["status"] == status for row in by_id.values())
            for status in sorted(_STATUSES)
        },
    }


def main() -> int:
    if len(sys.argv) != 3:
        return 2
    logging.basicConfig(level=logging.INFO)
    try:
        result = build_envelope(Path(sys.argv[1]))
        value = seal(Path(sys.argv[2]), result)
    except (ValueError, OSError, TypeError, KeyError) as exc:
        _LOG.error("population_envelope_invalid error_type=%s", type(exc).__name__)
        return 1
    _LOG.info(
        "population_envelope_sealed digest=%s tiers=%s", value, len(result["tiers"])
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
