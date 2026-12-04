"""Strict canonical codec for observer-institutions-publication-v1."""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping
from typing import Any, Final, NoReturn, cast

from simulation.observer_institutions import (
    INSTITUTIONS_MAX_ROWS,
    INSTITUTIONS_PUBLICATION_SCHEMA,
    InstitutionAgreementData,
    InstitutionAvailability,
    InstitutionCandidateData,
    InstitutionCoverage,
    InstitutionDecisionData,
    InstitutionEvidenceClass,
    InstitutionLineageData,
    InstitutionMembershipData,
    InstitutionOccurrence,
    InstitutionProcedureData,
    InstitutionPublicationError,
    InstitutionReason,
    InstitutionReferencedRecordData,
    InstitutionRoleData,
    InstitutionRow,
    InstitutionRowData,
    InstitutionRuleData,
    InstitutionSource,
    InstitutionsPublication,
    InstitutionStoredFamily,
)

__all__ = [
    "InstitutionsCodecError",
    "decode_institutions_publication",
    "encode_institutions_publication",
    "institutions_publication_digest",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "simulation.observer_institutions_codec"
)

MAX_INSTITUTIONS_PUBLICATION_BYTES: Final[int] = 8 * 1024 * 1024
_MAX_SAFE_JSON_INT: Final[int] = 2**53 - 1

_ROOT_KEYS: Final[frozenset[str]] = frozenset(
    {
        "schema_version",
        "run_id",
        "boundary",
        "predecessor_publication_hash",
        "sources",
        "coverage",
        "rows",
        "client_revision",
    }
)
_SOURCE_KEYS: Final[frozenset[str]] = frozenset(
    {"source", "publication_id", "digest"}
)
_COVERAGE_KEYS: Final[frozenset[str]] = frozenset(
    {"family", "availability", "reason", "omission_count"}
)
_ROW_KEYS: Final[frozenset[str]] = frozenset(
    {
        "id",
        "organization_id",
        "kind",
        "evidence_class",
        "source",
        "first_tick",
        "last_tick",
        "recorded_boundary",
        "data",
        "occurrence",
    }
)
_OCCURRENCE_KEYS: Final[frozenset[str]] = frozenset(
    {"event_id", "tick", "sequence"}
)
_FORBIDDEN_KEYS: Final[frozenset[str]] = frozenset(
    {
        "legitimacy",
        "authority",
        "permission",
        "mandate",
        "verdict",
        "guilt",
        "liability",
        "score",
        "ranking",
        "recommendation",
        "speech",
        "terms",
        "payload",
        "embedding",
        "alignment",
    }
)


class InstitutionsCodecError(InstitutionPublicationError):
    """Codec-level publication failure."""


def _fail(code: str) -> NoReturn:
    raise InstitutionsCodecError(code)


def _mapping(value: object, code: str) -> Mapping[str, Any]:
    if type(value) is not dict:
        _fail(code)
    return value


def _reject_unknown(payload: Mapping[str, Any], allowed: frozenset[str]) -> None:
    if set(payload) - allowed:
        _fail("observer_institutions_unknown_field")
    if set(payload) & _FORBIDDEN_KEYS:
        _fail("observer_institutions_forbidden_field")


def _as_int(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        _fail("observer_institutions_integer")
    if value < 0 or value > _MAX_SAFE_JSON_INT:
        _fail("observer_institutions_integer")
    return value


def _as_optional_int(value: object) -> int | None:
    if value is None:
        return None
    return _as_int(value)


def _as_str(value: object) -> str:
    if not isinstance(value, str):
        _fail("observer_institutions_text")
    return value


def _as_optional_str(value: object) -> str | None:
    if value is None:
        return None
    return _as_str(value)


def _as_str_tuple(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        _fail("observer_institutions_text")
    return tuple(_as_str(item) for item in value)


def encode_institutions_publication(
    publication: InstitutionsPublication,
) -> bytes:
    """Encode one publication to canonical UTF-8 JSON bytes."""

    if type(publication) is not InstitutionsPublication:
        _fail("observer_institutions_invalid")
    payload = {
        "schema_version": publication.schema_version,
        "run_id": publication.run_id,
        "boundary": publication.boundary,
        "predecessor_publication_hash": publication.predecessor_publication_hash,
        "client_revision": publication.client_revision,
        "sources": [
            {
                "source": item.source,
                "publication_id": item.publication_id,
                "digest": item.digest,
            }
            for item in publication.sources
        ],
        "coverage": [
            {
                "family": item.family,
                "availability": item.availability,
                "reason": item.reason,
                "omission_count": item.omission_count,
            }
            for item in publication.coverage
        ],
        "rows": [
            {
                "id": row.row_id,
                "organization_id": row.organization_id,
                "kind": row.kind,
                "evidence_class": row.evidence_class,
                "source": row.source,
                "first_tick": row.first_tick,
                "last_tick": row.last_tick,
                "recorded_boundary": row.recorded_boundary,
                "data": _data_payload(row),
                "occurrence": (
                    None
                    if row.occurrence is None
                    else {
                        "event_id": row.occurrence.event_id,
                        "tick": row.occurrence.tick,
                        "sequence": row.occurrence.sequence,
                    }
                ),
            }
            for row in publication.rows
        ],
    }
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
        allow_nan=False,
    ).encode("utf-8")
    if len(encoded) > MAX_INSTITUTIONS_PUBLICATION_BYTES:
        _fail("observer_institutions_budget_overflow")
    if len(publication.rows) > INSTITUTIONS_MAX_ROWS:
        _fail("observer_institutions_rows")
    _LOG.debug(
        "observer_institutions_publication_encoded run_id=%s boundary=%s "
        "rows=%s bytes=%s",
        publication.run_id,
        publication.boundary,
        len(publication.rows),
        len(encoded),
    )
    return encoded


def _data_payload(row: InstitutionRow) -> dict[str, object]:
    data = row.data
    if type(data) is InstitutionCandidateData:
        return {
            "status": data.status,
            "evidence_span_start": data.evidence_span_start,
            "evidence_span_end": data.evidence_span_end,
        }
    if type(data) is InstitutionMembershipData:
        return {
            "member_token": data.member_token,
            "status": data.status,
            "basis": data.basis,
            "temporal_scope": data.temporal_scope,
            "support_count": data.support_count,
            "contest_count": data.contest_count,
            "expiry_tick": data.expiry_tick,
        }
    if type(data) is InstitutionRoleData:
        return {
            "role_ref": data.role_ref,
            "record_kind": data.record_kind,
            "status": data.status,
            "owner_token": data.owner_token,
            "occupant_token": data.occupant_token,
            "predecessor_ref": data.predecessor_ref,
            "occupant_ref": data.occupant_ref,
        }
    if type(data) is InstitutionReferencedRecordData:
        return {
            "reference": data.reference,
            "reference_kind": data.reference_kind,
            "status": data.status,
        }
    if type(data) is InstitutionProcedureData:
        return {"reference": data.reference, "status": data.status}
    if type(data) is InstitutionDecisionData:
        return {
            "decision_kind": data.decision_kind,
            "status": data.status,
            "support_count": data.support_count,
            "contest_count": data.contest_count,
            "parent_ref": data.parent_ref,
        }
    if type(data) is InstitutionLineageData:
        return {
            "transition_id": data.transition_id,
            "transition_kind": data.transition_kind,
            "provenance": data.provenance,
            "predecessor_ids": list(data.predecessor_ids),
            "successor_ids": list(data.successor_ids),
        }
    if type(data) is InstitutionRuleData:
        return {
            "record_kind": data.record_kind,
            "status": data.status,
            "currentness": data.currentness,
            "owner_token": data.owner_token,
            "parent_ref": data.parent_ref,
            "authority_ref": data.authority_ref,
        }
    if type(data) is InstitutionAgreementData:
        return {
            "instrument_kind": data.instrument_kind,
            "status": data.status,
            "parent_ref": data.parent_ref,
        }
    _fail("observer_institutions_row_data")


def institutions_publication_digest(publication: InstitutionsPublication) -> str:
    """Return SHA-256 over canonical retained bytes."""

    return hashlib.sha256(encode_institutions_publication(publication)).hexdigest()


def _decoded_data(kind: str, value: object) -> InstitutionRowData:
    payload = _mapping(value, "observer_institutions_row_data")
    if kind == "candidate":
        _reject_unknown(
            payload,
            frozenset({"status", "evidence_span_start", "evidence_span_end"}),
        )
        return InstitutionCandidateData(
            status=_as_str(payload["status"]),
            evidence_span_start=_as_int(payload["evidence_span_start"]),
            evidence_span_end=_as_int(payload["evidence_span_end"]),
        )
    if kind == "membership":
        _reject_unknown(
            payload,
            frozenset(
                {
                    "member_token",
                    "status",
                    "basis",
                    "temporal_scope",
                    "support_count",
                    "contest_count",
                    "expiry_tick",
                }
            ),
        )
        return InstitutionMembershipData(
            member_token=_as_str(payload["member_token"]),
            status=_as_str(payload["status"]),
            basis=_as_str(payload["basis"]),
            temporal_scope=_as_str(payload["temporal_scope"]),
            support_count=_as_int(payload["support_count"]),
            contest_count=_as_int(payload["contest_count"]),
            expiry_tick=_as_optional_int(payload["expiry_tick"]),
        )
    if kind == "role":
        _reject_unknown(
            payload,
            frozenset(
                {
                    "role_ref",
                    "record_kind",
                    "status",
                    "owner_token",
                    "occupant_token",
                    "predecessor_ref",
                    "occupant_ref",
                }
            ),
        )
        return InstitutionRoleData(
            role_ref=_as_str(payload["role_ref"]),
            record_kind=_as_str(payload["record_kind"]),
            status=_as_str(payload["status"]),
            owner_token=_as_optional_str(payload["owner_token"]),
            occupant_token=_as_optional_str(payload["occupant_token"]),
            predecessor_ref=_as_optional_str(payload["predecessor_ref"]),
            occupant_ref=_as_optional_str(payload["occupant_ref"]),
        )
    if kind == "resource":
        _reject_unknown(
            payload, frozenset({"reference", "reference_kind", "status"})
        )
        return InstitutionReferencedRecordData(
            reference=_as_str(payload["reference"]),
            reference_kind=_as_str(payload["reference_kind"]),
            status=_as_optional_str(payload["status"]),
        )
    if kind == "procedure":
        _reject_unknown(payload, frozenset({"reference", "status"}))
        return InstitutionProcedureData(
            reference=_as_str(payload["reference"]),
            status=_as_optional_str(payload["status"]),
        )
    if kind == "decision":
        _reject_unknown(
            payload,
            frozenset(
                {
                    "decision_kind",
                    "status",
                    "support_count",
                    "contest_count",
                    "parent_ref",
                }
            ),
        )
        return InstitutionDecisionData(
            decision_kind=_as_str(payload["decision_kind"]),
            status=_as_str(payload["status"]),
            support_count=_as_int(payload["support_count"]),
            contest_count=_as_int(payload["contest_count"]),
            parent_ref=_as_optional_str(payload["parent_ref"]),
        )
    if kind == "lineage":
        _reject_unknown(
            payload,
            frozenset(
                {
                    "transition_id",
                    "transition_kind",
                    "provenance",
                    "predecessor_ids",
                    "successor_ids",
                }
            ),
        )
        return InstitutionLineageData(
            transition_id=_as_str(payload["transition_id"]),
            transition_kind=_as_str(payload["transition_kind"]),
            provenance=_as_str(payload["provenance"]),
            predecessor_ids=_as_str_tuple(payload["predecessor_ids"]),
            successor_ids=_as_str_tuple(payload["successor_ids"]),
        )
    if kind == "dispute_rule":
        _reject_unknown(
            payload,
            frozenset(
                {
                    "record_kind",
                    "status",
                    "currentness",
                    "owner_token",
                    "parent_ref",
                    "authority_ref",
                }
            ),
        )
        return InstitutionRuleData(
            record_kind=_as_str(payload["record_kind"]),
            status=_as_str(payload["status"]),
            currentness=_as_str(payload["currentness"]),
            owner_token=_as_optional_str(payload["owner_token"]),
            parent_ref=_as_optional_str(payload["parent_ref"]),
            authority_ref=_as_optional_str(payload["authority_ref"]),
        )
    if kind == "agreement":
        _reject_unknown(
            payload, frozenset({"instrument_kind", "status", "parent_ref"})
        )
        return InstitutionAgreementData(
            instrument_kind=_as_str(payload["instrument_kind"]),
            status=_as_str(payload["status"]),
            parent_ref=_as_optional_str(payload["parent_ref"]),
        )
    _fail("observer_institutions_row_kind")


def decode_institutions_publication(
    payload: bytes | Mapping[str, Any],
) -> InstitutionsPublication:
    """Decode and validate one publication from bytes or a mapping."""

    if isinstance(payload, (bytes, bytearray)):
        if len(payload) > MAX_INSTITUTIONS_PUBLICATION_BYTES:
            _fail("observer_institutions_budget_overflow")
        try:
            decoded = json.loads(
                payload.decode("utf-8"),
                parse_constant=lambda _value: _fail(
                    "observer_institutions_non_finite"
                ),
            )
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise InstitutionsCodecError(
                "observer_institutions_invalid"
            ) from exc
        root = _mapping(decoded, "observer_institutions_invalid")
    else:
        root = _mapping(payload, "observer_institutions_invalid")
    _reject_unknown(root, _ROOT_KEYS)
    if root.get("schema_version") != INSTITUTIONS_PUBLICATION_SCHEMA:
        _fail("observer_institutions_schema")
    source_rows = _list_of_mappings(root.get("sources"), "sources")
    for item in source_rows:
        _reject_unknown(item, _SOURCE_KEYS)
    sources = tuple(
        InstitutionSource(
            source=_as_str(item["source"]),
            publication_id=_as_str(item["publication_id"]),
            digest=_as_str(item["digest"]),
        )
        for item in source_rows
    )
    coverage_rows = _list_of_mappings(root.get("coverage"), "coverage")
    for item in coverage_rows:
        _reject_unknown(item, _COVERAGE_KEYS)
    coverage = tuple(
        InstitutionCoverage(
            family=cast(InstitutionStoredFamily, _as_str(item["family"])),
            availability=cast(
                InstitutionAvailability, _as_str(item["availability"])
            ),
            reason=cast(InstitutionReason | None, _as_optional_str(item["reason"])),
            omission_count=_as_int(item["omission_count"]),
        )
        for item in coverage_rows
    )
    rows_list = _list_of_mappings(root.get("rows"), "rows")
    if len(rows_list) > INSTITUTIONS_MAX_ROWS:
        _fail("observer_institutions_rows")
    rows: list[InstitutionRow] = []
    for item in rows_list:
        _reject_unknown(item, _ROW_KEYS)
        kind = _as_str(item["kind"])
        occurrence_value = item.get("occurrence")
        occurrence = None
        if occurrence_value is not None:
            occurrence_payload = _mapping(
                occurrence_value, "observer_institutions_occurrence"
            )
            _reject_unknown(occurrence_payload, _OCCURRENCE_KEYS)
            occurrence = InstitutionOccurrence(
                event_id=_as_str(occurrence_payload["event_id"]),
                tick=_as_int(occurrence_payload["tick"]),
                sequence=_as_int(occurrence_payload["sequence"]),
            )
        rows.append(
            InstitutionRow(
                row_id=_as_str(item["id"]),
                organization_id=_as_str(item["organization_id"]),
                kind=kind,
                evidence_class=cast(
                    InstitutionEvidenceClass, _as_str(item["evidence_class"])
                ),
                source=_as_str(item["source"]),
                first_tick=_as_int(item["first_tick"]),
                last_tick=_as_int(item["last_tick"]),
                recorded_boundary=_as_int(item["recorded_boundary"]),
                data=_decoded_data(kind, item.get("data")),
                occurrence=occurrence,
            )
        )
    publication = InstitutionsPublication(
        run_id=_as_str(root["run_id"]),
        boundary=_as_int(root["boundary"]),
        predecessor_publication_hash=_as_optional_str(
            root["predecessor_publication_hash"]
        ),
        sources=sources,
        coverage=coverage,
        rows=tuple(rows),
        schema_version=_as_str(root["schema_version"]),
        client_revision=_as_str(root["client_revision"]),
    )
    _LOG.debug(
        "observer_institutions_publication_decoded run_id=%s boundary=%s rows=%s",
        publication.run_id,
        publication.boundary,
        len(publication.rows),
    )
    return publication


def _list_of_mappings(value: object, code: str) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        _fail(f"observer_institutions_{code}")
    result: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            _fail(f"observer_institutions_{code}")
        result.append(item)
    return result
