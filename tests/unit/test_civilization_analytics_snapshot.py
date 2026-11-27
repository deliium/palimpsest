# mypy: ignore-errors
"""Canonical snapshot/codec tests for civilization analytics."""

from __future__ import annotations

import json

import pytest

from simulation.civilization_analytics_codec import (
    CivilizationAnalyticsCodecError,
    civilization_analytics_snapshot_digest,
    decode_civilization_analytics_snapshot,
    encode_civilization_analytics_snapshot,
)
from simulation.civilization_analytics_models import (
    CIVILIZATION_ANALYTICS_SNAPSHOT_SCHEMA,
    CivilizationAnalyticsSnapshot,
    CivilizationAnalyticsSnapshotError,
    CivilizationRegionPanel,
    CivilizationSnapshotCandidate,
    CivilizationSnapshotCoverage,
    CivilizationSnapshotWindow,
    CivilizationSourceEntry,
    CivilizationWitnessRow,
)

pytestmark = pytest.mark.unit


def _digest(n: int) -> str:
    return f"{n:064x}"


def _snapshot(*, ticks: int = 32) -> CivilizationAnalyticsSnapshot:
    witness_ids = (
        "civ-wit:" + _digest(1),
        "civ-wit:" + _digest(2),
        "civ-wit:" + _digest(3),
    )
    return CivilizationAnalyticsSnapshot(
        schema_version=CIVILIZATION_ANALYTICS_SNAPSHOT_SCHEMA,
        policy_version="civilization-analytics-policy-v1",
        run_id="run-1",
        study_id="study-1",
        ticks_committed=ticks,
        region_ids=("A", "B"),
        source_manifest=tuple(
            CivilizationSourceEntry(
                lane=lane,
                source_kind=f"{lane}-v1",
                source_version="civilization-analytics-policy-v1",
                covered_start=0,
                covered_end=ticks,
                status="complete",
                digest=_digest(10),
            )
            for lane in (
                "culture",
                "demography",
                "economy",
                "institutions",
                "macro_society",
            )
        ),
        windows=tuple(
            CivilizationSnapshotWindow(
                window_index=index,
                tick_start=index * 32,
                tick_end=min(ticks, (index + 1) * 32),
                status="matched",
                coverage=tuple(
                    CivilizationSnapshotCoverage(
                        lane=lane, status="complete", expected=4, observed=4
                    )
                    for lane in (
                        "culture",
                        "demography",
                        "economy",
                        "institutions",
                        "macro_society",
                    )
                ),
            )
            for index in range(max(1, (ticks + 31) // 32))
        ),
        candidates=(
            CivilizationSnapshotCandidate(
                civilization_id="civ-" + _digest(9),
                window_index=0,
                window_start=0,
                window_end=ticks,
                annotation="first_observed",
                region_ids=("A", "B"),
                panels=(
                    CivilizationRegionPanel(
                        region_id="A",
                        occupant_count=2,
                        cohort_counts=(("founder", 2),),
                        institution_count=1,
                        institution_owner_denominator=2,
                        exchange_counts=(("outbound:grain", 1),),
                        exchange_receipt_denominator=1,
                        cultural_counts=(("technology", 1),),
                        cultural_owner_denominator=2,
                    ),
                    CivilizationRegionPanel(
                        region_id="B",
                        occupant_count=2,
                        cohort_counts=(("founder", 2),),
                        institution_count=1,
                        institution_owner_denominator=2,
                        exchange_counts=(("inbound:grain", 1),),
                        exchange_receipt_denominator=1,
                        cultural_counts=(("technology", 1),),
                        cultural_owner_denominator=2,
                    ),
                ),
                proof_witness_ids=witness_ids,
            ),
        ),
        transitions=(),
        witnesses=tuple(
            CivilizationWitnessRow(
                witness_id=witness,
                lane=lane,
                carrier_kind=f"{lane}-carrier",
                window_start=0,
                window_end=ticks,
                region_ids=("A", "B"),
            )
            for witness, lane in zip(
                witness_ids, ("institutions", "economy", "culture"), strict=True
            )
        ),
    )


def test_roundtrip_and_digest_are_stable() -> None:
    snapshot = _snapshot()
    payload = encode_civilization_analytics_snapshot(snapshot)
    decoded = decode_civilization_analytics_snapshot(payload)
    assert decoded == snapshot
    assert encode_civilization_analytics_snapshot(decoded) == payload
    assert civilization_analytics_snapshot_digest(decoded) == (
        civilization_analytics_snapshot_digest(snapshot)
    )


def test_changed_content_changes_digest() -> None:
    assert civilization_analytics_snapshot_digest(
        _snapshot(ticks=32)
    ) != civilization_analytics_snapshot_digest(_snapshot(ticks=64))


def test_encoded_payload_does_not_leak_internal_members() -> None:
    payload = encode_civilization_analytics_snapshot(_snapshot()).decode("utf-8")
    document = json.loads(payload)
    assert "member_ids" not in document["candidates"][0]
    assert "owner_ids" not in document
    assert "owner_agent_id" not in payload


def test_unknown_field_and_wrong_version_are_rejected() -> None:
    document = json.loads(encode_civilization_analytics_snapshot(_snapshot()))
    document["unexpected"] = 1
    with pytest.raises(CivilizationAnalyticsCodecError):
        decode_civilization_analytics_snapshot(
            json.dumps(document, sort_keys=True).encode()
        )
    document = json.loads(encode_civilization_analytics_snapshot(_snapshot()))
    document["schema_version"] = "civilization-analytics-snapshot-v2"
    with pytest.raises(CivilizationAnalyticsCodecError):
        decode_civilization_analytics_snapshot(
            json.dumps(document, sort_keys=True).encode()
        )


def test_dangling_witness_reference_is_rejected() -> None:
    snapshot = _snapshot()
    document = json.loads(encode_civilization_analytics_snapshot(snapshot))
    document["candidates"][0]["proof_witness_ids"] = [
        "civ-wit:" + _digest(1),
        "civ-wit:" + _digest(2),
        "civ-wit:" + _digest(99),
    ]
    with pytest.raises(CivilizationAnalyticsSnapshotError):
        decode_civilization_analytics_snapshot(
            json.dumps(document, sort_keys=True).encode()
        )
