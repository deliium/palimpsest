"""Strict canonical codec for civilization-analytics-snapshot-v1."""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping
from typing import Any, Final, NoReturn

from simulation.civilization_analytics_models import (
    CIVILIZATION_ANALYTICS_POLICY_VERSION,
    CIVILIZATION_ANALYTICS_SNAPSHOT_SCHEMA,
    MAX_CIVILIZATION_ANALYTICS_SNAPSHOT_BYTES,
    CivilizationAnalyticsSnapshot,
    CivilizationAnalyticsSnapshotError,
    CivilizationRegionPanel,
    CivilizationSnapshotCandidate,
    CivilizationSnapshotCoverage,
    CivilizationSnapshotTransition,
    CivilizationSnapshotWindow,
    CivilizationSourceEntry,
    CivilizationWitnessRow,
)

__all__ = [
    "CivilizationAnalyticsCodecError",
    "civilization_analytics_snapshot_digest",
    "decode_civilization_analytics_snapshot",
    "encode_civilization_analytics_snapshot",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "simulation.civilization_analytics_codec"
)

_ROOT_KEYS: Final[frozenset[str]] = frozenset(
    {
        "schema_version",
        "policy_version",
        "run_id",
        "study_id",
        "ticks_committed",
        "region_ids",
        "source_manifest",
        "windows",
        "candidates",
        "transitions",
        "witnesses",
    }
)
_FORBIDDEN_KEYS: Final[frozenset[str]] = frozenset(
    {
        "member_ids",
        "owner_ids",
        "legitimacy",
        "authority",
        "permission",
        "score",
        "ranking",
        "recommendation",
        "payload",
        "content",
    }
)


class CivilizationAnalyticsCodecError(CivilizationAnalyticsSnapshotError):
    """Codec-level snapshot failure."""


def _fail(code: str) -> NoReturn:
    raise CivilizationAnalyticsCodecError(code)


def _mapping(value: object, code: str) -> Mapping[str, Any]:
    if type(value) is not dict:
        _fail(code)
    return value


def _reject(payload: Mapping[str, Any], allowed: frozenset[str]) -> None:
    if set(payload) - allowed:
        _fail("civilization_analytics_invalid_snapshot")
    if set(payload) & _FORBIDDEN_KEYS:
        _fail("civilization_analytics_invalid_snapshot")


def _coverage_payload(row: CivilizationSnapshotCoverage) -> dict[str, object]:
    return {
        "lane": row.lane,
        "status": row.status,
        "expected": row.expected,
        "observed": row.observed,
        "reason_code": row.reason_code,
    }


def _panel_payload(row: CivilizationRegionPanel) -> dict[str, object]:
    return {
        "region_id": row.region_id,
        "occupant_count": row.occupant_count,
        "cohort_counts": [list(item) for item in row.cohort_counts],
        "institution_count": row.institution_count,
        "institution_owner_denominator": row.institution_owner_denominator,
        "exchange_counts": [list(item) for item in row.exchange_counts],
        "exchange_receipt_denominator": row.exchange_receipt_denominator,
        "cultural_counts": [list(item) for item in row.cultural_counts],
        "cultural_owner_denominator": row.cultural_owner_denominator,
    }


def encode_civilization_analytics_snapshot(
    snapshot: CivilizationAnalyticsSnapshot,
) -> bytes:
    """Encode one snapshot to canonical UTF-8 JSON bytes."""

    if type(snapshot) is not CivilizationAnalyticsSnapshot:
        _fail("civilization_analytics_invalid_snapshot")
    payload = {
        "schema_version": snapshot.schema_version,
        "policy_version": snapshot.policy_version,
        "run_id": snapshot.run_id,
        "study_id": snapshot.study_id,
        "ticks_committed": snapshot.ticks_committed,
        "region_ids": list(snapshot.region_ids),
        "source_manifest": [
            {
                "lane": row.lane,
                "source_kind": row.source_kind,
                "source_version": row.source_version,
                "covered_start": row.covered_start,
                "covered_end": row.covered_end,
                "status": row.status,
                "digest": row.digest,
                "reason_code": row.reason_code,
            }
            for row in snapshot.source_manifest
        ],
        "windows": [
            {
                "window_index": row.window_index,
                "tick_start": row.tick_start,
                "tick_end": row.tick_end,
                "status": row.status,
                "coverage": [_coverage_payload(item) for item in row.coverage],
            }
            for row in snapshot.windows
        ],
        "candidates": [
            {
                "civilization_id": row.civilization_id,
                "window_index": row.window_index,
                "window_start": row.window_start,
                "window_end": row.window_end,
                "annotation": row.annotation,
                "region_ids": list(row.region_ids),
                "panels": [_panel_payload(item) for item in row.panels],
                "proof_witness_ids": list(row.proof_witness_ids),
            }
            for row in snapshot.candidates
        ],
        "transitions": [
            {
                "transition_id": row.transition_id,
                "source_id": row.source_id,
                "target_id": row.target_id,
                "source_window_start": row.source_window_start,
                "target_window_start": row.target_window_start,
                "labels": list(row.labels),
                "added_region_ids": list(row.added_region_ids),
                "removed_region_ids": list(row.removed_region_ids),
                "shared_owner_count": row.shared_owner_count,
                "previous_owner_count": row.previous_owner_count,
                "current_owner_count": row.current_owner_count,
                "institution_witness_id": row.institution_witness_id,
                "cultural_witness_id": row.cultural_witness_id,
            }
            for row in snapshot.transitions
        ],
        "witnesses": [
            {
                "witness_id": row.witness_id,
                "lane": row.lane,
                "carrier_kind": row.carrier_kind,
                "window_start": row.window_start,
                "window_end": row.window_end,
                "region_ids": list(row.region_ids),
            }
            for row in snapshot.witnesses
        ],
    }
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
        allow_nan=False,
    ).encode("utf-8")
    if len(encoded) > MAX_CIVILIZATION_ANALYTICS_SNAPSHOT_BYTES:
        _fail("civilization_analytics_limit_exceeded")
    _LOG.debug(
        "civilization_analytics_snapshot_encoded run_id=%s bytes=%s",
        snapshot.run_id,
        len(encoded),
    )
    return encoded


def civilization_analytics_snapshot_digest(
    snapshot: CivilizationAnalyticsSnapshot,
) -> str:
    """Return SHA-256 hex digest of the canonical snapshot bytes."""

    return hashlib.sha256(encode_civilization_analytics_snapshot(snapshot)).hexdigest()


def _int_list_pairs(value: object) -> tuple[tuple[str, int], ...]:
    if not isinstance(value, list):
        _fail("civilization_analytics_invalid_snapshot")
    out: list[tuple[str, int]] = []
    for item in value:
        if not isinstance(item, list) or len(item) != 2:
            _fail("civilization_analytics_invalid_snapshot")
        out.append((str(item[0]), int(item[1])))
    return tuple(out)


def decode_civilization_analytics_snapshot(
    payload: bytes | Mapping[str, Any],
) -> CivilizationAnalyticsSnapshot:
    """Decode and strictly validate one snapshot."""

    if isinstance(payload, (bytes, bytearray)):
        if len(payload) > MAX_CIVILIZATION_ANALYTICS_SNAPSHOT_BYTES:
            _fail("civilization_analytics_limit_exceeded")
        try:
            decoded = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CivilizationAnalyticsCodecError(
                "civilization_analytics_invalid_snapshot"
            ) from exc
        root = _mapping(decoded, "civilization_analytics_invalid_snapshot")
    else:
        root = _mapping(payload, "civilization_analytics_invalid_snapshot")
    _reject(root, _ROOT_KEYS)
    if root.get("schema_version") != CIVILIZATION_ANALYTICS_SNAPSHOT_SCHEMA:
        _fail("civilization_analytics_invalid_snapshot")
    if root.get("policy_version") != CIVILIZATION_ANALYTICS_POLICY_VERSION:
        _fail("civilization_analytics_invalid_snapshot")

    try:
        manifest = tuple(
            CivilizationSourceEntry(
                lane=str(row["lane"]),
                source_kind=str(row["source_kind"]),
                source_version=str(row["source_version"]),
                covered_start=int(row["covered_start"]),
                covered_end=int(row["covered_end"]),
                status=row["status"],
                digest=row.get("digest"),
                reason_code=row.get("reason_code"),
            )
            for row in root.get("source_manifest", ())
        )
        windows = tuple(
            CivilizationSnapshotWindow(
                window_index=int(row["window_index"]),
                tick_start=int(row["tick_start"]),
                tick_end=int(row["tick_end"]),
                status=row["status"],
                coverage=tuple(
                    CivilizationSnapshotCoverage(
                        lane=str(item["lane"]),
                        status=item["status"],
                        expected=int(item["expected"]),
                        observed=int(item["observed"]),
                        reason_code=item.get("reason_code"),
                    )
                    for item in row.get("coverage", ())
                ),
            )
            for row in root.get("windows", ())
        )
        witnesses = tuple(
            CivilizationWitnessRow(
                witness_id=str(row["witness_id"]),
                lane=str(row["lane"]),
                carrier_kind=str(row["carrier_kind"]),
                window_start=int(row["window_start"]),
                window_end=int(row["window_end"]),
                region_ids=tuple(row.get("region_ids", ())),
            )
            for row in root.get("witnesses", ())
        )
        candidates = tuple(
            CivilizationSnapshotCandidate(
                civilization_id=str(row["civilization_id"]),
                window_index=int(row["window_index"]),
                window_start=int(row["window_start"]),
                window_end=int(row["window_end"]),
                annotation=row.get("annotation"),
                region_ids=tuple(row.get("region_ids", ())),
                panels=tuple(
                    CivilizationRegionPanel(
                        region_id=str(item["region_id"]),
                        occupant_count=int(item["occupant_count"]),
                        cohort_counts=_int_list_pairs(item.get("cohort_counts", [])),
                        institution_count=int(item["institution_count"]),
                        institution_owner_denominator=int(
                            item["institution_owner_denominator"]
                        ),
                        exchange_counts=_int_list_pairs(
                            item.get("exchange_counts", [])
                        ),
                        exchange_receipt_denominator=int(
                            item["exchange_receipt_denominator"]
                        ),
                        cultural_counts=_int_list_pairs(
                            item.get("cultural_counts", [])
                        ),
                        cultural_owner_denominator=int(
                            item["cultural_owner_denominator"]
                        ),
                    )
                    for item in row.get("panels", ())
                ),
                proof_witness_ids=tuple(row.get("proof_witness_ids", ())),
            )
            for row in root.get("candidates", ())
        )
        transitions = tuple(
            CivilizationSnapshotTransition(
                transition_id=str(row["transition_id"]),
                source_id=str(row["source_id"]),
                target_id=str(row["target_id"]),
                source_window_start=int(row["source_window_start"]),
                target_window_start=int(row["target_window_start"]),
                labels=tuple(row.get("labels", ())),
                added_region_ids=tuple(row.get("added_region_ids", ())),
                removed_region_ids=tuple(row.get("removed_region_ids", ())),
                shared_owner_count=int(row["shared_owner_count"]),
                previous_owner_count=int(row["previous_owner_count"]),
                current_owner_count=int(row["current_owner_count"]),
                institution_witness_id=row.get("institution_witness_id"),
                cultural_witness_id=row.get("cultural_witness_id"),
            )
            for row in root.get("transitions", ())
        )
        snapshot = CivilizationAnalyticsSnapshot(
            schema_version=CIVILIZATION_ANALYTICS_SNAPSHOT_SCHEMA,
            policy_version=CIVILIZATION_ANALYTICS_POLICY_VERSION,
            run_id=str(root["run_id"]),
            study_id=str(root["study_id"]),
            ticks_committed=int(root["ticks_committed"]),
            region_ids=tuple(root.get("region_ids", ())),
            source_manifest=manifest,
            windows=windows,
            candidates=candidates,
            transitions=transitions,
            witnesses=witnesses,
        )
    except (KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, CivilizationAnalyticsSnapshotError):
            raise
        raise CivilizationAnalyticsCodecError(
            "civilization_analytics_invalid_snapshot"
        ) from exc
    _LOG.debug(
        "civilization_analytics_snapshot_decoded run_id=%s windows=%s "
        "candidates=%s transitions=%s",
        snapshot.run_id,
        len(snapshot.windows),
        len(snapshot.candidates),
        len(snapshot.transitions),
    )
    return snapshot
