"""Observer comparison contract: canonical, closed, and score-free."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from simulation.observer_comparison import (
    COMPARISON_INDICATORS,
    COMPARISON_SCHEMA_VERSION,
    ComparisonArtifactError,
    ComparisonCoverage,
    ComparisonCoverageSummary,
    ComparisonEvidenceClass,
    ComparisonFamily,
    ComparisonReason,
    ComparisonSample,
    ComparisonScope,
    ComparisonScopeKind,
    ComparisonSeries,
    ComparisonShock,
    ComparisonSnapshot,
    ComparisonSourceRef,
    ComparisonStratum,
    ComparisonView,
    comparison_digest,
    comparison_registry_for_view,
    decode_comparison_snapshot,
    encode_comparison_snapshot,
)

ROOT = Path(__file__).resolve().parents[2]
CONTRACT_MODULE = ROOT / "src" / "simulation" / "observer_comparison.py"
RUN_ID = "run-comparison-1"
CANDIDATE_ID = "msoc-0123456789abcdef"
DIGEST = "a" * 64

RUN_SCOPE = ComparisonScope(kind=ComparisonScopeKind.RUN, run_id=RUN_ID)
CANDIDATE_SCOPE = ComparisonScope(
    kind=ComparisonScopeKind.CANDIDATE,
    run_id=RUN_ID,
    candidate_id=CANDIDATE_ID,
)
SHOCK = ComparisonShock(
    shock_id="shock-1",
    tick=32,
    kind="flood_like",
    origin="scheduled",
    event_token="shock-token-1",
)


def _sample(
    indicator_id: str,
    *,
    coverage: ComparisonCoverage = ComparisonCoverage.COMPLETE,
    reason: ComparisonReason = ComparisonReason.OBSERVED,
    value: int | None = 1,
    boundary: int | None = 32,
    interval_start: int | None = None,
    interval_end: int | None = None,
    shock_id: str | None = None,
    shock_offset: int | None = None,
    evidence_class: ComparisonEvidenceClass = ComparisonEvidenceClass.SUBJECTIVE,
) -> ComparisonSample:
    return ComparisonSample(
        indicator_id=indicator_id,
        evidence_class=evidence_class,
        coverage=coverage,
        reason=reason,
        value=value,
        boundary=boundary,
        interval_start=interval_start,
        interval_end=interval_end,
        shock_id=shock_id,
        shock_offset=shock_offset,
        source_ref=DIGEST,
    )


def _series(
    indicator_id: str,
    *,
    scope: ComparisonScope = RUN_SCOPE,
    family: ComparisonFamily = ComparisonFamily.POPULATION,
    samples: tuple[ComparisonSample, ...] | None = None,
    stratum: ComparisonStratum | None = None,
    shock_id: str | None = None,
) -> ComparisonSeries:
    if samples is None:
        samples = (_sample(indicator_id),)
    return ComparisonSeries(
        scope=scope,
        family=family,
        indicator_id=indicator_id,
        samples=samples,
        stratum=stratum,
        shock_id=shock_id,
    )


def _snapshot(
    *,
    view: ComparisonView = ComparisonView.RESEARCHER,
    series: tuple[ComparisonSeries, ...] = (),
) -> ComparisonSnapshot:
    scopes = (
        (RUN_SCOPE, CANDIDATE_SCOPE)
        if view is ComparisonView.RESEARCHER
        else (RUN_SCOPE,)
    )
    return ComparisonSnapshot(
        run_id=RUN_ID,
        view=view,
        head_boundary=32,
        predecessor_commit_hash=DIGEST,
        source_manifest=(ComparisonSourceRef("journal", DIGEST, "complete"),),
        scopes=scopes,
        indicators=comparison_registry_for_view(view),
        shocks=(SHOCK,),
        series=series,
        coverage=ComparisonCoverageSummary(
            coverage=ComparisonCoverage.COMPLETE,
            observed=1,
            expected=1,
        ),
        revision="",
    )


def test_registry_is_closed_and_eight_families() -> None:
    families = {indicator.family for indicator in COMPARISON_INDICATORS}
    assert families == set(ComparisonFamily)
    assert len(COMPARISON_INDICATORS) == len(
        {indicator.indicator_id for indicator in COMPARISON_INDICATORS}
    )
    assert {
        indicator.indicator_id
        for indicator in comparison_registry_for_view(ComparisonView.OBJECTIVE)
    } < {indicator.indicator_id for indicator in COMPARISON_INDICATORS}


def test_round_trip_preserves_zero_null_and_exact_clocks() -> None:
    series = (
        _series(
            "living_bodies",
            samples=(
                _sample(
                    "living_bodies",
                    value=0,
                    evidence_class=ComparisonEvidenceClass.ANALYTICAL,
                ),
                _sample(
                    "living_bodies",
                    boundary=64,
                    coverage=ComparisonCoverage.UNAVAILABLE,
                    reason=ComparisonReason.SCOPE_UNPROVEN,
                    value=None,
                ),
            ),
            scope=CANDIDATE_SCOPE,
        ),
        _series(
            "completed_exchanges",
            family=ComparisonFamily.ECONOMY,
            samples=(
                _sample(
                    "completed_exchanges",
                    boundary=None,
                    interval_start=0,
                    interval_end=32,
                    value=2,
                    evidence_class=ComparisonEvidenceClass.OBJECTIVE,
                ),
            ),
        ),
        _series(
            "managed_stock_quantity",
            family=ComparisonFamily.RESOURCE_SUSTAINABILITY,
            stratum=ComparisonStratum(kind="water", unit="litre"),
            samples=(
                _sample(
                    "managed_stock_quantity",
                    value=100,
                    evidence_class=ComparisonEvidenceClass.OBJECTIVE,
                ),
            ),
        ),
        _series(
            "pre_shock_cohort_retention_milli",
            family=ComparisonFamily.RESILIENCE,
            shock_id=SHOCK.shock_id,
            samples=(
                _sample(
                    "pre_shock_cohort_retention_milli",
                    value=500,
                    boundary=33,
                    shock_id=SHOCK.shock_id,
                    shock_offset=1,
                    evidence_class=ComparisonEvidenceClass.OBJECTIVE,
                ),
            ),
        ),
    )
    snapshot = _snapshot(series=series)
    payload = encode_comparison_snapshot(snapshot)
    decoded = decode_comparison_snapshot(payload)
    assert decoded == snapshot
    assert decoded.revision == comparison_digest(snapshot)
    assert decoded.series[0].samples[0].value == 0
    assert decoded.series[0].samples[1].value is None


def test_objective_projection_cannot_name_candidate_or_private_indicator() -> None:
    with pytest.raises(ComparisonArtifactError, match="view_scope"):
        _snapshot(
            view=ComparisonView.OBJECTIVE,
            series=(_series("living_bodies", scope=CANDIDATE_SCOPE),),
        )
    with pytest.raises(ComparisonArtifactError, match="view_indicator"):
        _snapshot(
            view=ComparisonView.OBJECTIVE,
            series=(
                _series(
                    "owner_recognized_institution_concepts",
                    family=ComparisonFamily.INSTITUTIONS,
                ),
            ),
        )


def test_duplicate_sample_and_duplicate_series_fail_closed() -> None:
    sample = _sample("living_bodies")
    with pytest.raises(ComparisonArtifactError, match="duplicate_sample"):
        _series("living_bodies", samples=(sample, sample))
    first = _series("living_bodies")
    with pytest.raises(ComparisonArtifactError, match="duplicate_series"):
        _snapshot(series=(first, first))


def test_same_closing_boundary_and_flow_interval_are_distinct() -> None:
    boundary = _series(
        "living_bodies",
        samples=(_sample("living_bodies", boundary=32),),
    )
    flow = _series(
        "completed_exchanges",
        family=ComparisonFamily.ECONOMY,
        samples=(
            _sample(
                "completed_exchanges",
                boundary=None,
                interval_start=0,
                interval_end=32,
                evidence_class=ComparisonEvidenceClass.OBJECTIVE,
            ),
        ),
    )
    snapshot = _snapshot(series=(boundary, flow))
    assert len(snapshot.series) == 2


def test_bad_temporal_and_shock_offsets_fail_closed() -> None:
    with pytest.raises(ComparisonArtifactError, match="invalid_temporal"):
        _sample("living_bodies", boundary=None)
    with pytest.raises(ComparisonArtifactError, match="invalid_temporal"):
        _sample("living_bodies", boundary=32, interval_start=0, interval_end=32)
    with pytest.raises(ComparisonArtifactError, match="invalid_temporal"):
        _snapshot(
            series=(
                _series(
                    "pre_shock_cohort_retained",
                    family=ComparisonFamily.RESILIENCE,
                    shock_id=SHOCK.shock_id,
                    samples=(
                        _sample(
                            "pre_shock_cohort_retained",
                            boundary=40,
                            shock_id=SHOCK.shock_id,
                            shock_offset=1,
                            evidence_class=ComparisonEvidenceClass.OBJECTIVE,
                        ),
                    ),
                ),
            )
        )


def test_codec_rejects_unknown_fields_duplicates_and_bad_integers() -> None:
    payload = encode_comparison_snapshot(_snapshot(series=(_series("living_bodies"),)))
    data = json.loads(payload)
    data["unexpected"] = True
    with pytest.raises(ComparisonArtifactError, match="unknown_field"):
        decode_comparison_snapshot(json.dumps(data).encode())

    duplicate = payload.decode("utf-8").replace(
        '"run_id":"run-comparison-1"',
        '"run_id":"run-comparison-1","run_id":"run-comparison-1"',
        1,
    )
    with pytest.raises(ComparisonArtifactError, match="duplicate_key"):
        decode_comparison_snapshot(duplicate.encode())

    data = json.loads(payload)
    data["head_boundary"] = True
    with pytest.raises(ComparisonArtifactError, match="invalid_integer"):
        decode_comparison_snapshot(json.dumps(data).encode())

    data = json.loads(payload)
    data["series"][0]["samples"][0]["value"] = 9_007_199_254_740_992
    with pytest.raises(ComparisonArtifactError, match="invalid_integer"):
        decode_comparison_snapshot(json.dumps(data).encode())


def test_codec_rejects_tampered_revision() -> None:
    snapshot = _snapshot(series=(_series("living_bodies"),))
    payload = encode_comparison_snapshot(snapshot)
    data = json.loads(payload)
    data["revision"] = "0" * 64
    with pytest.raises(ComparisonArtifactError, match="digest_mismatch"):
        decode_comparison_snapshot(json.dumps(data).encode())


def test_contract_has_no_score_or_composite_surface() -> None:
    source = CONTRACT_MODULE.read_text(encoding="utf-8")
    assert COMPARISON_SCHEMA_VERSION in source
    assert "composite" not in source.lower()
    assert "require_exact_nonneg_int" in source
