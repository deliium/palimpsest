"""Immutable retained evidence for the institution-explorer sidecar.

The publication is a detached, read-only projection over one finalized run
boundary. It keeps objective receipts, owner-attributed claims and detached
analytical candidates structurally separate. It never carries world authority,
raw speech, ledger identifiers or embeddings.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass
from typing import Final, Literal, NoReturn, Protocol, runtime_checkable

__all__ = [
    "INSTITUTIONS_CLIENT_REVISION_DOMAIN",
    "INSTITUTIONS_MAX_ENDPOINTS",
    "INSTITUTIONS_MAX_ROWS",
    "INSTITUTIONS_PUBLICATION_SCHEMA",
    "OBSERVER_INSTITUTIONS_PROTOCOL",
    "InstitutionAgreementData",
    "InstitutionBoundary",
    "InstitutionCandidateData",
    "InstitutionCoverage",
    "InstitutionDecisionData",
    "InstitutionEvidenceClass",
    "InstitutionFamily",
    "InstitutionLineageData",
    "InstitutionMembershipData",
    "InstitutionOccurrence",
    "InstitutionProcedureData",
    "InstitutionPublicationError",
    "InstitutionReadPort",
    "InstitutionReferencedRecordData",
    "InstitutionRoleData",
    "InstitutionRow",
    "InstitutionRowData",
    "InstitutionRuleData",
    "InstitutionSource",
    "InstitutionStoredFamily",
    "InstitutionWritePort",
    "InstitutionsPublication",
    "institution_client_revision",
    "institution_row_family",
    "stored_families",
]

_LOG: Final[logging.Logger] = logging.getLogger("simulation.observer_institutions")

INSTITUTIONS_PUBLICATION_SCHEMA: Final[str] = "observer-institutions-publication-v1"
OBSERVER_INSTITUTIONS_PROTOCOL: Final[str] = "observer-institutions-v1"
INSTITUTIONS_CLIENT_REVISION_DOMAIN: Final[str] = (
    "palimpsest.observer_institutions.client_revision.v1"
)
INSTITUTIONS_MAX_ROWS: Final[int] = 20_000
INSTITUTIONS_MAX_ENDPOINTS: Final[int] = 64
_MAX_SOURCES: Final[int] = 12
_MAX_SAFE_JSON_INT: Final[int] = 2**53 - 1
_TOKEN_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_DIGEST_RE: Final[re.Pattern[str]] = re.compile(r"^[a-f0-9]{64}$")

InstitutionFamily = Literal[
    "boundaries",
    "organizations",
    "membership",
    "roles",
    "resources",
    "procedures",
    "decisions",
    "lineage",
    "disputes_rules",
    "agreements",
    "timeline",
]
InstitutionStoredFamily = Literal[
    "organizations",
    "membership",
    "roles",
    "resources",
    "procedures",
    "decisions",
    "lineage",
    "disputes_rules",
    "agreements",
]
InstitutionEvidenceClass = Literal[
    "objective_receipt", "owner_claim", "analytical"
]
InstitutionAvailability = Literal["complete", "partial", "unavailable"]
InstitutionReason = Literal[
    "not_captured",
    "unlinked",
    "ambiguous",
    "truncated",
    "legacy_version",
    "boundary_mismatch",
]
InstitutionCurrentness = Literal["current", "not_current", "unknown"]
InstitutionRecordKind = Literal[
    "case",
    "claim",
    "counterclaim",
    "testimony_reference",
    "rule_reference",
    "rule",
    "rule_response",
    "proposal",
    "response",
]

_STORED_FAMILIES: Final[tuple[InstitutionStoredFamily, ...]] = (
    "organizations",
    "membership",
    "roles",
    "resources",
    "procedures",
    "decisions",
    "lineage",
    "disputes_rules",
    "agreements",
)
_FAMILIES: Final[frozenset[str]] = frozenset(
    {"boundaries", "timeline", *_STORED_FAMILIES}
)
_EVIDENCE_CLASSES: Final[frozenset[str]] = frozenset(
    {"objective_receipt", "owner_claim", "analytical"}
)
_AVAILABILITY: Final[frozenset[str]] = frozenset(
    {"complete", "partial", "unavailable"}
)
_REASONS: Final[frozenset[str]] = frozenset(
    {
        "not_captured",
        "unlinked",
        "ambiguous",
        "truncated",
        "legacy_version",
        "boundary_mismatch",
    }
)
_SOURCES: Final[frozenset[str]] = frozenset(
    {
        "organization",
        "organization_history",
        "organization_lineage",
        "office",
        "formal_rule",
        "dispute",
        "diplomacy",
        "border",
        "commitment",
        "physical_event",
    }
)
_CURRENTNESS: Final[frozenset[str]] = frozenset(
    {"current", "not_current", "unknown"}
)
_RECORD_KINDS: Final[frozenset[str]] = frozenset(
    {
        "case",
        "claim",
        "counterclaim",
        "testimony_reference",
        "rule_reference",
        "rule",
        "rule_response",
        "proposal",
        "response",
    }
)
_ROLE_KINDS: Final[frozenset[str]] = frozenset(
    {"reference", "assignment", "occupant", "vacancy", "succession"}
)
_LINEAGE_KINDS: Final[frozenset[str]] = frozenset(
    {"split", "merge", "dissolve", "create_successor", "absorb"}
)
_INSTRUMENT_KINDS: Final[frozenset[str]] = frozenset(
    {
        "internal_commitment",
        "diplomatic_instrument",
        "treaty_version",
        "border_agreement",
    }
)
_DECISION_KINDS: Final[frozenset[str]] = frozenset(
    {
        "collective_decision",
        "implementation",
        "proposal",
        "position",
        "amendment",
    }
)
_STRUCTURAL_KINDS: Final[frozenset[str]] = frozenset(
    {"role_reference", "resource_reference", "procedure_reference"}
)
_KIND_FAMILY: Final[dict[str, InstitutionStoredFamily]] = {
    "candidate": "organizations",
    "membership": "membership",
    "role": "roles",
    "resource": "resources",
    "procedure": "procedures",
    "decision": "decisions",
    "lineage": "lineage",
    "dispute_rule": "disputes_rules",
    "agreement": "agreements",
}


class InstitutionPublicationError(ValueError):
    """Fail-closed institution publication contract violation."""

    @property
    def reason_code(self) -> str:
        if not self.args:
            return "observer_institutions_invalid"
        return str(self.args[0])


def _fail(code: str) -> NoReturn:
    raise InstitutionPublicationError(code)


def _token(name: str, value: object) -> str:
    if not isinstance(value, str) or _TOKEN_RE.fullmatch(value) is None:
        _fail(f"{name}_invalid")
    return value


def _optional_token(name: str, value: object) -> str | None:
    if value is None:
        return None
    return _token(name, value)


def _digest(name: str, value: object) -> str:
    if not isinstance(value, str) or _DIGEST_RE.fullmatch(value) is None:
        _fail(f"{name}_invalid")
    return value


def _int(name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        _fail(f"{name}_invalid")
    if value < 0 or value > _MAX_SAFE_JSON_INT:
        _fail(f"{name}_invalid")
    return value


def _stored_family(value: object) -> InstitutionStoredFamily:
    if not isinstance(value, str) or value not in _STORED_FAMILIES:
        _fail("observer_institutions_family_invalid")
    return value


def stored_families() -> tuple[InstitutionStoredFamily, ...]:
    """Return the closed stored family order."""

    return _STORED_FAMILIES


@dataclass(frozen=True, slots=True)
class InstitutionOccurrence:
    """An internal exact committed witness; never rendered in list rows."""

    event_id: str
    tick: int
    sequence: int

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "event_id", _token("occurrence_event_id", self.event_id)
        )
        object.__setattr__(self, "tick", _int("occurrence_tick", self.tick))
        object.__setattr__(
            self, "sequence", _int("occurrence_sequence", self.sequence)
        )


@dataclass(frozen=True, slots=True)
class InstitutionCandidateData:
    status: str
    evidence_span_start: int
    evidence_span_end: int

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "status", _token("candidate_status", self.status)
        )
        start = _int("candidate_span_start", self.evidence_span_start)
        end = _int("candidate_span_end", self.evidence_span_end)
        if end < start:
            _fail("observer_institutions_reversed_span")
        object.__setattr__(self, "evidence_span_start", start)
        object.__setattr__(self, "evidence_span_end", end)


@dataclass(frozen=True, slots=True)
class InstitutionMembershipData:
    member_token: str
    status: str
    basis: str
    temporal_scope: str
    support_count: int
    contest_count: int
    expiry_tick: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "member_token", _token("membership_member", self.member_token)
        )
        object.__setattr__(
            self, "status", _token("membership_status", self.status)
        )
        object.__setattr__(self, "basis", _token("membership_basis", self.basis))
        object.__setattr__(
            self,
            "temporal_scope",
            _token("membership_temporal_scope", self.temporal_scope),
        )
        object.__setattr__(
            self,
            "support_count",
            _int("membership_support_count", self.support_count),
        )
        object.__setattr__(
            self,
            "contest_count",
            _int("membership_contest_count", self.contest_count),
        )
        if self.expiry_tick is not None:
            object.__setattr__(
                self, "expiry_tick", _int("membership_expiry", self.expiry_tick)
            )


@dataclass(frozen=True, slots=True)
class InstitutionRoleData:
    role_ref: str
    record_kind: str
    status: str
    owner_token: str | None = None
    occupant_token: str | None = None
    predecessor_ref: str | None = None
    occupant_ref: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "role_ref", _token("role_reference", self.role_ref)
        )
        if type(self.record_kind) is not str or self.record_kind not in _ROLE_KINDS:
            _fail("observer_institutions_role_kind")
        object.__setattr__(self, "status", _token("role_status", self.status))
        object.__setattr__(
            self, "owner_token", _optional_token("role_owner", self.owner_token)
        )
        object.__setattr__(
            self,
            "occupant_token",
            _optional_token("role_occupant", self.occupant_token),
        )
        object.__setattr__(
            self,
            "predecessor_ref",
            _optional_token("role_predecessor", self.predecessor_ref),
        )
        object.__setattr__(
            self,
            "occupant_ref",
            _optional_token("role_occupant_ref", self.occupant_ref),
        )


@dataclass(frozen=True, slots=True)
class InstitutionReferencedRecordData:
    reference: str
    reference_kind: str
    status: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "reference", _token("referenced_record", self.reference)
        )
        if (
            type(self.reference_kind) is not str
            or self.reference_kind not in _STRUCTURAL_KINDS
        ):
            _fail("observer_institutions_reference_kind")
        object.__setattr__(
            self,
            "status",
            _optional_token("referenced_record_status", self.status),
        )


@dataclass(frozen=True, slots=True)
class InstitutionProcedureData:
    reference: str
    status: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "reference", _token("procedure_reference", self.reference)
        )
        object.__setattr__(
            self,
            "status",
            _optional_token("procedure_status", self.status),
        )


@dataclass(frozen=True, slots=True)
class InstitutionDecisionData:
    decision_kind: str
    status: str
    support_count: int
    contest_count: int
    parent_ref: str | None = None

    def __post_init__(self) -> None:
        if (
            type(self.decision_kind) is not str
            or self.decision_kind not in _DECISION_KINDS
        ):
            _fail("observer_institutions_decision_kind")
        object.__setattr__(
            self, "status", _token("decision_status", self.status)
        )
        object.__setattr__(
            self,
            "support_count",
            _int("decision_support_count", self.support_count),
        )
        object.__setattr__(
            self,
            "contest_count",
            _int("decision_contest_count", self.contest_count),
        )
        object.__setattr__(
            self,
            "parent_ref",
            _optional_token("decision_parent", self.parent_ref),
        )


@dataclass(frozen=True, slots=True)
class InstitutionLineageData:
    transition_id: str
    transition_kind: str
    provenance: str
    predecessor_ids: tuple[str, ...]
    successor_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "transition_id",
            _token("lineage_transition_id", self.transition_id),
        )
        if (
            type(self.transition_kind) is not str
            or self.transition_kind not in _LINEAGE_KINDS
        ):
            _fail("observer_institutions_lineage_kind")
        if self.provenance not in {"native", "analytical", "declaration"}:
            _fail("observer_institutions_lineage_provenance")
        predecessors = tuple(
            _token("lineage_predecessor", item) for item in self.predecessor_ids
        )
        successors = tuple(
            _token("lineage_successor", item) for item in self.successor_ids
        )
        if len(predecessors) > INSTITUTIONS_MAX_ENDPOINTS:
            _fail("observer_institutions_lineage_endpoints")
        if len(successors) > INSTITUTIONS_MAX_ENDPOINTS:
            _fail("observer_institutions_lineage_endpoints")
        if self.transition_kind == "split":
            if len(predecessors) != 1 or len(successors) < 2:
                _fail("observer_institutions_lineage_arity")
        elif self.transition_kind == "merge":
            if len(predecessors) < 2 or len(successors) != 1:
                _fail("observer_institutions_lineage_arity")
        elif self.transition_kind == "dissolve":
            if len(predecessors) < 1:
                _fail("observer_institutions_lineage_arity")
        elif self.transition_kind == "create_successor":
            if len(predecessors) < 1 or len(successors) < 1:
                _fail("observer_institutions_lineage_arity")
        elif self.transition_kind == "absorb":
            if len(predecessors) < 2 or len(successors) < 1:
                _fail("observer_institutions_lineage_arity")
        object.__setattr__(self, "predecessor_ids", predecessors)
        object.__setattr__(self, "successor_ids", successors)


@dataclass(frozen=True, slots=True)
class InstitutionRuleData:
    record_kind: str
    status: str
    currentness: str
    owner_token: str | None = None
    parent_ref: str | None = None
    authority_ref: str | None = None

    def __post_init__(self) -> None:
        if (
            type(self.record_kind) is not str
            or self.record_kind not in _RECORD_KINDS
        ):
            _fail("observer_institutions_rule_kind")
        object.__setattr__(
            self, "status", _token("rule_status", self.status)
        )
        if (
            type(self.currentness) is not str
            or self.currentness not in _CURRENTNESS
        ):
            _fail("observer_institutions_currentness")
        object.__setattr__(
            self, "owner_token", _optional_token("rule_owner", self.owner_token)
        )
        object.__setattr__(
            self, "parent_ref", _optional_token("rule_parent", self.parent_ref)
        )
        object.__setattr__(
            self,
            "authority_ref",
            _optional_token("rule_authority", self.authority_ref),
        )


@dataclass(frozen=True, slots=True)
class InstitutionAgreementData:
    instrument_kind: str
    status: str
    parent_ref: str | None = None

    def __post_init__(self) -> None:
        if (
            type(self.instrument_kind) is not str
            or self.instrument_kind not in _INSTRUMENT_KINDS
        ):
            _fail("observer_institutions_agreement_kind")
        object.__setattr__(
            self, "status", _token("agreement_status", self.status)
        )
        object.__setattr__(
            self,
            "parent_ref",
            _optional_token("agreement_parent", self.parent_ref),
        )


InstitutionRowData = (
    InstitutionCandidateData
    | InstitutionMembershipData
    | InstitutionRoleData
    | InstitutionReferencedRecordData
    | InstitutionProcedureData
    | InstitutionDecisionData
    | InstitutionLineageData
    | InstitutionRuleData
    | InstitutionAgreementData
)

_EXPECTED_DATA: Final[dict[str, type[object]]] = {
    "candidate": InstitutionCandidateData,
    "membership": InstitutionMembershipData,
    "role": InstitutionRoleData,
    "resource": InstitutionReferencedRecordData,
    "procedure": InstitutionProcedureData,
    "decision": InstitutionDecisionData,
    "lineage": InstitutionLineageData,
    "dispute_rule": InstitutionRuleData,
    "agreement": InstitutionAgreementData,
}


@dataclass(frozen=True, slots=True)
class InstitutionSource:
    """One native publication consumed by the projection."""

    source: str
    publication_id: str
    digest: str

    def __post_init__(self) -> None:
        if type(self.source) is not str or self.source not in _SOURCES:
            _fail("observer_institutions_source_invalid")
        object.__setattr__(
            self,
            "publication_id",
            _token("source_publication_id", self.publication_id),
        )
        object.__setattr__(
            self, "digest", _digest("source_digest", self.digest)
        )


@dataclass(frozen=True, slots=True)
class InstitutionCoverage:
    family: InstitutionStoredFamily
    availability: InstitutionAvailability
    reason: InstitutionReason | None = None
    omission_count: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "family", _stored_family(self.family))
        if (
            type(self.availability) is not str
            or self.availability not in _AVAILABILITY
        ):
            _fail("observer_institutions_coverage_availability")
        if self.reason is not None:
            if type(self.reason) is not str or self.reason not in _REASONS:
                _fail("observer_institutions_coverage_reason")
            if self.availability == "complete":
                _fail("observer_institutions_coverage_reason")
        if self.availability == "unavailable" and self.reason is None:
            _fail("observer_institutions_coverage_reason")
        object.__setattr__(
            self,
            "omission_count",
            _int("coverage_omission_count", self.omission_count),
        )


@dataclass(frozen=True, slots=True)
class InstitutionRow:
    """One qualified evidence row for a single candidate scope."""

    row_id: str
    organization_id: str
    kind: str
    evidence_class: InstitutionEvidenceClass
    source: str
    first_tick: int
    last_tick: int
    recorded_boundary: int
    data: InstitutionRowData
    occurrence: InstitutionOccurrence | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "row_id", _token("row_id", self.row_id))
        object.__setattr__(
            self,
            "organization_id",
            _token("row_organization_id", self.organization_id),
        )
        expected = _EXPECTED_DATA.get(self.kind)
        if expected is None:
            _fail("observer_institutions_row_kind")
        if type(self.data) is not expected:
            _fail("observer_institutions_row_data")
        if (
            type(self.evidence_class) is not str
            or self.evidence_class not in _EVIDENCE_CLASSES
        ):
            _fail("observer_institutions_row_evidence_class")
        if type(self.source) is not str or self.source not in _SOURCES:
            _fail("observer_institutions_row_source")
        first = _int("row_first_tick", self.first_tick)
        last = _int("row_last_tick", self.last_tick)
        if last < first:
            _fail("observer_institutions_reversed_span")
        boundary = _int("row_recorded_boundary", self.recorded_boundary)
        if last > boundary:
            _fail("observer_institutions_future_evidence")
        object.__setattr__(self, "first_tick", first)
        object.__setattr__(self, "last_tick", last)
        object.__setattr__(self, "recorded_boundary", boundary)
        if self.occurrence is not None:
            if type(self.occurrence) is not InstitutionOccurrence:
                _fail("observer_institutions_occurrence")
            if self.kind != "dispute_rule":
                _fail("observer_institutions_occurrence_kind")
            if self.occurrence.tick >= boundary:
                _fail("observer_institutions_future_occurrence")

    @property
    def family(self) -> InstitutionStoredFamily:
        return _KIND_FAMILY[self.kind]


def institution_row_family(kind: str) -> InstitutionStoredFamily:
    """Return the stored family for one closed row kind."""

    family = _KIND_FAMILY.get(kind)
    if family is None:
        _fail("observer_institutions_row_kind")
    return family


@dataclass(frozen=True, slots=True)
class InstitutionsPublication:
    """Immutable retained evidence for one exact finalized boundary."""

    run_id: str
    boundary: int
    predecessor_publication_hash: str | None
    sources: tuple[InstitutionSource, ...]
    coverage: tuple[InstitutionCoverage, ...]
    rows: tuple[InstitutionRow, ...]
    schema_version: str = INSTITUTIONS_PUBLICATION_SCHEMA
    client_revision: str = ""

    def __post_init__(self) -> None:
        if self.schema_version != INSTITUTIONS_PUBLICATION_SCHEMA:
            _fail("observer_institutions_schema")
        object.__setattr__(
            self, "run_id", _token("publication_run_id", self.run_id)
        )
        object.__setattr__(
            self, "boundary", _int("publication_boundary", self.boundary)
        )
        if self.predecessor_publication_hash is not None:
            object.__setattr__(
                self,
                "predecessor_publication_hash",
                _digest(
                    "publication_predecessor", self.predecessor_publication_hash
                ),
            )
        sources = tuple(self.sources)
        if len(sources) > _MAX_SOURCES:
            _fail("observer_institutions_sources")
        source_keys = [(item.source, item.publication_id) for item in sources]
        if len(set(source_keys)) != len(source_keys):
            _fail("observer_institutions_source_duplicate")
        object.__setattr__(
            self,
            "sources",
            tuple(sorted(sources, key=lambda item: (item.source, item.publication_id))),
        )
        coverage = tuple(self.coverage)
        by_family = {item.family: item for item in coverage}
        if len(by_family) != len(coverage):
            _fail("observer_institutions_coverage_duplicate")
        if set(by_family) != set(_STORED_FAMILIES):
            _fail("observer_institutions_coverage_incomplete")
        object.__setattr__(
            self,
            "coverage",
            tuple(by_family[family] for family in _STORED_FAMILIES),
        )
        rows = tuple(self.rows)
        if len(rows) > INSTITUTIONS_MAX_ROWS:
            _fail("observer_institutions_rows")
        row_ids = [row.row_id for row in rows]
        if len(set(row_ids)) != len(row_ids):
            _fail("observer_institutions_duplicate_row")
        candidates = {
            row.row_id for row in rows if row.kind == "candidate"
        }
        for row in rows:
            if row.recorded_boundary > self.boundary:
                _fail("observer_institutions_future_evidence")
            if row.kind == "candidate":
                if row.row_id != row.organization_id:
                    _fail("observer_institutions_candidate_scope")
            elif row.organization_id not in candidates:
                _fail("observer_institutions_dangling_organization")
        object.__setattr__(self, "rows", rows)
        revision = institution_client_revision(self)
        if self.client_revision and self.client_revision != revision:
            _fail("observer_institutions_client_revision")
        object.__setattr__(self, "client_revision", revision)


@dataclass(frozen=True, slots=True)
class InstitutionBoundary:
    """One discoverable indexed publication."""

    run_id: str
    boundary: int
    publication_revision: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", _token("boundary_run_id", self.run_id))
        object.__setattr__(
            self, "boundary", _int("boundary_tick", self.boundary)
        )
        object.__setattr__(
            self,
            "publication_revision",
            _digest("boundary_revision", self.publication_revision),
        )


def _public_row_payload(row: InstitutionRow) -> dict[str, object]:
    return {
        "id": row.row_id,
        "organization_id": row.organization_id,
        "kind": row.kind,
        "evidence_class": row.evidence_class,
        "source": row.source,
        "first_tick": row.first_tick,
        "last_tick": row.last_tick,
        "recorded_boundary": row.recorded_boundary,
        "data": _data_payload(row.data),
    }


def _data_payload(data: InstitutionRowData) -> dict[str, object]:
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


def institution_client_revision(publication: InstitutionsPublication) -> str:
    """Hash the public, occurrence-free list projection."""

    payload = {
        "domain": INSTITUTIONS_CLIENT_REVISION_DOMAIN,
        "schema_version": publication.schema_version,
        "run_id": publication.run_id,
        "boundary": publication.boundary,
        "coverage": [
            {
                "family": item.family,
                "availability": item.availability,
                "reason": item.reason,
            }
            for item in publication.coverage
        ],
        "rows": [_public_row_payload(row) for row in publication.rows],
    }
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@runtime_checkable
class InstitutionReadPort(Protocol):
    def list_boundaries(self, run_id: str) -> tuple[InstitutionBoundary, ...]: ...

    def read(
        self, run_id: str, boundary: int
    ) -> InstitutionsPublication | None: ...


@runtime_checkable
class InstitutionWritePort(Protocol):
    def publish(self, publication: InstitutionsPublication) -> None: ...
