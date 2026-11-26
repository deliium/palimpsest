# mypy: ignore-errors
"""Institution-network report codec tests."""

from __future__ import annotations

import pytest

from analysis.institution_networks_evidence import (
    InstitutionCoverageStatus,
    InstitutionLane,
    InstitutionLaneCoverage,
    InstitutionNetworkEvidence,
    InstitutionRequirementSupport,
    InstitutionRequirementWitness,
    InstitutionUse,
    derive_institution_network_token,
    derive_institution_use_key,
)
from analysis.institution_networks_report import (
    INSTITUTION_NETWORK_REPORT_SCHEMA,
    InstitutionNetworkReportCodecError,
    build_institution_network_report,
    decode_institution_network_report,
    encode_institution_network_report,
)

pytestmark = pytest.mark.unit

_ORG_A = "org-aaaaaaaaaaaaaaaa"
_ORG_B = "org-bbbbbbbbbbbbbbbb"
_RUN = "run-report"
_CFG = "cfg-report"


def _occ(*parts: str) -> str:
    return derive_institution_network_token("occurrence", *parts)


def _coverage() -> tuple[InstitutionLaneCoverage, ...]:
    return tuple(
        InstitutionLaneCoverage(
            lane=lane,
            status=InstitutionCoverageStatus.COMPLETE,
            reasons=(),
            interval_start=0,
            interval_end=96,
        )
        for lane in InstitutionLane
    )


def _use() -> InstitutionUse:
    tokens = (_occ("report-use"),)
    key = derive_institution_use_key(
        lane=InstitutionLane.RESOURCES,
        provider_id=_ORG_A,
        consumer_id=_ORG_B,
        requirement_key="slot:report",
        source_occurrence_ids=tokens,
    )
    return InstitutionUse(
        use_key=key,
        provider_id=_ORG_A,
        consumer_id=_ORG_B,
        lane=InstitutionLane.RESOURCES,
        requirement_key="slot:report",
        source_tokens=tokens,
        last_source_tick=80,
        run_id=_RUN,
    )


def _requirement(use: InstitutionUse) -> InstitutionRequirementWitness:
    denial = derive_institution_network_token("witness", "denial", use.requirement_key)
    witness_key = derive_institution_network_token(
        "requirement",
        use.lane.value,
        use.consumer_id,
        use.requirement_key,
        InstitutionRequirementSupport.OBSERVED_MISSING_INPUT.value,
        use.use_key,
        denial,
    )
    return InstitutionRequirementWitness(
        witness_key=witness_key,
        consumer_id=use.consumer_id,
        lane=use.lane,
        requirement_key=use.requirement_key,
        support=InstitutionRequirementSupport.OBSERVED_MISSING_INPUT,
        compatible_use_key=use.use_key,
        denial_or_comparison_token=denial,
        source_tick=70,
        run_id=_RUN,
    )


def _evidence() -> InstitutionNetworkEvidence:
    use = _use()
    return InstitutionNetworkEvidence(
        run_id=_RUN,
        config_fingerprint=_CFG,
        finalized_high_water_tick=96,
        lane_coverage=_coverage(),
        uses=(use,),
        requirements=(_requirement(use),),
        losses=(),
        actor_count=2,
        buffered_event_count=1,
        attribution_row_count=0,
        paired_trial_count=0,
    )


def test_report_round_trip_and_digest() -> None:
    report = build_institution_network_report(
        _evidence(),
        committed_through=96,
        captured_through=96,
        capture_status="captured",
        seed_ids=(_ORG_A,),
        study_slot_inventory=("slot:report",),
    )
    assert report.schema_version == INSTITUTION_NETWORK_REPORT_SCHEMA
    assert report.selected_baseline_end == 96
    assert report.baseline_digest is not None
    assert len(report.scenarios) == 1
    encoded = encode_institution_network_report(report)
    decoded = decode_institution_network_report(encoded)
    assert decoded == report
    assert encode_institution_network_report(decoded) == encoded


def test_altered_bytes_rejected() -> None:
    import json

    report = build_institution_network_report(
        _evidence(),
        committed_through=96,
        captured_through=96,
        capture_status="captured",
    )
    document = json.loads(encode_institution_network_report(report))
    # Non-canonical spacing must fail the exact-bytes gate.
    forged = json.dumps(document, indent=2, ensure_ascii=True).encode("utf-8")
    with pytest.raises(InstitutionNetworkReportCodecError):
        decode_institution_network_report(forged)


def test_forbidden_field_rejected() -> None:
    report = build_institution_network_report(
        _evidence(),
        committed_through=96,
        captured_through=96,
        capture_status="captured",
    )
    import json

    document = json.loads(encode_institution_network_report(report))
    document["score"] = 1
    forged = json.dumps(
        document, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    with pytest.raises(InstitutionNetworkReportCodecError):
        decode_institution_network_report(forged)


def test_explicit_baseline_and_no_seed() -> None:
    report = build_institution_network_report(
        _evidence(),
        committed_through=96,
        captured_through=96,
        capture_status="captured",
        baseline_end=64,
    )
    assert report.selected_baseline_end == 64
    assert report.scenarios == ()
