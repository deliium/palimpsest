"""Evidence harness for V4-54 large-scale persistence trials.

This module is benchmark-only. It never participates in runner configuration,
capability negotiation, command admission, ordering, seed identities or
committed bytes. Its job is to make every optimization lane falsifiable:

* each lane declares one primary measure and its required companions *before*
  a candidate is measured;
* a candidate is promoted only when the matched pair has exact parity and the
  predeclared improvement/regression thresholds hold;
* every outcome is reported as ``qualified``, ``rejected``,
  ``tested_incomplete`` or ``unexecuted`` — never as an inferred pass.

Safety rules enforced here:

* reports contain only counters, durations, digests and closed status values;
  payloads, prompts, embeddings, credentials and DSNs are rejected by the
  encoder;
* missing, duplicated or mismatched pair keys fail the comparison instead of
  intersecting partial reports;
* timings are never asserted in unit tests — only the gate arithmetic is.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

REPORT_SCHEMA = "v4-large-scale-persistence-report-v1"
COMPARISON_SCHEMA = "v4-large-scale-persistence-comparison-v1"
PAIR_SCHEMA = "v4-large-scale-persistence-pair-v1"
VARIANT_ENV = "PALIMPSEST_V4_PERSISTENCE_VARIANT"
OUTPUT_ENV = "PALIMPSEST_SCALE_BENCH_OUTPUT"

ARM_BASELINE = "baseline"
ARM_CANDIDATE = "candidate"
ARMS = (ARM_BASELINE, ARM_CANDIDATE)

MIN_REPETITIONS = 3
MIN_WARM_SAMPLES = 30
PRIMARY_MIN_IMPROVEMENT = 0.10
COMPANION_MAX_REGRESSION = 0.05

_HEX64 = re.compile("[0-9a-f]{64}")
_UNSAFE_KEY_FRAGMENTS = frozenset(
    {
        "payload",
        "prompt",
        "embedding",
        "memory_content",
        "observation",
        "credential",
        "password",
        "dsn",
        "database_url",
        "request_body",
        "response_body",
        "trace_content",
    }
)
_UNSAFE_VALUE_FRAGMENTS = ("postgresql://", "postgresql+asyncpg://", "password=")


class EvidenceError(ValueError):
    """Safe, closed failure for an untraceable or unsafe benchmark artifact."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class LaneStatus(StrEnum):
    QUALIFIED = "qualified"
    REJECTED = "rejected"
    TESTED_INCOMPLETE = "tested_incomplete"
    UNEXECUTED = "unexecuted"


class SampleStatus(StrEnum):
    MEASURED = "measured"
    FAILED = "failed"
    TIMED_OUT = "timed_out"


class Direction(StrEnum):
    LOWER_IS_BETTER = "lower"
    HIGHER_IS_BETTER = "higher"


@dataclass(frozen=True, slots=True)
class Measure:
    """One numeric measure with its declared optimization direction."""

    name: str
    direction: Direction

    def __post_init__(self) -> None:
        if not self.name or type(self.direction) is not Direction:
            raise EvidenceError("invalid_measure")


@dataclass(frozen=True, slots=True)
class LaneSpec:
    """Predeclared admission criteria for one requested surface."""

    lane: str
    primary: Measure
    companions: tuple[Measure, ...]
    requires_warm_samples: bool

    def __post_init__(self) -> None:
        names = {self.primary.name} | {item.name for item in self.companions}
        if len(names) != 1 + len(self.companions):
            raise EvidenceError("duplicate_measure_name")


_LOWER = Direction.LOWER_IS_BETTER
_HIGHER = Direction.HIGHER_IS_BETTER

# Declared once, before any candidate is measured. Changing this table
# invalidates previously sealed comparisons on purpose.
LANE_SPECS: Mapping[str, LaneSpec] = {
    "events": LaneSpec(
        lane="events",
        primary=Measure("journal_hash_ms", _LOWER),
        companions=(
            Measure("journal_append_ms", _LOWER),
            Measure("sql_statements", _LOWER),
            Measure("peak_rss_kb", _LOWER),
        ),
        requires_warm_samples=False,
    ),
    "snapshots": LaneSpec(
        lane="snapshots",
        primary=Measure("snapshot_write_ms", _LOWER),
        companions=(
            Measure("snapshot_read_ms", _LOWER),
            Measure("snapshot_projection_rows", _LOWER),
            Measure("peak_rss_kb", _LOWER),
        ),
        requires_warm_samples=False,
    ),
    "memories": LaneSpec(
        lane="memories",
        primary=Measure("memory_hydration_ms", _LOWER),
        companions=(
            Measure("memory_sql_statements", _LOWER),
            Measure("memory_rows", _LOWER),
            Measure("peak_rss_kb", _LOWER),
        ),
        requires_warm_samples=True,
    ),
    "cold_history": LaneSpec(
        lane="cold_history",
        primary=Measure("cold_lookup_ms", _LOWER),
        companions=(
            Measure("cold_bytes_read", _LOWER),
            Measure("archive_peak_bytes", _LOWER),
        ),
        requires_warm_samples=True,
    ),
    "social_graphs": LaneSpec(
        lane="social_graphs",
        primary=Measure("graph_build_ms", _LOWER),
        companions=(
            Measure("graph_validation_ms", _LOWER),
            Measure("revision_rows", _LOWER),
            Measure("peak_rss_kb", _LOWER),
        ),
        requires_warm_samples=True,
    ),
    "institutional_history": LaneSpec(
        lane="institutional_history",
        primary=Measure("institution_read_ms", _LOWER),
        companions=(
            Measure("decoded_bytes", _LOWER),
            Measure("peak_rss_kb", _LOWER),
        ),
        requires_warm_samples=True,
    ),
    "matrix": LaneSpec(
        lane="matrix",
        primary=Measure("matrix_task_peak", _LOWER),
        companions=(
            Measure("matrix_wall_ms", _LOWER),
            Measure("peak_rss_kb", _LOWER),
        ),
        requires_warm_samples=False,
    ),
    "observer": LaneSpec(
        lane="observer",
        primary=Measure("observer_db_reads_per_block", _LOWER),
        companions=(
            Measure("observer_catchup_ms", _LOWER),
            Measure("peak_rss_kb", _LOWER),
        ),
        requires_warm_samples=True,
    ),
}

LANES: tuple[str, ...] = tuple(LANE_SPECS)


def resolve_variant() -> str:
    """Return the benchmark-only baseline/candidate label.

    The label is recorded in artifacts; it never changes production behavior.
    """
    raw = os.environ.get(VARIANT_ENV, ARM_BASELINE).strip().lower()
    if raw not in ARMS:
        raise EvidenceError("invalid_variant_label")
    return raw


def resolve_output_dir(default: Path) -> Path:
    """Return the report output directory (test temp dir by default)."""
    raw = os.environ.get(OUTPUT_ENV, "").strip()
    if not raw:
        return default
    candidate = Path(raw)
    if not candidate.is_absolute():
        raise EvidenceError("output_path_must_be_absolute")
    return candidate


def digest_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def digest_text(value: str) -> str:
    return digest_bytes(value.encode("utf-8"))


def stable_digest(value: object) -> str:
    """Digest a JSON-compatible value with deterministic key ordering."""
    return digest_text(
        json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        )
    )


def nearest_rank(values: Sequence[float], quantile: float) -> float:
    """Nearest-rank percentile, matching the existing scale harness."""
    if not values:
        raise EvidenceError("empty_sample_set")
    if not 0.0 < quantile <= 1.0:
        raise EvidenceError("invalid_quantile")
    ordered = sorted(values)
    rank = max(1, math.ceil(quantile * len(ordered)))
    return ordered[min(rank - 1, len(ordered) - 1)]


def median(values: Sequence[float]) -> float:
    if not values:
        raise EvidenceError("empty_sample_set")
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def classify_parity(
    baseline: Mapping[str, str], candidate: Mapping[str, str]
) -> str | None:
    """Classify an ordered-history parity difference into a closed code.

    Callers provide separately named digests (for example ``objective``,
    ``observation`` and ``sequence``) so an observation-only divergence is
    visible rather than merged into a generic mismatch.
    """
    if set(baseline) != set(candidate):
        return "parity_incomplete"
    differing = sorted(
        key for key in baseline if baseline[key] != candidate[key]
    )
    if not differing:
        return None
    if "objective" in differing:
        return "objective_mismatch"
    if differing == ["observation"]:
        return "observation_divergence"
    if differing == ["sequence"]:
        return "sequence_drift"
    return "parity_mismatch"


def classify_source_page(
    returned_rows: int, *, limit: int, scan_exhausted: bool
) -> str:
    """Classify one filtered source page without assuming empty means complete.

    A page with no visible rows may still have unexamined history; only an
    exhausted scan or a short page proves completion.
    """
    if type(returned_rows) is not int or returned_rows < 0:
        raise EvidenceError("invalid_page_row_count")
    if type(limit) is not int or limit <= 0:
        raise EvidenceError("invalid_page_limit")
    if returned_rows > limit:
        raise EvidenceError("page_exceeds_limit")
    if returned_rows == 0:
        return "complete" if scan_exhausted else "partial"
    return "complete" if returned_rows < limit else "partial"


@dataclass(frozen=True, slots=True)
class LaneSample:
    """One measured (or failed) repetition of one lane."""

    lane: str
    fixture: str
    seed: int
    repetition: int
    status: SampleStatus
    metrics: Mapping[str, float]
    parity: Mapping[str, str] = field(default_factory=dict)
    sample_count: int = 1
    reason: str | None = None

    def __post_init__(self) -> None:
        if self.lane not in LANE_SPECS:
            raise EvidenceError("unknown_lane")
        if type(self.seed) is not int or self.seed < 0:
            raise EvidenceError("invalid_seed")
        if type(self.repetition) is not int or self.repetition < 0:
            raise EvidenceError("invalid_repetition")
        if not self.fixture:
            raise EvidenceError("empty_fixture")
        if type(self.status) is not SampleStatus:
            raise EvidenceError("invalid_sample_status")
        if type(self.sample_count) is not int or self.sample_count < 0:
            raise EvidenceError("invalid_sample_count")
        for key, metric_value in self.metrics.items():
            if not isinstance(key, str) or not key:
                raise EvidenceError("invalid_metric_name")
            if type(metric_value) not in (int, float) or not math.isfinite(
                metric_value
            ):
                raise EvidenceError("invalid_metric_value")
            if metric_value < 0:
                raise EvidenceError("negative_metric_value")
        for key, parity_digest in self.parity.items():
            if not isinstance(key, str) or not key:
                raise EvidenceError("invalid_parity_key")
            if not _HEX64.fullmatch(parity_digest):
                raise EvidenceError("invalid_parity_digest")
        if self.status is not SampleStatus.MEASURED and not self.reason:
            raise EvidenceError("failure_without_reason")
        if self.status is SampleStatus.MEASURED and self.reason is not None:
            raise EvidenceError("measured_sample_with_reason")

    @property
    def key(self) -> tuple[str, int, int]:
        return (self.fixture, self.seed, self.repetition)

    def as_dict(self) -> dict[str, Any]:
        return {
            "lane": self.lane,
            "fixture": self.fixture,
            "seed": self.seed,
            "repetition": self.repetition,
            "status": self.status.value,
            "metrics": dict(sorted(self.metrics.items())),
            "parity": dict(sorted(self.parity.items())),
            "sample_count": self.sample_count,
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class Report:
    """One sealed arm: the baseline or one candidate configuration."""

    variant: str
    source_digest: str
    harness_digest: str
    runtime: Mapping[str, str]
    workloads: Mapping[str, Mapping[str, object]]
    settings: Mapping[str, object]
    samples: tuple[LaneSample, ...]
    artifacts: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.variant not in ARMS:
            raise EvidenceError("invalid_variant_label")
        if not _HEX64.fullmatch(self.source_digest):
            raise EvidenceError("invalid_source_digest")
        if not _HEX64.fullmatch(self.harness_digest):
            raise EvidenceError("invalid_harness_digest")
        for digest in self.artifacts.values():
            if not _HEX64.fullmatch(digest):
                raise EvidenceError("invalid_artifact_digest")

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema": REPORT_SCHEMA,
            "variant": self.variant,
            "source_digest": self.source_digest,
            "harness_digest": self.harness_digest,
            "runtime": dict(sorted(self.runtime.items())),
            "workloads": {
                lane: dict(sorted(value.items()))
                for lane, value in sorted(self.workloads.items())
            },
            "settings": dict(sorted(self.settings.items())),
            "samples": [sample.as_dict() for sample in self.samples],
            "artifacts": dict(sorted(self.artifacts.items())),
        }


def _reject_unsafe(value: object, *, path: str = "report") -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                raise EvidenceError("unsafe_non_string_key")
            if any(fragment in key.lower() for fragment in _UNSAFE_KEY_FRAGMENTS):
                raise EvidenceError("unsafe_report_key")
            _reject_unsafe(item, path=f"{path}.{key}")
        return
    if isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _reject_unsafe(item, path=f"{path}[{index}]")
        return
    if isinstance(value, str):
        lowered = value.lower()
        if any(fragment in lowered for fragment in _UNSAFE_VALUE_FRAGMENTS):
            raise EvidenceError("unsafe_report_value")
        return
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, int):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise EvidenceError("non_finite_report_value")
        return
    raise EvidenceError("unsupported_report_value")


def encode_report(report: Report) -> bytes:
    """Encode a report deterministically, rejecting unsafe or non-finite data."""
    document = report.as_dict()
    _reject_unsafe(document)
    return (
        json.dumps(
            document,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")


def write_report(path: Path, report: Report) -> str:
    """Write a report and return its digest."""
    payload = encode_report(report)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return digest_bytes(payload)


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise EvidenceError(code)


def _mapping(value: object, code: str) -> Mapping[str, Any]:
    _require(isinstance(value, Mapping), code)
    assert isinstance(value, Mapping)
    return value


def _string(value: object, code: str) -> str:
    _require(isinstance(value, str) and bool(value), code)
    assert isinstance(value, str)
    return value


def _number(value: object, code: str) -> float:
    _require(type(value) in (int, float), code)
    assert isinstance(value, (int, float))
    numeric = float(value)
    _require(math.isfinite(numeric), code)
    return numeric


def decode_report(document: Mapping[str, Any]) -> Report:
    """Validate and rebuild a report from its decoded JSON document."""
    _reject_unsafe(document)
    _require(document.get("schema") == REPORT_SCHEMA, "report_schema_invalid")
    samples: list[LaneSample] = []
    raw_samples = document.get("samples")
    _require(isinstance(raw_samples, list), "report_samples_invalid")
    assert isinstance(raw_samples, list)
    for raw in raw_samples:
        entry = _mapping(raw, "report_sample_invalid")
        status = _string(entry.get("status"), "report_sample_status_invalid")
        _require(
            status in {item.value for item in SampleStatus},
            "invalid_sample_status",
        )
        metrics = _mapping(entry.get("metrics"), "report_metrics_invalid")
        parity = _mapping(entry.get("parity"), "report_parity_invalid")
        samples.append(
            LaneSample(
                lane=_string(entry.get("lane"), "report_lane_invalid"),
                fixture=_string(entry.get("fixture"), "report_fixture_invalid"),
                seed=int(_number(entry.get("seed"), "report_seed_invalid")),
                repetition=int(
                    _number(entry.get("repetition"), "report_repetition_invalid")
                ),
                status=SampleStatus(status),
                metrics={
                    key: _number(value, "invalid_metric_value")
                    for key, value in metrics.items()
                },
                parity={
                    key: _string(value, "invalid_parity_digest")
                    for key, value in parity.items()
                },
                sample_count=int(
                    _number(entry.get("sample_count"), "report_sample_count_invalid")
                ),
                reason=(
                    entry.get("reason")
                    if isinstance(entry.get("reason"), str)
                    else None
                ),
            )
        )
    workloads: dict[str, Mapping[str, object]] = {}
    raw_workloads = _mapping(document.get("workloads"), "report_workloads_invalid")
    for lane, value in raw_workloads.items():
        workloads[_string(lane, "report_lane_invalid")] = dict(
            _mapping(value, "report_workload_invalid")
        )
    artifacts = _mapping(document.get("artifacts"), "report_artifacts_invalid")
    runtime = _mapping(document.get("runtime"), "report_runtime_invalid")
    settings = _mapping(document.get("settings"), "report_settings_invalid")
    return Report(
        variant=_string(document.get("variant"), "report_variant_invalid"),
        source_digest=_string(
            document.get("source_digest"), "report_source_digest_invalid"
        ),
        harness_digest=_string(
            document.get("harness_digest"), "report_harness_digest_invalid"
        ),
        runtime={
            key: _string(value, "report_runtime_invalid")
            for key, value in runtime.items()
        },
        workloads=workloads,
        settings=dict(settings),
        samples=tuple(samples),
        artifacts={
            key: _string(value, "invalid_artifact_digest")
            for key, value in artifacts.items()
        },
    )


def load_report(path: Path) -> Report:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise EvidenceError("report_unreadable") from exc
    if not isinstance(document, Mapping):
        raise EvidenceError("report_schema_invalid")
    return decode_report(document)


@dataclass(frozen=True, slots=True)
class PairManifest:
    """Sealed identity of a baseline/candidate comparison."""

    baseline_source_digest: str
    candidate_source_digest: str
    harness_digest: str
    runtime: Mapping[str, str]
    workloads: Mapping[str, str]
    settings: Mapping[str, object]

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema": PAIR_SCHEMA,
            "baseline_source_digest": self.baseline_source_digest,
            "candidate_source_digest": self.candidate_source_digest,
            "harness_digest": self.harness_digest,
            "runtime": dict(sorted(self.runtime.items())),
            "workloads": dict(sorted(self.workloads.items())),
            "settings": dict(sorted(self.settings.items())),
        }


def build_pair_manifest(baseline: Report, candidate: Report) -> PairManifest:
    if baseline.variant != ARM_BASELINE:
        raise EvidenceError("baseline_arm_expected")
    if candidate.variant != ARM_CANDIDATE:
        raise EvidenceError("candidate_arm_expected")
    if baseline.harness_digest != candidate.harness_digest:
        raise EvidenceError("harness_identity_mismatch")
    if dict(baseline.runtime) != dict(candidate.runtime):
        raise EvidenceError("runtime_identity_mismatch")
    baseline_workloads = stable_digest(baseline.workloads)
    candidate_workloads = stable_digest(candidate.workloads)
    if baseline_workloads != candidate_workloads:
        raise EvidenceError("workload_identity_mismatch")
    return PairManifest(
        baseline_source_digest=baseline.source_digest,
        candidate_source_digest=candidate.source_digest,
        harness_digest=baseline.harness_digest,
        runtime=dict(baseline.runtime),
        workloads={
            lane: stable_digest(value)
            for lane, value in baseline.workloads.items()
        },
        settings=dict(baseline.settings),
    )


@dataclass(frozen=True, slots=True)
class LaneComparison:
    lane: str
    status: LaneStatus
    reason: str | None
    matched_pairs: int
    primary_improvement: float | None
    companion_regressions: Mapping[str, float | None]
    companion_adverse: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "lane": self.lane,
            "status": self.status.value,
            "reason": self.reason,
            "matched_pairs": self.matched_pairs,
            "primary_improvement": self.primary_improvement,
            "companion_regressions": dict(
                sorted(self.companion_regressions.items())
            ),
            "companion_adverse": list(self.companion_adverse),
        }


def _relative_improvement(
    baseline: float, candidate: float, direction: Direction
) -> float:
    if baseline <= 0:
        raise EvidenceError("zero_baseline_primary")
    numerator = (
        baseline - candidate
        if direction is Direction.LOWER_IS_BETTER
        else candidate - baseline
    )
    return numerator / baseline


def _relative_regression(
    baseline: float, candidate: float, direction: Direction
) -> float | None:
    """Return positive regression fraction, or None for a zero-to-zero unchanged.

    A zero companion baseline requires no adverse movement: any positive
    candidate value is an adverse movement and is reported as infinite.
    """
    if baseline == 0:
        if candidate == 0:
            return None
        return math.inf
    numerator = (
        candidate - baseline
        if direction is Direction.LOWER_IS_BETTER
        else baseline - candidate
    )
    return numerator / baseline


def _finite_median(values: Iterable[float]) -> float | None:
    finite = [value for value in values if math.isfinite(value)]
    return median(finite) if finite else None


def _group_samples(
    samples: Iterable[LaneSample], lane: str
) -> dict[tuple[str, int], dict[int, LaneSample]]:
    grouped: dict[tuple[str, int], dict[int, LaneSample]] = {}
    for sample in samples:
        if sample.lane != lane:
            continue
        bucket = grouped.setdefault((sample.fixture, sample.seed), {})
        if sample.repetition in bucket:
            raise EvidenceError("duplicate_sample")
        bucket[sample.repetition] = sample
    return grouped


def _lane_comparison(
    spec: LaneSpec,
    baseline: Iterable[LaneSample],
    candidate: Iterable[LaneSample],
) -> LaneComparison:
    base_groups = _group_samples(baseline, spec.lane)
    cand_groups = _group_samples(candidate, spec.lane)
    reasons: list[str] = []
    if not base_groups and not cand_groups:
        return LaneComparison(
            lane=spec.lane,
            status=LaneStatus.UNEXECUTED,
            reason="missing_attempt",
            matched_pairs=0,
            primary_improvement=None,
            companion_regressions={},
        )
    if not base_groups:
        reasons.append("missing_baseline_samples")
    if not cand_groups:
        reasons.append("missing_candidate_samples")
    if set(base_groups) != set(cand_groups):
        reasons.append("pair_key_mismatch")

    companion_values: dict[str, list[float]] = {
        measure.name: [] for measure in spec.companions
    }
    pair_primary_medians: list[float] = []
    pair_companion_medians: list[dict[str, float | None]] = []
    matched = 0
    parity_code: str | None = None
    incomplete = False
    zero_baseline = False
    adverse_companions: set[str] = set()
    for key in sorted(set(base_groups) & set(cand_groups)):
        base_bucket = base_groups[key]
        cand_bucket = cand_groups[key]
        if set(base_bucket) != set(cand_bucket):
            reasons.append("pair_key_mismatch")
            continue
        if len(base_bucket) < MIN_REPETITIONS:
            incomplete = True
            reasons.append("insufficient_repetitions")
            continue
        pair_primary: list[float] = []
        pair_companions: dict[str, list[float | None]] = {
            measure.name: [] for measure in spec.companions
        }
        pair_failed = False
        for repetition in sorted(base_bucket):
            base_sample = base_bucket[repetition]
            cand_sample = cand_bucket[repetition]
            if (
                base_sample.status is not SampleStatus.MEASURED
                or cand_sample.status is not SampleStatus.MEASURED
            ):
                incomplete = True
                reasons.append("failed_sample")
                pair_failed = True
                break
            if dict(base_sample.parity) != dict(cand_sample.parity):
                parity_code = classify_parity(
                    base_sample.parity, cand_sample.parity
                ) or "parity_mismatch"
            missing = [
                measure.name
                for measure in (spec.primary, *spec.companions)
                if measure.name not in base_sample.metrics
                or measure.name not in cand_sample.metrics
            ]
            if missing:
                incomplete = True
                reasons.append("missing_required_measure")
                pair_failed = True
                break
            if spec.requires_warm_samples:
                required = min(base_sample.sample_count, cand_sample.sample_count)
                if required < MIN_WARM_SAMPLES:
                    incomplete = True
                    reasons.append("insufficient_samples")
                    pair_failed = True
                    break
            base_value = base_sample.metrics[spec.primary.name]
            cand_value = cand_sample.metrics[spec.primary.name]
            if base_value == 0:
                zero_baseline = True
                pair_failed = True
                continue
            pair_primary.append(
                _relative_improvement(base_value, cand_value, spec.primary.direction)
            )
            for measure in spec.companions:
                pair_companions[measure.name].append(
                    _relative_regression(
                        base_sample.metrics[measure.name],
                        cand_sample.metrics[measure.name],
                        measure.direction,
                    )
                )
        if pair_failed:
            continue
        matched += 1
        pair_primary_median = median(pair_primary)
        pair_primary_medians.append(pair_primary_median)
        pair_medians: dict[str, float | None] = {}
        for name, values in pair_companions.items():
            if any(value is math.inf for value in values):
                adverse_companions.add(name)
            finite_values = [
                value
                for value in values
                if value is not None and math.isfinite(value)
            ]
            companion_values[name].extend(finite_values)
            pair_medians[name] = _finite_median(finite_values)
        pair_companion_medians.append(pair_medians)

    companion_medians = {
        name: _finite_median(values) for name, values in companion_values.items()
    }
    if parity_code is not None:
        return LaneComparison(
            lane=spec.lane,
            status=LaneStatus.REJECTED,
            reason=parity_code,
            matched_pairs=matched,
            primary_improvement=None,
            companion_regressions=companion_medians,
            companion_adverse=tuple(sorted(adverse_companions)),
        )
    if zero_baseline:
        return LaneComparison(
            lane=spec.lane,
            status=LaneStatus.REJECTED,
            reason="zero_baseline_primary",
            matched_pairs=matched,
            primary_improvement=None,
            companion_regressions=companion_medians,
            companion_adverse=tuple(sorted(adverse_companions)),
        )
    if incomplete or reasons:
        reason = reasons[0] if reasons else "incomplete_pair"
        if "insufficient_samples" in reasons:
            reason = "insufficient_samples"
        elif "insufficient_repetitions" in reasons:
            reason = "insufficient_repetitions"
        elif "failed_sample" in reasons:
            reason = "failed_sample"
        return LaneComparison(
            lane=spec.lane,
            status=LaneStatus.TESTED_INCOMPLETE,
            reason=reason,
            matched_pairs=matched,
            primary_improvement=(
                median(pair_primary_medians) if pair_primary_medians else None
            ),
            companion_regressions=companion_medians,
            companion_adverse=tuple(sorted(adverse_companions)),
        )
    if not pair_primary_medians:
        return LaneComparison(
            lane=spec.lane,
            status=LaneStatus.TESTED_INCOMPLETE,
            reason="no_matched_pairs",
            matched_pairs=0,
            primary_improvement=None,
            companion_regressions=companion_medians,
            companion_adverse=tuple(sorted(adverse_companions)),
        )
    primary_improvement = median(pair_primary_medians)
    failed_primary = any(
        value < PRIMARY_MIN_IMPROVEMENT for value in pair_primary_medians
    )
    failed_companion = bool(adverse_companions) or any(
        value is not None and value > COMPANION_MAX_REGRESSION
        for pair in pair_companion_medians
        for value in pair.values()
    )
    if failed_primary or failed_companion:
        return LaneComparison(
            lane=spec.lane,
            status=LaneStatus.REJECTED,
            reason="performance_gate_failed",
            matched_pairs=matched,
            primary_improvement=primary_improvement,
            companion_regressions=companion_medians,
            companion_adverse=tuple(sorted(adverse_companions)),
        )
    return LaneComparison(
        lane=spec.lane,
        status=LaneStatus.QUALIFIED,
        reason=None,
        matched_pairs=matched,
        primary_improvement=primary_improvement,
        companion_regressions=companion_medians,
        companion_adverse=(),
    )


@dataclass(frozen=True, slots=True)
class Comparison:
    manifest: PairManifest
    lanes: tuple[LaneComparison, ...]
    artifacts_unchanged: Mapping[str, bool]

    @property
    def status(self) -> LaneStatus:
        statuses = {lane.status for lane in self.lanes}
        for candidate in (
            LaneStatus.REJECTED,
            LaneStatus.TESTED_INCOMPLETE,
            LaneStatus.UNEXECUTED,
        ):
            if candidate in statuses:
                return candidate
        return LaneStatus.QUALIFIED

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema": COMPARISON_SCHEMA,
            "status": self.status.value,
            "manifest": self.manifest.as_dict(),
            "lanes": [lane.as_dict() for lane in self.lanes],
            "artifacts_unchanged": dict(sorted(self.artifacts_unchanged.items())),
        }


def merge_reports(reports: Sequence[Report]) -> Report:
    """Merge single-pair reports from the same sealed arm into one report.

    Used by the alternating measurement driver: each invocation records one
    fixture/seed/repetition pair, and the merged arm must still satisfy the
    three-repetition gate before promotion.
    """
    if not reports:
        raise EvidenceError("no_reports_to_merge")
    first = reports[0]

    def _shape(workloads: Mapping[str, Mapping[str, object]]) -> str:
        return stable_digest(
            {
                lane: {key: value for key, value in values.items() if key != "seeds"}
                for lane, values in workloads.items()
            }
        )

    for report in reports:
        if (
            report.variant != first.variant
            or report.source_digest != first.source_digest
            or report.harness_digest != first.harness_digest
            or dict(report.runtime) != dict(first.runtime)
            or _shape(report.workloads) != _shape(first.workloads)
            or dict(report.artifacts) != dict(first.artifacts)
        ):
            raise EvidenceError("merge_identity_mismatch")
    merged_workloads: dict[str, dict[str, object]] = {}
    for lane, values in first.workloads.items():
        merged = {key: value for key, value in values.items() if key != "seeds"}
        seeds: set[int] = set()
        for report in reports:
            lane_values = report.workloads.get(lane, {})
            raw_seeds = lane_values.get("seeds")
            if isinstance(raw_seeds, list):
                seeds.update(int(seed) for seed in raw_seeds)
        if seeds:
            merged["seeds"] = sorted(seeds)
        merged_workloads[lane] = merged
    keys: set[tuple[str, str, int, int]] = set()
    samples: list[LaneSample] = []
    for report in reports:
        for sample in report.samples:
            key = (sample.lane, sample.fixture, sample.seed, sample.repetition)
            if key in keys:
                raise EvidenceError("duplicate_sample")
            keys.add(key)
            samples.append(sample)
    return Report(
        variant=first.variant,
        source_digest=first.source_digest,
        harness_digest=first.harness_digest,
        runtime=first.runtime,
        workloads=merged_workloads,
        settings={**first.settings, "merged_reports": len(reports)},
        samples=tuple(samples),
        artifacts=first.artifacts,
    )


def compare_reports(baseline: Report, candidate: Report) -> Comparison:
    """Compare two sealed arms. Raises ``EvidenceError`` on untraceable input."""
    manifest = build_pair_manifest(baseline, candidate)
    shared = sorted(set(baseline.artifacts) & set(candidate.artifacts))
    unchanged = {
        name: baseline.artifacts[name] == candidate.artifacts[name] for name in shared
    }
    if any(not value for value in unchanged.values()):
        raise EvidenceError("immutable_history_corrupted")
    lanes = tuple(
        _lane_comparison(spec, baseline.samples, candidate.samples)
        for spec in LANE_SPECS.values()
    )
    return Comparison(manifest=manifest, lanes=lanes, artifacts_unchanged=unchanged)


def encode_comparison(comparison: Comparison) -> bytes:
    document = comparison.as_dict()
    _reject_unsafe(document, path="comparison")
    return (
        json.dumps(
            document,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    """CLI: ``python -m tests.benchmarks.v4_large_scale_persistence``.

    ``compare BASELINE_JSON CANDIDATE_JSON [OUTPUT_JSON]`` prints the sealed
    comparison (or writes it when OUTPUT_JSON is given). Exit codes:
    0 qualified, 1 rejected/incomplete/unexecuted, 2 usage or invalid input.
    """
    import sys

    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "merge":
        if len(args) < 3:
            return 2
        try:
            merged = merge_reports([load_report(Path(item)) for item in args[2:]])
            payload = encode_report(merged)
        except EvidenceError as exc:
            sys.stderr.write(
                f"v4_large_scale_persistence_invalid code={exc.code}\n"
            )
            return 2
        output = Path(args[1])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(payload)
        return 0
    if len(args) not in (3, 4) or args[0] != "compare":
        return 2
    try:
        baseline = load_report(Path(args[1]))
        candidate = load_report(Path(args[2]))
        comparison = compare_reports(baseline, candidate)
        payload = encode_comparison(comparison)
    except EvidenceError as exc:
        sys.stderr.write(f"v4_large_scale_persistence_invalid code={exc.code}\n")
        return 2
    if len(args) == 4:
        output = Path(args[3])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(payload)
    else:
        sys.stdout.buffer.write(payload)
    return 0 if comparison.status is LaneStatus.QUALIFIED else 1


if __name__ == "__main__":
    raise SystemExit(main())
