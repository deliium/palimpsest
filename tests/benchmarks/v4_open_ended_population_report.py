"""Derive the auditable V4-67 population envelope and distortion report."""

from __future__ import annotations

import logging
import math
import sys
from pathlib import Path
from typing import Any, TypeGuard, cast

from tests.benchmarks.v4_open_ended_population import (
    ATTEMPT_SCHEMA,
    BUDGETS,
    CAPACITY_TIER,
    HIGHER_TIERS,
    LIVE_OWNER_FLOOR,
    MANIFEST_SCHEMA,
    POPULATION_SEEDS,
    REFERENCE_SIZES,
    REPORT_SCHEMA,
    REVIEWED_ARMS,
    ROUTING_SIZES,
    TARGET_SIZES,
    TREATMENT_ARMS,
    WARMUP_TICKS,
    WORKER_SCHEMA,
    PopulationMeasurementCell,
)
from tests.benchmarks.v4_open_ended_population_supervisor import (
    measurement_attempt_path,
)
from tests.benchmarks.v4_population_supervisor import load_document, seal

_LOG = logging.getLogger(__name__)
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


def _number(value: object) -> TypeGuard[float]:
    if type(value) not in (int, float):
        return False
    number = cast(float, value)
    return math.isfinite(number) and number >= 0


def _verified(root: Path, relative: str, expected: str) -> dict[str, Any]:
    if not isinstance(relative, str):
        raise ValueError("measurement_artifact_path_invalid")
    fragment = Path(relative)
    if fragment.is_absolute() or ".." in fragment.parts:
        raise ValueError("measurement_artifact_escape")
    requested = root / relative
    if requested.is_symlink() or not requested.resolve().is_relative_to(root):
        raise ValueError("measurement_artifact_escape")
    value, actual = load_document(requested)
    if expected != actual:
        raise ValueError("measurement_artifact_digest_mismatch")
    return value


def _reading(
    attempt: dict[str, Any], worker: dict[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    reasons: list[str] = []
    survivors = worker.get("identity", {})
    replay = worker.get("replay", {})
    routing = worker.get("routing", {})
    if attempt["status"] != "completed" or worker.get("schema") != WORKER_SCHEMA:
        return {}, [f"{attempt['status']}:{attempt['reason']}"]
    if worker.get("aborted_at") is not None:
        reasons.append("cognition_failure")
    if worker.get("ticks_committed") != attempt["cell"]["ticks"]:
        reasons.append("horizon_incomplete")
    if attempt["last_finalized_boundary"] != attempt["cell"]["ticks"]:
        reasons.append("boundary_incomplete")
    p95 = worker.get("tick_p95_ms")
    if not _number(p95):
        reasons.append("tick_p95_missing")
    elif p95 > cast(float, BUDGETS["tick_p95_ms"]):
        reasons.append("tick_p95_budget")
    rss = None
    if isinstance(attempt.get("supervisor"), dict):
        rss = attempt["supervisor"].get("rss_peak_bytes")
    if not _number(rss):
        rss = worker.get("worker_max_rss_bytes")
    if not _number(rss) or not rss:
        reasons.append("worker_rss_unavailable")
    elif rss > cast(float, BUDGETS["worker_rss_bytes"]):
        reasons.append("worker_rss_budget")
    if not _number(attempt.get("outer_seconds")):
        reasons.append("wall_missing")
    elif attempt["outer_seconds"] > BUDGETS["wall_seconds"]:
        reasons.append("wall_budget")
    if int(worker.get("minimum_live", 0)) < LIVE_OWNER_FLOOR and int(
        attempt["cell"]["founders"]
    ) >= CAPACITY_TIER:
        reasons.append("live_owner_floor")
    if survivors.get("duplicate_owners") not in (0, None):
        reasons.append("duplicate_owner")
    if survivors.get("retained_founders") != survivors.get("initial_founders"):
        reasons.append("founder_identity_loss")
    replay_required = bool(attempt["cell"]["durable"])
    if replay_required:
        if (
            not isinstance(replay, dict)
            or replay.get("status") != "verified"
            or replay.get("mismatches")
        ):
            reasons.append("replay_unverified")
    if attempt["cell"]["family"] == "reviewed_v4":
        if not replay_required and replay.get("status") not in (
            "unavailable",
            "verified",
        ):
            reasons.append("replay_invalid")
    else:
        if routing.get("status") != "measured" or not routing.get("selection_count"):
            reasons.append("routing_unqualified")
        if not _number(worker.get("cpu_seconds")):
            reasons.append("cpu_missing")
    stats = {
        "status": "measured",
        "ticks_committed": worker.get("ticks_committed"),
        "tick_p50_ms": worker.get("tick_p50_ms"),
        "tick_p95_ms": p95,
        "worker_ms": worker.get("worker_ms"),
        "cpu_seconds": worker.get("cpu_seconds"),
        "outer_seconds": attempt.get("outer_seconds"),
        "worker_rss_bytes": rss,
        "minimum_live": worker.get("minimum_live"),
        "maximum_live": worker.get("maximum_live"),
        "dispatch": worker.get("dispatch"),
        "distortion": worker.get("distortion"),
        "identity": survivors,
        "replay": replay,
        "routing": routing,
        "journal": worker.get("journal"),
    }
    return stats, reasons


def _tier_status(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "unexecuted"
    if all(row["status"] == "measured" and not row["reasons"] for row in rows):
        return "measured"
    return "tested_incomplete"


def build_report(manifest_path: Path) -> dict[str, Any]:
    root = manifest_path.resolve().parent
    manifest, checksum = load_document(manifest_path)
    if manifest.get("schema") != MANIFEST_SCHEMA:
        raise ValueError("measurement_manifest_invalid")
    if manifest.get("plan", {}).get("budgets") != BUDGETS:
        raise ValueError("measurement_manifest_budgets_mismatch")
    attempts: dict[
        tuple[str, str, int, int], tuple[dict[str, Any], dict[str, Any] | None]
    ] = {}
    for item in manifest["attempts"]:
        attempt = _verified(root, item["path"], item["digest"])
        identity = attempt.get("cell", {})
        if (
            attempt.get("schema") != ATTEMPT_SCHEMA
            or attempt.get("source_digest") != manifest["preflight"]["source_digest"]
            or attempt["id"] in {value[0]["id"] for value in attempts.values()}
            or attempt.get("status") not in _STATUSES
        ):
            raise ValueError("measurement_attempt_identity_invalid")
        cell = PopulationMeasurementCell(
            tier=identity["tier"],
            arm_id=identity["arm_id"],
            family=identity["family"],
            founders=identity["founders"],
            seed=identity["seed"],
            ticks=identity["ticks"],
            durable=identity["durable"],
        )
        directory = measurement_attempt_path(root, cell)
        if attempt["id"] != directory.name:
            raise ValueError("measurement_attempt_path_invalid")
        worker = None
        if attempt["status"] == "completed":
            worker = _verified(
                root, f"{directory.name}/worker.json", attempt["worker_digest"]
            )
            if worker.get("schema") != WORKER_SCHEMA:
                raise ValueError("measurement_worker_schema_invalid")
        attempts[(cell.tier, cell.arm_id, cell.founders, cell.seed)] = (
            attempt,
            worker,
        )

    readings: dict[tuple[str, str, int, int], dict[str, Any]] = {}
    reasons: dict[tuple[str, str, int, int], list[str]] = {}
    for key, (attempt, worker) in attempts.items():
        if worker is None:
            readings[key] = {}
            reasons[key] = [f"{attempt['status']}:{attempt['reason']}"]
        else:
            readings[key], reasons[key] = _reading(attempt, worker)
            reasons[key].extend(attempt.get("cleanup_failure", []))

    def row(tier: str, arm: str, founders: int, seed: int) -> dict[str, Any]:
        key = (tier, arm, founders, seed)
        return {
            "seed": seed,
            "arm_id": arm,
            "status": readings.get(key, {}).get("status", "unexecuted"),
            "reasons": sorted(set(reasons.get(key, ["missing_attempt"]))),
            "reading": readings.get(key, {}),
        }

    tiers: list[dict[str, Any]] = []
    reference_rows: list[dict[str, Any]] = []
    for size in REFERENCE_SIZES:
        rows = [
            row(f"reference-{size}", "reviewed-high", size, seed)
            for seed in POPULATION_SEEDS
        ]
        reference_rows.extend(rows)
        tiers.append(
            {
                "tier": f"reference-{size}",
                "founders": size,
                "role": "rate_normalization_only",
                "status": _tier_status(rows),
                "rows": rows,
            }
        )

    capacity: dict[str, Any] = {}
    target_rows: list[dict[str, Any]] = []
    for size in TARGET_SIZES:
        rows = [
            row(f"target-{size}", arm, size, seed)
            for seed in POPULATION_SEEDS
            for arm in REVIEWED_ARMS
        ]
        target_rows.extend(rows)
        tiers.append(
            {
                "tier": f"target-{size}",
                "founders": size,
                "role": "matched_target",
                "status": _tier_status(rows),
                "rows": rows,
            }
        )
        seed_states: dict[str, Any] = {}
        for seed in POPULATION_SEEDS:
            high = row(f"target-{size}", "reviewed-high", size, seed)
            key = (f"target-{size}", "reviewed-high", size, seed)
            durable = bool(
                attempts.get(key, ({},))[0].get("cell", {}).get("durable")
            )
            qualified = (
                durable
                and size >= CAPACITY_TIER
                and high["status"] == "measured"
                and not high["reasons"]
                and int(high["reading"].get("minimum_live") or 0)
                >= LIVE_OWNER_FLOOR
            )
            seed_states[str(seed)] = {
                "qualified": qualified,
                "minimum_live": high["reading"].get("minimum_live"),
                "reasons": high["reasons"],
            }
        if size >= CAPACITY_TIER:
            capacity[str(size)] = {
                "founders": size,
                "required_live_owners": LIVE_OWNER_FLOOR,
                "seeds": seed_states,
                "status": "qualified"
                if all(item["qualified"] for item in seed_states.values())
                else "unqualified",
            }

    comparisons: list[dict[str, Any]] = []
    by_key = {
        (key[2], key[3], key[1]): reading
        for key, reading in readings.items()
        if reading
    }
    for size in TARGET_SIZES:
        for seed in POPULATION_SEEDS:
            high_reading = by_key.get((size, seed, "reviewed-high"))
            if not high_reading:
                continue
            for arm in REVIEWED_ARMS:
                if arm == "reviewed-high":
                    continue
                treated = by_key.get((size, seed, arm))
                if not treated:
                    continue
                comparisons.append(
                    _compare(
                        "same_size", size, seed, arm, high_reading, treated
                    )
                )
            small = by_key.get((REFERENCE_SIZES[0], seed, "reviewed-high"))
            if small:
                for arm in REVIEWED_ARMS:
                    treated = by_key.get((size, seed, arm))
                    if not treated:
                        continue
                    comparisons.append(
                        _compare(
                            "rate_normalized_reference",
                            size,
                            seed,
                            arm,
                            small,
                            treated,
                        )
                    )
    for size in ROUTING_SIZES:
        for seed in POPULATION_SEEDS:
            single = by_key.get((size, seed, "routing-single"))
            if not single:
                continue
            for arm in ("routing", "routing-scheduler"):
                treated = by_key.get((size, seed, arm))
                if treated:
                    comparisons.append(
                        _compare("provider_same_size", size, seed, arm, single, treated)
                    )

    treatment_coverage: dict[str, Any] = {}
    for treatment, arms in TREATMENT_ARMS.items():
        matched = [
            item
            for item in comparisons
            if item["comparison"] in ("same_size", "provider_same_size")
            and item["treated_arm"] in arms
            and not item["reasons"]
        ]
        treatment_coverage[treatment] = {
            "status": "measured" if matched else "unqualified",
            "matched_comparisons": len(matched),
        }

    capacity_ok = all(
        capacity.get(str(size), {}).get("status") == "qualified"
        for size in (CAPACITY_TIER,)
    )
    treatments_ok = all(
        item["status"] == "measured" for item in treatment_coverage.values()
    )
    overall = (
        "qualified"
        if capacity_ok and treatments_ok
        else (
            "tested_incomplete"
            if any(reading for reading in readings.values())
            else "unverified"
        )
    )
    higher: list[dict[str, Any]] = []
    for size in HIGHER_TIERS:
        observed = [
            key for key in readings if key[2] == size
        ]
        higher.append(
            {
                "founders": size,
                "status": "measured" if observed else "unexecuted",
                "reason": None
                if observed
                else "lower_tier_not_qualified"
                if not capacity_ok
                else "not_attempted",
            }
        )
    return {
        "schema": REPORT_SCHEMA,
        "manifest_digest": checksum,
        "mode": manifest["mode"],
        "thresholds": BUDGETS,
        "warmup_ticks": WARMUP_TICKS,
        "capacity_tier": CAPACITY_TIER,
        "capacity": capacity,
        "status": overall,
        "treatments": treatment_coverage,
        "tiers": tiers,
        "reference_rows": reference_rows,
        "target_rows": target_rows,
        "comparisons": comparisons,
        "higher_tiers": higher,
        "attempt_counts": {
            status: sum(
                1 for attempt, _ in attempts.values() if attempt["status"] == status
            )
            for status in sorted(_STATUSES)
        },
    }


def _compare(
    comparison: str,
    size: int,
    seed: int,
    arm: str,
    reference: dict[str, Any],
    treated: dict[str, Any],
) -> dict[str, Any]:
    reasons: list[str] = []
    deltas: dict[str, float | int | None] = {}

    def ratio(name: str) -> None:
        left = reference.get(name)
        right = treated.get(name)
        if _number(left) and _number(right) and left > 0:
            deltas[name] = right / left
        else:
            reasons.append(f"{name}_unavailable")

    ratio("tick_p95_ms")
    ratio("worker_ms")
    ratio("cpu_seconds")
    for name in (
        "movement_per_agent_tick",
        "exchange_per_agent_tick",
        "minimum_stock_ratio_milli",
    ):
        left = (reference.get("distortion") or {}).get(name)
        right = (treated.get("distortion") or {}).get(name)
        if _number(left) and _number(right):
            deltas[name] = None if left == 0 else right / left
    dispatch_left = (reference.get("dispatch") or {}).get("completed")
    dispatch_right = (treated.get("dispatch") or {}).get("completed")
    if _number(dispatch_left) and dispatch_left > 0 and _number(dispatch_right):
        deltas["dispatch_completed"] = dispatch_right / dispatch_left
    routing = treated.get("routing") or {}
    if routing.get("status") == "measured" and routing.get("selection_count"):
        deltas["routing_selection_count"] = routing["selection_count"]
    elif comparison == "provider_same_size":
        reasons.append("routing_unqualified")
    return {
        "comparison": comparison,
        "founders": size,
        "seed": seed,
        "treated_arm": arm,
        "reasons": reasons,
        "ratios": deltas,
        "reference_minimum_live": reference.get("minimum_live"),
        "treated_minimum_live": treated.get("minimum_live"),
        "reference_replay": (reference.get("replay") or {}).get("status"),
        "treated_replay": (treated.get("replay") or {}).get("status"),
    }


def main() -> int:
    if len(sys.argv) != 3:
        return 2
    logging.basicConfig(level=logging.INFO)
    try:
        result = build_report(Path(sys.argv[1]))
        signature = seal(Path(sys.argv[2]), result)
    except (ValueError, OSError, TypeError, KeyError) as exc:
        _LOG.error("measurement_report_invalid error_type=%s", type(exc).__name__)
        return 1
    _LOG.info(
        "measurement_report_sealed digest=%s status=%s tiers=%s",
        signature,
        result["status"],
        len(result["tiers"]),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
