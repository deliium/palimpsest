"""Unit contract tests for the V4-54 persistence evidence gate.

These tests never require PostgreSQL and never assert timings. They pin the
status semantics, threshold arithmetic and artifact safety that the opt-in
benchmark relies on.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from pathlib import Path

import pytest

from tests.benchmarks.v4_large_scale_persistence import (
    ARM_BASELINE,
    ARM_CANDIDATE,
    COMPANION_MAX_REGRESSION,
    LANE_SPECS,
    LANES,
    MIN_REPETITIONS,
    MIN_WARM_SAMPLES,
    PRIMARY_MIN_IMPROVEMENT,
    REPORT_SCHEMA,
    Direction,
    EvidenceError,
    LaneSample,
    LaneSpec,
    LaneStatus,
    Measure,
    Report,
    SampleStatus,
    _lane_comparison,
    build_pair_manifest,
    classify_parity,
    classify_source_page,
    compare_reports,
    decode_report,
    encode_report,
    load_report,
    main,
    median,
    nearest_rank,
    resolve_variant,
    write_report,
)


def _samples(
    *,
    lane: str,
    variant: str,
    repetitions: int = MIN_REPETITIONS,
    primary: float = 100.0,
    companions: Mapping[str, float] | None = None,
    sample_count: int = MIN_WARM_SAMPLES,
    status: SampleStatus = SampleStatus.MEASURED,
    reason: str | None = None,
    parity: Mapping[str, str] | None = None,
    extras: Mapping[str, float] | None = None,
    fixtures: tuple[tuple[str, int], ...] = (("smoke-32x64", 23),),
) -> list[LaneSample]:
    spec = LANE_SPECS[lane]
    metric_values = {
        spec.primary.name: primary,
        **{measure.name: 10.0 for measure in spec.companions},
        **(companions or {}),
        **(extras or {}),
    }
    rows: list[LaneSample] = []
    for fixture, seed in fixtures:
        for repetition in range(repetitions):
            rows.append(
                LaneSample(
                    lane=lane,
                    fixture=fixture,
                    seed=seed,
                    repetition=repetition,
                    status=status,
                    metrics=metric_values,
                    parity=dict(parity or {"objective": "a" * 64}),
                    sample_count=sample_count,
                    reason=reason,
                )
            )
    return rows


def _report(
    variant: str,
    samples: list[LaneSample],
    *,
    source: str = "a" * 64,
    harness: str = "b" * 64,
    runtime: Mapping[str, str] | None = None,
    workloads: Mapping[str, Mapping[str, object]] | None = None,
    artifacts: Mapping[str, str] | None = None,
) -> Report:
    return Report(
        variant=variant,
        source_digest=source,
        harness_digest=harness,
        runtime=runtime or {"python": "3.12.14", "sqlalchemy": "2.0.52"},
        workloads=workloads or {lane: {"fixture": "smoke-32x64"} for lane in LANES},
        settings={"repetitions": MIN_REPETITIONS, "warm_samples": MIN_WARM_SAMPLES},
        samples=tuple(samples),
        artifacts=artifacts or {"journal": "c" * 64},
    )


def _compare_lane(
    lane: str,
    *,
    base_primary: float = 100.0,
    cand_primary: float = 89.0,
    base_companions: Mapping[str, float] | None = None,
    cand_companions: Mapping[str, float] | None = None,
    base_parity: Mapping[str, str] | None = None,
    cand_parity: Mapping[str, str] | None = None,
    base_status: SampleStatus = SampleStatus.MEASURED,
    cand_status: SampleStatus = SampleStatus.MEASURED,
    base_reason: str | None = None,
    cand_reason: str | None = None,
    repetitions: int = MIN_REPETITIONS,
    sample_count: int = MIN_WARM_SAMPLES,
    base_fixtures: tuple[tuple[str, int], ...] = (("smoke-32x64", 23),),
    cand_fixtures: tuple[tuple[str, int], ...] = (("smoke-32x64", 23),),
) -> LaneStatus:
    baseline = _report(
        ARM_BASELINE,
        _samples(
            lane=lane,
            variant=ARM_BASELINE,
            primary=base_primary,
            companions=base_companions,
            parity=base_parity,
            status=base_status,
            reason=base_reason,
            repetitions=repetitions,
            sample_count=sample_count,
            fixtures=base_fixtures,
        ),
    )
    candidate = _report(
        ARM_CANDIDATE,
        _samples(
            lane=lane,
            variant=ARM_CANDIDATE,
            primary=cand_primary,
            companions=cand_companions,
            parity=cand_parity,
            status=cand_status,
            reason=cand_reason,
            repetitions=repetitions,
            sample_count=sample_count,
            fixtures=cand_fixtures,
        ),
        source="d" * 64,
    )
    comparison = compare_reports(baseline, candidate)
    return next(item for item in comparison.lanes if item.lane == lane).status


def test_every_requested_surface_declares_a_distinct_primary() -> None:
    assert LANES == (
        "events",
        "snapshots",
        "memories",
        "cold_history",
        "social_graphs",
        "institutional_history",
        "matrix",
        "observer",
    )
    for spec in LANE_SPECS.values():
        assert spec.primary.name not in {item.name for item in spec.companions}
        assert spec.primary.direction in Direction
        assert len({item.name for item in spec.companions}) == len(spec.companions)


def test_report_round_trip_and_digest() -> None:
    report = _report(ARM_BASELINE, _samples(lane="events", variant=ARM_BASELINE))
    payload = encode_report(report)
    decoded = decode_report(json.loads(payload))
    assert decoded == report
    assert encode_report(decoded) == payload
    assert json.loads(payload)["schema"] == REPORT_SCHEMA


def test_report_round_trip_via_file(tmp_path: Path) -> None:
    report = _report(ARM_BASELINE, _samples(lane="events", variant=ARM_BASELINE))
    path = tmp_path / "baseline.json"
    digest = write_report(path, report)
    assert len(digest) == 64
    assert load_report(path) == report


def test_missing_required_measure_is_incomplete() -> None:
    baseline = _report(
        ARM_BASELINE, _samples(lane="events", variant=ARM_BASELINE)
    )
    broken = list(_samples(lane="events", variant=ARM_CANDIDATE))
    broken[0] = LaneSample(
        lane=broken[0].lane,
        fixture=broken[0].fixture,
        seed=broken[0].seed,
        repetition=broken[0].repetition,
        status=SampleStatus.MEASURED,
        metrics={"journal_hash_ms": 90.0},
        parity=broken[0].parity,
    )
    candidate = _report(ARM_CANDIDATE, broken, source="d" * 64)
    lane = next(
        item
        for item in compare_reports(baseline, candidate).lanes
        if item.lane == "events"
    )
    assert lane.status is LaneStatus.TESTED_INCOMPLETE
    assert lane.reason == "missing_required_measure"


def test_non_finite_samples_and_reports_are_rejected() -> None:
    with pytest.raises(EvidenceError) as sample_error:
        LaneSample(
            lane="events",
            fixture="smoke-32x64",
            seed=23,
            repetition=0,
            status=SampleStatus.MEASURED,
            metrics={"journal_append_ms": math.nan},
        )
    assert sample_error.value.code == "invalid_metric_value"
    with pytest.raises(EvidenceError) as negative_error:
        LaneSample(
            lane="events",
            fixture="smoke-32x64",
            seed=23,
            repetition=0,
            status=SampleStatus.MEASURED,
            metrics={"journal_append_ms": -1.0},
        )
    assert negative_error.value.code == "negative_metric_value"


def test_failed_sample_is_incomplete_not_rejected() -> None:
    status = _compare_lane(
        "events",
        cand_status=SampleStatus.TIMED_OUT,
        cand_reason="timed_out",
    )
    assert status is LaneStatus.TESTED_INCOMPLETE


def test_insufficient_repetitions_and_warm_samples() -> None:
    assert _compare_lane("events", repetitions=MIN_REPETITIONS - 1) is (
        LaneStatus.TESTED_INCOMPLETE
    )
    assert _compare_lane("memories", sample_count=MIN_WARM_SAMPLES - 1) is (
        LaneStatus.TESTED_INCOMPLETE
    )


def test_missing_and_duplicate_pairs() -> None:
    baseline = _report(
        ARM_BASELINE,
        _samples(
            lane="events",
            variant=ARM_BASELINE,
            fixtures=(("smoke-32x64", 23), ("smoke-32x64", 47)),
        ),
    )
    candidate = _report(
        ARM_CANDIDATE,
        _samples(
            lane="events",
            variant=ARM_CANDIDATE,
            fixtures=(("smoke-32x64", 23),),
        ),
        source="d" * 64,
    )
    lane = next(
        item
        for item in compare_reports(baseline, candidate).lanes
        if item.lane == "events"
    )
    assert lane.status is LaneStatus.TESTED_INCOMPLETE
    assert lane.reason == "pair_key_mismatch"

    duplicated = [
        *_samples(lane="events", variant=ARM_BASELINE),
        *_samples(lane="events", variant=ARM_BASELINE, primary=50.0)[:1],
    ]
    with pytest.raises(EvidenceError) as error:
        compare_reports(
            _report(ARM_BASELINE, duplicated),
            _report(
                ARM_CANDIDATE,
                _samples(lane="events", variant=ARM_CANDIDATE),
                source="d" * 64,
            ),
        )
    assert error.value.code == "duplicate_sample"


def test_unexecuted_when_no_attempt() -> None:
    comparison = compare_reports(
        _report(ARM_BASELINE, []), _report(ARM_CANDIDATE, [], source="d" * 64)
    )
    assert comparison.status is LaneStatus.UNEXECUTED
    assert all(item.status is LaneStatus.UNEXECUTED for item in comparison.lanes)


def test_zero_primary_baseline_is_rejected() -> None:
    assert _compare_lane(
        "events", base_primary=0.0, cand_primary=0.0
    ) is LaneStatus.REJECTED


def test_zero_companion_baseline_requires_no_adverse_movement() -> None:
    companions = {"journal_append_ms": 0.0}
    unchanged = _compare_lane(
        "events", base_companions=companions, cand_companions=companions
    )
    assert unchanged is LaneStatus.QUALIFIED
    adverse = _compare_lane(
        "events", base_companions=companions, cand_companions={"journal_append_ms": 1.0}
    )
    assert adverse is LaneStatus.REJECTED


def test_threshold_boundaries_for_primary_improvement() -> None:
    exact = _compare_lane(
        "events",
        base_primary=100.0,
        cand_primary=100.0 * (1.0 - PRIMARY_MIN_IMPROVEMENT),
    )
    assert exact is LaneStatus.QUALIFIED
    below = _compare_lane(
        "events",
        base_primary=100.0,
        cand_primary=90.1,
    )
    assert below is LaneStatus.REJECTED


def test_threshold_boundaries_for_companions() -> None:
    exact = _compare_lane(
        "events",
        cand_companions={
            "journal_append_ms": 10.5,
            "sql_statements": 10.0,
            "peak_rss_kb": 10.0,
        },
    )
    assert exact is LaneStatus.QUALIFIED
    over = _compare_lane(
        "events",
        cand_companions={
            "journal_append_ms": 10.0 * (1.0 + COMPANION_MAX_REGRESSION) + 0.001,
        },
    )
    assert over is LaneStatus.REJECTED


def test_higher_is_better_direction() -> None:
    spec = LaneSpec(
        lane="events",
        primary=Measure("throughput", Direction.HIGHER_IS_BETTER),
        companions=(),
        requires_warm_samples=False,
    )
    baseline = _samples(lane="events", variant=ARM_BASELINE)
    candidate = _samples(lane="events", variant=ARM_CANDIDATE)
    for sample in baseline + candidate:
        assert "throughput" not in sample.metrics
    baseline = [
        LaneSample(
            lane="events",
            fixture="f",
            seed=1,
            repetition=index,
            status=SampleStatus.MEASURED,
            metrics={"throughput": 100.0},
        )
        for index in range(MIN_REPETITIONS)
    ]
    candidate = [
        LaneSample(
            lane="events",
            fixture="f",
            seed=1,
            repetition=index,
            status=SampleStatus.MEASURED,
            metrics={"throughput": 110.0},
        )
        for index in range(MIN_REPETITIONS)
    ]
    qualified = _lane_comparison(spec, baseline, candidate)
    assert qualified.status is LaneStatus.QUALIFIED
    assert qualified.primary_improvement == pytest.approx(0.10)
    slower = [
        LaneSample(
            lane="events",
            fixture="f",
            seed=1,
            repetition=index,
            status=SampleStatus.MEASURED,
            metrics={"throughput": 105.0},
        )
        for index in range(MIN_REPETITIONS)
    ]
    assert _lane_comparison(spec, baseline, slower).status is LaneStatus.REJECTED


def test_observation_only_divergence_is_reported_separately() -> None:
    assert (
        classify_parity(
            {"objective": "a" * 64, "observation": "b" * 64},
            {"objective": "a" * 64, "observation": "c" * 64},
        )
        == "observation_divergence"
    )
    status = _compare_lane(
        "memories",
        base_parity={"objective": "a" * 64, "observation": "b" * 64},
        cand_parity={"objective": "a" * 64, "observation": "c" * 64},
    )
    assert status is LaneStatus.REJECTED


def test_sequence_drift_is_rejected() -> None:
    assert (
        classify_parity(
            {"objective": "a" * 64, "sequence": "b" * 64},
            {"objective": "a" * 64, "sequence": "c" * 64},
        )
        == "sequence_drift"
    )
    baseline = _report(
        ARM_BASELINE,
        _samples(
            lane="observer",
            variant=ARM_BASELINE,
            parity={"objective": "a" * 64, "sequence": "b" * 64},
        ),
    )
    candidate = _report(
        ARM_CANDIDATE,
        _samples(
            lane="observer",
            variant=ARM_CANDIDATE,
            parity={"objective": "a" * 64, "sequence": "c" * 64},
        ),
        source="d" * 64,
    )
    lane = next(
        item
        for item in compare_reports(baseline, candidate).lanes
        if item.lane == "observer"
    )
    assert lane.status is LaneStatus.REJECTED
    assert lane.reason == "sequence_drift"


def test_immutable_history_corruption_is_rejected() -> None:
    baseline = _report(
        ARM_BASELINE,
        _samples(lane="events", variant=ARM_BASELINE),
        artifacts={"journal": "a" * 64},
    )
    candidate = _report(
        ARM_CANDIDATE,
        _samples(lane="events", variant=ARM_CANDIDATE),
        source="d" * 64,
        artifacts={"journal": "b" * 64},
    )
    with pytest.raises(EvidenceError) as error:
        compare_reports(baseline, candidate)
    assert error.value.code == "immutable_history_corrupted"


def test_pair_identity_mismatches_are_rejected() -> None:
    baseline = _report(ARM_BASELINE, [])
    with pytest.raises(EvidenceError) as harness_error:
        build_pair_manifest(baseline, _report(ARM_CANDIDATE, [], harness="e" * 64))
    assert harness_error.value.code == "harness_identity_mismatch"
    with pytest.raises(EvidenceError) as runtime_error:
        build_pair_manifest(
            baseline,
            _report(ARM_CANDIDATE, [], runtime={"python": "3.13.0"}),
        )
    assert runtime_error.value.code == "runtime_identity_mismatch"
    with pytest.raises(EvidenceError) as workload_error:
        build_pair_manifest(
            baseline,
            _report(
                ARM_CANDIDATE,
                [],
                workloads={"events": {"fixture": "different"}},
            ),
        )
    assert workload_error.value.code == "workload_identity_mismatch"
    with pytest.raises(EvidenceError) as digest_error:
        _report(ARM_CANDIDATE, [], source="not-a-digest")
    assert digest_error.value.code == "invalid_source_digest"
    with pytest.raises(EvidenceError) as arm_error:
        build_pair_manifest(baseline, _report(ARM_BASELINE, []))
    assert arm_error.value.code == "candidate_arm_expected"


def test_source_digest_difference_is_recorded() -> None:
    baseline = _report(ARM_BASELINE, [], source="a" * 64)
    candidate = _report(ARM_CANDIDATE, [], source="b" * 64)
    manifest = build_pair_manifest(baseline, candidate)
    assert manifest.baseline_source_digest == "a" * 64
    assert manifest.candidate_source_digest == "b" * 64


def test_unsafe_artifacts_are_not_encodable() -> None:
    report = _report(
        ARM_BASELINE,
        _samples(lane="events", variant=ARM_BASELINE),
        runtime={"python": "postgresql://user:secret@host/db"},
    )
    with pytest.raises(EvidenceError) as error:
        encode_report(report)
    assert error.value.code == "unsafe_report_value"


def test_report_rejects_payload_keys() -> None:
    report = _report(ARM_BASELINE, [])
    document = report.as_dict()
    document["workloads"]["events"] = {"payload_digest": "x"}
    with pytest.raises(EvidenceError) as error:
        decode_report(document)
    assert error.value.code == "unsafe_report_key"


def test_empty_versus_complete_page_classification() -> None:
    assert classify_source_page(0, limit=64, scan_exhausted=False) == "partial"
    assert classify_source_page(0, limit=64, scan_exhausted=True) == "complete"
    assert classify_source_page(10, limit=64, scan_exhausted=False) == "complete"
    assert classify_source_page(64, limit=64, scan_exhausted=False) == "partial"
    with pytest.raises(EvidenceError):
        classify_source_page(65, limit=64, scan_exhausted=True)


def test_variant_label_is_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PALIMPSEST_V4_PERSISTENCE_VARIANT", raising=False)
    assert resolve_variant() == ARM_BASELINE
    monkeypatch.setenv("PALIMPSEST_V4_PERSISTENCE_VARIANT", "candidate")
    assert resolve_variant() == ARM_CANDIDATE
    monkeypatch.setenv("PALIMPSEST_V4_PERSISTENCE_VARIANT", "production")
    with pytest.raises(EvidenceError) as error:
        resolve_variant()
    assert error.value.code == "invalid_variant_label"


def test_percentile_helpers() -> None:
    values = [float(index) for index in range(1, 101)]
    assert nearest_rank(values, 0.95) == 95.0
    assert nearest_rank([4.0], 0.95) == 4.0
    assert median([1.0, 3.0]) == 2.0
    assert median([1.0, 2.0, 8.0]) == 2.0
    with pytest.raises(EvidenceError):
        nearest_rank([], 0.95)


def test_cli_compare_exit_codes(tmp_path: Path) -> None:
    baseline = _report(
        ARM_BASELINE, _samples(lane="events", variant=ARM_BASELINE)
    )
    candidate = _report(
        ARM_CANDIDATE,
        _samples(lane="events", variant=ARM_CANDIDATE, primary=80.0),
        source="d" * 64,
    )
    baseline_path = tmp_path / "baseline.json"
    candidate_path = tmp_path / "candidate.json"
    output_path = tmp_path / "comparison.json"
    write_report(baseline_path, baseline)
    write_report(candidate_path, candidate)
    assert (
        main(["compare", str(baseline_path), str(candidate_path), str(output_path)])
        == 1
    )
    document = json.loads(output_path.read_text(encoding="utf-8"))
    assert document["schema"] == "v4-large-scale-persistence-comparison-v1"
    assert document["lanes"][0]["status"] == "qualified"
    assert document["status"] == "unexecuted"
    assert main(["compare", "missing.json", str(candidate_path)]) == 2


def test_comparison_requires_all_lanes_for_overall_qualification() -> None:
    baseline = _report(
        ARM_BASELINE,
        [
            sample
            for lane in LANES
            for sample in _samples(lane=lane, variant=ARM_BASELINE)
        ],
    )
    candidate = _report(
        ARM_CANDIDATE,
        [
            sample
            for lane in LANES
            for sample in _samples(
                lane=lane, variant=ARM_CANDIDATE, primary=50.0
            )
        ],
        source="d" * 64,
    )
    comparison = compare_reports(baseline, candidate)
    assert comparison.status is LaneStatus.QUALIFIED
    assert all(lane.status is LaneStatus.QUALIFIED for lane in comparison.lanes)


def test_merge_reports_preserves_matched_repetitions() -> None:
    from tests.benchmarks.v4_large_scale_persistence import merge_reports

    reports = [
        _report(
            ARM_BASELINE,
            _samples(
                lane="events", variant=ARM_BASELINE, repetitions=1
            ),
        )
        for _ in range(3)
    ]
    for index, report in enumerate(reports):
        object.__setattr__(
            report,
            "samples",
            tuple(
                LaneSample(
                    lane=sample.lane,
                    fixture=sample.fixture,
                    seed=sample.seed,
                    repetition=index,
                    status=sample.status,
                    metrics=sample.metrics,
                    parity=sample.parity,
                    sample_count=sample.sample_count,
                )
                for sample in report.samples
            ),
        )
    merged = merge_reports(reports)
    assert len(merged.samples) == 3
    assert {sample.repetition for sample in merged.samples} == {0, 1, 2}
    with pytest.raises(EvidenceError) as error:
        merge_reports([reports[0], reports[0]])
    assert error.value.code == "duplicate_sample"
    with pytest.raises(EvidenceError) as mismatch:
        merge_reports([reports[0], _report(ARM_CANDIDATE, [])])
    assert mismatch.value.code == "merge_identity_mismatch"
