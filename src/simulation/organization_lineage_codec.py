"""Strict canonical codec for organization-lineage-snapshot-v1."""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping
from typing import Any, Final

from simulation.organization_lineage_models import (
    MAX_ORGANIZATION_LINEAGE_SNAPSHOT_BYTES,
    ORGANIZATION_LINEAGE_POLICY_VERSION,
    ORGANIZATION_LINEAGE_SNAPSHOT_SCHEMA,
    OrganizationLineageCoverageDelta,
    OrganizationLineageEvidenceChange,
    OrganizationLineageNode,
    OrganizationLineageObjectiveFact,
    OrganizationLineageSnapshot,
    OrganizationLineageSnapshotError,
    OrganizationLineageTransition,
)

__all__ = [
    "OrganizationLineageCodecError",
    "decode_organization_lineage_snapshot",
    "encode_organization_lineage_snapshot",
    "organization_lineage_snapshot_digest",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "simulation.organization_lineage_codec"
)

_ROOT_KEYS: Final[frozenset[str]] = frozenset(
    {
        "schema_version",
        "policy_version",
        "run_id",
        "config_fingerprint",
        "ticks_committed",
        "last_covered_boundary",
        "coverage_reason",
        "coverage_deltas",
        "nodes",
        "transitions",
        "evidence_changes",
        "objective_facts",
    }
)
_FORBIDDEN_KEYS: Final[frozenset[str]] = frozenset(
    {
        "legitimacy",
        "authority",
        "permission",
        "mandate",
        "score",
        "ranking",
        "recommendation",
    }
)


class OrganizationLineageCodecError(OrganizationLineageSnapshotError):
    """Codec-level snapshot failure."""


def _fail(code: str) -> None:
    raise OrganizationLineageCodecError(code)


def _require_mapping(value: object, code: str) -> Mapping[str, Any]:
    if type(value) is not dict:
        _fail(code)
    return value  # type: ignore[return-value]


def _reject_unknown(payload: Mapping[str, Any], allowed: frozenset[str]) -> None:
    extra = set(payload) - allowed
    if extra:
        _fail("organization_lineage_snapshot_unknown_field")
    forbidden = set(payload) & _FORBIDDEN_KEYS
    if forbidden:
        _fail("organization_lineage_snapshot_forbidden_field")


def encode_organization_lineage_snapshot(
    snapshot: OrganizationLineageSnapshot,
) -> bytes:
    """Encode one snapshot to canonical UTF-8 JSON bytes."""

    if type(snapshot) is not OrganizationLineageSnapshot:
        _fail("organization_lineage_snapshot_invalid")
    payload = {
        "schema_version": snapshot.schema_version,
        "policy_version": snapshot.policy_version,
        "run_id": snapshot.run_id,
        "config_fingerprint": snapshot.config_fingerprint,
        "ticks_committed": snapshot.ticks_committed,
        "last_covered_boundary": snapshot.last_covered_boundary,
        "coverage_reason": snapshot.coverage_reason,
        "coverage_deltas": [
            {
                "owner_agent_id": row.owner_agent_id,
                "observed_boundary": row.observed_boundary,
                "status": row.status,
            }
            for row in snapshot.coverage_deltas
        ],
        "nodes": [
            {
                "node_id": row.node_id,
                "owner_agent_id": row.owner_agent_id,
                "organization_id": row.organization_id,
                "concept_key": row.concept_key,
                "creation_tick": row.creation_tick,
                "first_seen_boundary": row.first_seen_boundary,
            }
            for row in snapshot.nodes
        ],
        "transitions": [
            {
                "transition_id": row.transition_id,
                "kind": row.kind,
                "provenance": row.provenance,
                "status": row.status,
                "predecessor_node_ids": list(row.predecessor_node_ids),
                "successor_node_ids": list(row.successor_node_ids),
                "effective_tick": row.effective_tick,
                "observed_boundary": row.observed_boundary,
                "owner_agent_id": row.owner_agent_id,
                "source_id": row.source_id,
                "carrier": row.carrier,
                "notices": list(row.notices),
            }
            for row in snapshot.transitions
        ],
        "evidence_changes": [
            {
                "node_id": row.node_id,
                "lane": row.lane,
                "reference": row.reference,
                "observed_boundary": row.observed_boundary,
                "change": row.change,
                "status_token": row.status_token,
                "evidence_ref_digests": list(row.evidence_ref_digests),
                "first_tick": row.first_tick,
                "last_tick": row.last_tick,
                "attribution": row.attribution,
            }
            for row in snapshot.evidence_changes
        ],
        "objective_facts": [
            {
                "node_id": row.node_id,
                "lane": row.lane,
                "reference": row.reference,
                "observed_boundary": row.observed_boundary,
                "fact_kind": row.fact_kind,
                "physical_ref": row.physical_ref,
            }
            for row in snapshot.objective_facts
        ],
    }
    encoded = json.dumps(
        payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    if len(encoded) > MAX_ORGANIZATION_LINEAGE_SNAPSHOT_BYTES:
        _fail("organization_lineage_snapshot_budget_overflow")
    _LOG.debug(
        "organization_lineage_snapshot_encoded run_id=%s bytes=%s",
        snapshot.run_id,
        len(encoded),
    )
    return encoded


def organization_lineage_snapshot_digest(snapshot: OrganizationLineageSnapshot) -> str:
    """Return SHA-256 hex digest of the canonical snapshot bytes."""

    return hashlib.sha256(encode_organization_lineage_snapshot(snapshot)).hexdigest()


def decode_organization_lineage_snapshot(
    payload: bytes | Mapping[str, Any],
) -> OrganizationLineageSnapshot:
    """Decode and validate one snapshot from bytes or a mapping."""

    if isinstance(payload, (bytes, bytearray)):
        if len(payload) > MAX_ORGANIZATION_LINEAGE_SNAPSHOT_BYTES:
            _fail("organization_lineage_snapshot_budget_overflow")
        try:
            decoded = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise OrganizationLineageCodecError(
                "organization_lineage_snapshot_invalid"
            ) from exc
        root = _require_mapping(decoded, "organization_lineage_snapshot_invalid")
    else:
        root = _require_mapping(payload, "organization_lineage_snapshot_invalid")
    _reject_unknown(root, _ROOT_KEYS)
    if root.get("schema_version") != ORGANIZATION_LINEAGE_SNAPSHOT_SCHEMA:
        _fail("organization_lineage_snapshot_schema_mismatch")
    if root.get("policy_version") != ORGANIZATION_LINEAGE_POLICY_VERSION:
        _fail("organization_lineage_snapshot_policy_mismatch")

    coverage = tuple(
        OrganizationLineageCoverageDelta(
            owner_agent_id=str(row["owner_agent_id"]),
            observed_boundary=int(row["observed_boundary"]),
            status=str(row["status"]),
        )
        for row in root.get("coverage_deltas", ())
    )
    nodes = tuple(
        OrganizationLineageNode(
            node_id=str(row["node_id"]),
            owner_agent_id=str(row["owner_agent_id"]),
            organization_id=str(row["organization_id"]),
            concept_key=str(row["concept_key"]),
            creation_tick=int(row["creation_tick"]),
            first_seen_boundary=int(row["first_seen_boundary"]),
        )
        for row in root.get("nodes", ())
    )
    transitions = tuple(
        OrganizationLineageTransition(
            transition_id=str(row["transition_id"]),
            kind=row["kind"],
            provenance=row["provenance"],
            status=row["status"],
            predecessor_node_ids=tuple(row.get("predecessor_node_ids", ())),
            successor_node_ids=tuple(row.get("successor_node_ids", ())),
            effective_tick=row.get("effective_tick"),
            observed_boundary=int(row["observed_boundary"]),
            owner_agent_id=row.get("owner_agent_id"),
            source_id=str(row["source_id"]),
            carrier=row.get("carrier"),
            notices=tuple(row.get("notices", ())),
        )
        for row in root.get("transitions", ())
    )
    evidence_changes = tuple(
        OrganizationLineageEvidenceChange(
            node_id=str(row["node_id"]),
            lane=row["lane"],
            reference=str(row["reference"]),
            observed_boundary=int(row["observed_boundary"]),
            change=row["change"],
            status_token=str(row["status_token"]),
            evidence_ref_digests=tuple(row.get("evidence_ref_digests", ())),
            first_tick=int(row["first_tick"]),
            last_tick=int(row["last_tick"]),
            attribution=row["attribution"],
        )
        for row in root.get("evidence_changes", ())
    )
    objective_facts = tuple(
        OrganizationLineageObjectiveFact(
            node_id=str(row["node_id"]),
            lane=row["lane"],
            reference=str(row["reference"]),
            observed_boundary=int(row["observed_boundary"]),
            fact_kind=str(row["fact_kind"]),
            physical_ref=str(row["physical_ref"]),
        )
        for row in root.get("objective_facts", ())
    )
    snapshot = OrganizationLineageSnapshot(
        schema_version=ORGANIZATION_LINEAGE_SNAPSHOT_SCHEMA,
        policy_version=ORGANIZATION_LINEAGE_POLICY_VERSION,
        run_id=str(root["run_id"]),
        config_fingerprint=str(root["config_fingerprint"]),
        ticks_committed=int(root["ticks_committed"]),
        last_covered_boundary=int(root["last_covered_boundary"]),
        coverage_reason=str(root["coverage_reason"]),
        coverage_deltas=coverage,
        nodes=nodes,
        transitions=transitions,
        evidence_changes=evidence_changes,
        objective_facts=objective_facts,
    )
    _LOG.debug(
        "organization_lineage_snapshot_decoded run_id=%s nodes=%s transitions=%s",
        snapshot.run_id,
        len(snapshot.nodes),
        len(snapshot.transitions),
    )
    return snapshot
