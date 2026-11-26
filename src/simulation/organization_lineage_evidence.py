"""Narrow finalized-boundary facts for organization-lineage capture.

Inspect-only DTOs. Simulation projects owner concepts, native lineage edges,
attributed lifecycle declarations, four claim families, and typed physical
facts. Analysis never imports this module into world authority; experiments
alone convert facts into calculator inputs.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Literal, NoReturn

from agents.cognition.organization_lineage_communication import (
    ORGANIZATION_LIFECYCLE_FRAME_SUBJECT,
    OrganizationLifecycleDeclaration,
    organization_lifecycle_relation,
    parse_organization_lifecycle_relation,
)
from simulation.lifecycle import TickResult
from simulation.registrations import AgentRegistration
from world.communications import CommunicationRelation
from world.events import Talked, Told, WorldEvent
from world.identifiers import require_exact_nonneg_int, require_stable_id

__all__ = [
    "MAX_ORGANIZATION_LINEAGE_BOUNDARY_BYTES",
    "MAX_ORGANIZATION_LINEAGE_BOUNDARY_ROWS",
    "OrganizationLineageBoundary",
    "OrganizationLineageClaimRow",
    "OrganizationLineageConceptRow",
    "OrganizationLineageCoverageRow",
    "OrganizationLineageDeclarationReceipt",
    "OrganizationLineageEvidenceError",
    "OrganizationLineageNativeEdge",
    "OrganizationLineagePhysicalFact",
    "OrganizationLineageReceiptBatch",
    "canonical_organization_lineage_boundary_bytes",
    "count_organization_lineage_boundary_rows",
    "finalize_organization_lineage_boundary",
    "organization_lineage_concept_key",
    "project_organization_lineage_declarations",
    "project_organization_lineage_owner",
    "project_organization_lineage_physical_facts",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "simulation.organization_lineage_evidence"
)

MAX_ORGANIZATION_LINEAGE_BOUNDARY_ROWS: Final[int] = 4_096
MAX_ORGANIZATION_LINEAGE_BOUNDARY_BYTES: Final[int] = 1_048_576

_CONCEPT_NAMESPACE: Final[str] = "palimpsest.organization.lineage.concept.v1"
_CLAIM_REF_NAMESPACE: Final[str] = "palimpsest.organization.lineage.claim-ref.v1"
_ATOM_NAMESPACE: Final[str] = "palimpsest.organization.lineage.atom.v1"
_ENDPOINT_NAMESPACE: Final[str] = "palimpsest.organization.lineage.endpoint.v1"
_PHYSICAL_NAMESPACE: Final[str] = "palimpsest.organization.lineage.physical.v1"

_ERROR_CODES: Final[frozenset[str]] = frozenset(
    {
        "organization_lineage_evidence_invalid_input",
        "organization_lineage_evidence_invalid_token",
        "organization_lineage_evidence_invalid_integer",
        "organization_lineage_evidence_run_mismatch",
        "organization_lineage_evidence_tick_mismatch",
        "organization_lineage_evidence_revision_mismatch",
        "organization_lineage_evidence_corrupt_batch",
        "organization_lineage_evidence_duplicate_key",
        "organization_lineage_evidence_order",
        "organization_lineage_evidence_future_evidence",
        "organization_lineage_evidence_budget_overflow",
        "organization_lineage_evidence_owner_invalid",
    }
)

CoverageStatus = Literal[
    "captured",
    "owner_missing",
    "owner_terminal",
    "owner_ledger_unavailable",
]
LifecycleMarker = Literal["dissolved", "retired", "other"]
ClaimLane = Literal["record", "resource", "role", "membership"]
DeliveryKind = Literal["direct_delivery", "forwarded_testimony"]
PhysicalFactKind = Literal[
    "artifact_holder",
    "artifact_repository",
    "repository_member",
]


class OrganizationLineageEvidenceError(ValueError):
    """Fail-closed boundary projection error with a stable reason code."""

    @property
    def reason_code(self) -> str:
        if not self.args:
            return "organization_lineage_evidence_invalid_input"
        return str(self.args[0])


def _fail(code: str) -> NoReturn:
    if code not in _ERROR_CODES:
        raise OrganizationLineageEvidenceError(
            "organization_lineage_evidence_invalid_input"
        )
    raise OrganizationLineageEvidenceError(code)


def _digest(namespace: str, parts: Sequence[object]) -> str:
    payload = json.dumps(
        [namespace, *parts],
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def organization_lineage_concept_key(
    *, run_id: str, owner_agent_id: str, organization_id: str
) -> str:
    """Return the opaque run/owner-qualified concept token."""

    return _digest(
        _CONCEPT_NAMESPACE,
        (
            require_stable_id("run_id", run_id),
            require_stable_id("owner_agent_id", owner_agent_id),
            require_stable_id("organization_id", organization_id),
        ),
    )


def _opaque_ref(*, run_id: str, owner_agent_id: str, ref: str) -> str:
    return _digest(
        _CLAIM_REF_NAMESPACE,
        (run_id, owner_agent_id, ref),
    )


def _lifecycle_marker(status: object) -> LifecycleMarker:
    token = getattr(status, "value", status)
    if token == "dissolved":
        return "dissolved"
    if token == "retired":
        return "retired"
    return "other"


def _enum_token(value: object) -> str:
    token = getattr(value, "value", value)
    if type(token) is not str or not token:
        _fail("organization_lineage_evidence_invalid_token")
    return token


@dataclass(frozen=True, slots=True)
class OrganizationLineageCoverageRow:
    """One owner's ledger coverage at a finalized boundary."""

    owner_agent_id: str
    status: CoverageStatus

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "owner_agent_id",
            require_stable_id("owner_agent_id", self.owner_agent_id),
        )
        if self.status not in {
            "captured",
            "owner_missing",
            "owner_terminal",
            "owner_ledger_unavailable",
        }:
            _fail("organization_lineage_evidence_invalid_token")


@dataclass(frozen=True, slots=True)
class OrganizationLineageConceptRow:
    """One owner-scoped concept sampled at a finalized boundary."""

    run_id: str
    owner_agent_id: str
    organization_id: str
    concept_key: str
    creation_tick: int
    lifecycle_marker: LifecycleMarker
    observed_boundary: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", require_stable_id("run_id", self.run_id))
        object.__setattr__(
            self,
            "owner_agent_id",
            require_stable_id("owner_agent_id", self.owner_agent_id),
        )
        object.__setattr__(
            self,
            "organization_id",
            require_stable_id("organization_id", self.organization_id),
        )
        object.__setattr__(
            self, "concept_key", require_stable_id("concept_key", self.concept_key)
        )
        object.__setattr__(
            self,
            "creation_tick",
            require_exact_nonneg_int("creation_tick", self.creation_tick),
        )
        if self.lifecycle_marker not in {"dissolved", "retired", "other"}:
            _fail("organization_lineage_evidence_invalid_token")
        object.__setattr__(
            self,
            "observed_boundary",
            require_exact_nonneg_int("observed_boundary", self.observed_boundary),
        )
        if self.creation_tick > self.observed_boundary:
            _fail("organization_lineage_evidence_future_evidence")


@dataclass(frozen=True, slots=True)
class OrganizationLineageNativeEdge:
    """One native owner-ledger lineage edge sampled at a boundary."""

    run_id: str
    owner_agent_id: str
    lineage_id: str
    kind: str
    source_tick: int
    from_ids: tuple[str, ...]
    to_ids: tuple[str, ...]
    observed_boundary: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", require_stable_id("run_id", self.run_id))
        object.__setattr__(
            self,
            "owner_agent_id",
            require_stable_id("owner_agent_id", self.owner_agent_id),
        )
        object.__setattr__(
            self, "lineage_id", require_stable_id("lineage_id", self.lineage_id)
        )
        object.__setattr__(self, "kind", require_stable_id("kind", self.kind))
        object.__setattr__(
            self,
            "source_tick",
            require_exact_nonneg_int("source_tick", self.source_tick),
        )
        object.__setattr__(
            self,
            "from_ids",
            tuple(require_stable_id("from_id", item) for item in self.from_ids),
        )
        object.__setattr__(
            self,
            "to_ids",
            tuple(require_stable_id("to_id", item) for item in self.to_ids),
        )
        object.__setattr__(
            self,
            "observed_boundary",
            require_exact_nonneg_int("observed_boundary", self.observed_boundary),
        )
        if self.source_tick > self.observed_boundary:
            _fail("organization_lineage_evidence_future_evidence")


@dataclass(frozen=True, slots=True)
class OrganizationLineageClaimRow:
    """One opaque claim-family row for records/resources/roles/membership."""

    run_id: str
    owner_agent_id: str
    organization_id: str
    concept_key: str
    lane: ClaimLane
    reference: str
    status_token: str
    first_tick: int
    last_tick: int
    evidence_ref_digests: tuple[str, ...]
    independently_evidenced: bool | None
    expires_tick: int | None
    observed_boundary: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", require_stable_id("run_id", self.run_id))
        object.__setattr__(
            self,
            "owner_agent_id",
            require_stable_id("owner_agent_id", self.owner_agent_id),
        )
        object.__setattr__(
            self,
            "organization_id",
            require_stable_id("organization_id", self.organization_id),
        )
        object.__setattr__(
            self, "concept_key", require_stable_id("concept_key", self.concept_key)
        )
        if self.lane not in {"record", "resource", "role", "membership"}:
            _fail("organization_lineage_evidence_invalid_token")
        object.__setattr__(
            self, "reference", require_stable_id("reference", self.reference)
        )
        object.__setattr__(
            self, "status_token", require_stable_id("status_token", self.status_token)
        )
        object.__setattr__(
            self, "first_tick", require_exact_nonneg_int("first_tick", self.first_tick)
        )
        object.__setattr__(
            self, "last_tick", require_exact_nonneg_int("last_tick", self.last_tick)
        )
        if self.last_tick < self.first_tick:
            _fail("organization_lineage_evidence_invalid_integer")
        object.__setattr__(
            self,
            "evidence_ref_digests",
            tuple(
                require_stable_id("evidence_ref_digest", item)
                for item in self.evidence_ref_digests
            ),
        )
        if self.independently_evidenced is not None and type(
            self.independently_evidenced
        ) is not bool:
            _fail("organization_lineage_evidence_invalid_input")
        if self.expires_tick is not None:
            object.__setattr__(
                self,
                "expires_tick",
                require_exact_nonneg_int("expires_tick", self.expires_tick),
            )
        object.__setattr__(
            self,
            "observed_boundary",
            require_exact_nonneg_int("observed_boundary", self.observed_boundary),
        )
        if self.last_tick > self.observed_boundary:
            _fail("organization_lineage_evidence_future_evidence")


@dataclass(frozen=True, slots=True)
class OrganizationLineageDeclarationReceipt:
    """One attributed lifecycle declaration from a committed Talk/Tell."""

    run_id: str
    occurrence_tick: int
    revision: int
    event_id: str
    carrier: DeliveryKind
    speaker_agent_id: str
    recipient_agent_id: str
    communication_id: str
    root_communication_id: str
    atom_digest: str
    kind: str
    predecessor_tokens: tuple[str, ...]
    successor_tokens: tuple[str, ...]
    effective_tick: int | None
    observed_boundary: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", require_stable_id("run_id", self.run_id))
        object.__setattr__(
            self,
            "occurrence_tick",
            require_exact_nonneg_int("occurrence_tick", self.occurrence_tick),
        )
        object.__setattr__(
            self, "revision", require_exact_nonneg_int("revision", self.revision)
        )
        object.__setattr__(
            self, "event_id", require_stable_id("event_id", self.event_id)
        )
        if self.carrier not in {"direct_delivery", "forwarded_testimony"}:
            _fail("organization_lineage_evidence_invalid_token")
        object.__setattr__(
            self,
            "speaker_agent_id",
            require_stable_id("speaker_agent_id", self.speaker_agent_id),
        )
        object.__setattr__(
            self,
            "recipient_agent_id",
            require_stable_id("recipient_agent_id", self.recipient_agent_id),
        )
        object.__setattr__(
            self,
            "communication_id",
            require_stable_id("communication_id", self.communication_id),
        )
        object.__setattr__(
            self,
            "root_communication_id",
            require_stable_id("root_communication_id", self.root_communication_id),
        )
        object.__setattr__(
            self, "atom_digest", require_stable_id("atom_digest", self.atom_digest)
        )
        object.__setattr__(self, "kind", require_stable_id("kind", self.kind))
        object.__setattr__(
            self,
            "predecessor_tokens",
            tuple(
                require_stable_id("predecessor_token", item)
                for item in self.predecessor_tokens
            ),
        )
        object.__setattr__(
            self,
            "successor_tokens",
            tuple(
                require_stable_id("successor_token", item)
                for item in self.successor_tokens
            ),
        )
        if self.effective_tick is not None:
            object.__setattr__(
                self,
                "effective_tick",
                require_exact_nonneg_int("effective_tick", self.effective_tick),
            )
        object.__setattr__(
            self,
            "observed_boundary",
            require_exact_nonneg_int("observed_boundary", self.observed_boundary),
        )
        if self.observed_boundary != self.occurrence_tick + 1:
            _fail("organization_lineage_evidence_tick_mismatch")
        if (
            self.carrier == "direct_delivery"
            and self.effective_tick is not None
            and self.effective_tick > self.occurrence_tick
        ):
            _fail("organization_lineage_evidence_future_evidence")


@dataclass(frozen=True, slots=True)
class OrganizationLineagePhysicalFact:
    """One typed objective artifact/repository association."""

    run_id: str
    observed_boundary: int
    fact_kind: PhysicalFactKind
    anchor_id: str
    physical_ref: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", require_stable_id("run_id", self.run_id))
        object.__setattr__(
            self,
            "observed_boundary",
            require_exact_nonneg_int("observed_boundary", self.observed_boundary),
        )
        if self.fact_kind not in {
            "artifact_holder",
            "artifact_repository",
            "repository_member",
        }:
            _fail("organization_lineage_evidence_invalid_token")
        object.__setattr__(
            self, "anchor_id", require_stable_id("anchor_id", self.anchor_id)
        )
        object.__setattr__(
            self, "physical_ref", require_stable_id("physical_ref", self.physical_ref)
        )


@dataclass(frozen=True, slots=True)
class OrganizationLineageReceiptBatch:
    """Projected lifecycle declarations for one committed tick batch."""

    run_id: str
    occurrence_tick: int
    revision: int
    receipts: tuple[OrganizationLineageDeclarationReceipt, ...]
    malformed_atom_count: int
    multi_atom_rejected_count: int
    ambiguous_actor_count: int
    ignored_unrelated_count: int
    future_effective_rejected_count: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", require_stable_id("run_id", self.run_id))
        object.__setattr__(
            self,
            "occurrence_tick",
            require_exact_nonneg_int("occurrence_tick", self.occurrence_tick),
        )
        object.__setattr__(
            self, "revision", require_exact_nonneg_int("revision", self.revision)
        )
        for name in (
            "malformed_atom_count",
            "multi_atom_rejected_count",
            "ambiguous_actor_count",
            "ignored_unrelated_count",
            "future_effective_rejected_count",
        ):
            object.__setattr__(
                self,
                name,
                require_exact_nonneg_int(name, getattr(self, name)),
            )


@dataclass(frozen=True, slots=True)
class OrganizationLineageBoundary:
    """Finalized inspect-only boundary facts for organization-lineage capture."""

    run_id: str
    config_fingerprint: str
    boundary_tick: int
    revision: int
    coverage: tuple[OrganizationLineageCoverageRow, ...]
    concepts: tuple[OrganizationLineageConceptRow, ...]
    native_edges: tuple[OrganizationLineageNativeEdge, ...]
    claims: tuple[OrganizationLineageClaimRow, ...]
    declarations: tuple[OrganizationLineageDeclarationReceipt, ...]
    physical_facts: tuple[OrganizationLineagePhysicalFact, ...]
    batch: OrganizationLineageReceiptBatch | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", require_stable_id("run_id", self.run_id))
        object.__setattr__(
            self,
            "config_fingerprint",
            require_stable_id("config_fingerprint", self.config_fingerprint),
        )
        object.__setattr__(
            self,
            "boundary_tick",
            require_exact_nonneg_int("boundary_tick", self.boundary_tick),
        )
        object.__setattr__(
            self, "revision", require_exact_nonneg_int("revision", self.revision)
        )
        coverage_ids = [row.owner_agent_id for row in self.coverage]
        if len(set(coverage_ids)) != len(coverage_ids):
            _fail("organization_lineage_evidence_duplicate_key")
        concept_keys = [
            (row.owner_agent_id, row.organization_id) for row in self.concepts
        ]
        if len(set(concept_keys)) != len(concept_keys):
            _fail("organization_lineage_evidence_duplicate_key")
        for concept_row in self.concepts:
            if concept_row.run_id != self.run_id:
                _fail("organization_lineage_evidence_run_mismatch")
            if concept_row.observed_boundary != self.boundary_tick:
                _fail("organization_lineage_evidence_tick_mismatch")
        for edge_row in self.native_edges:
            if edge_row.run_id != self.run_id:
                _fail("organization_lineage_evidence_run_mismatch")
            if edge_row.observed_boundary != self.boundary_tick:
                _fail("organization_lineage_evidence_tick_mismatch")
        for claim_row in self.claims:
            if claim_row.run_id != self.run_id:
                _fail("organization_lineage_evidence_run_mismatch")
            if claim_row.observed_boundary != self.boundary_tick:
                _fail("organization_lineage_evidence_tick_mismatch")
        for declaration_row in self.declarations:
            if declaration_row.run_id != self.run_id:
                _fail("organization_lineage_evidence_run_mismatch")
            if declaration_row.observed_boundary != self.boundary_tick:
                _fail("organization_lineage_evidence_tick_mismatch")
        for physical_row in self.physical_facts:
            if physical_row.run_id != self.run_id:
                _fail("organization_lineage_evidence_run_mismatch")
            if physical_row.observed_boundary != self.boundary_tick:
                _fail("organization_lineage_evidence_tick_mismatch")
        if self.batch is not None:
            if type(self.batch) is not OrganizationLineageReceiptBatch:
                _fail("organization_lineage_evidence_invalid_input")
            if self.batch.run_id != self.run_id:
                _fail("organization_lineage_evidence_run_mismatch")
            if self.boundary_tick == 0:
                _fail("organization_lineage_evidence_invalid_input")
            if self.batch.occurrence_tick + 1 != self.boundary_tick:
                _fail("organization_lineage_evidence_tick_mismatch")
            if self.batch.revision != self.revision:
                _fail("organization_lineage_evidence_revision_mismatch")


def count_organization_lineage_boundary_rows(
    boundary: OrganizationLineageBoundary,
) -> int:
    """Count projected rows that charge the boundary budget."""

    return (
        len(boundary.coverage)
        + len(boundary.concepts)
        + len(boundary.native_edges)
        + len(boundary.claims)
        + len(boundary.declarations)
        + len(boundary.physical_facts)
    )


def canonical_organization_lineage_boundary_bytes(
    boundary: OrganizationLineageBoundary,
) -> bytes:
    """Return canonical UTF-8 JSON bytes for budget enforcement."""

    if type(boundary) is not OrganizationLineageBoundary:
        _fail("organization_lineage_evidence_invalid_input")

    def _claim(row: OrganizationLineageClaimRow) -> Mapping[str, object]:
        return {
            "concept_key": row.concept_key,
            "evidence_ref_digests": list(row.evidence_ref_digests),
            "expires_tick": row.expires_tick,
            "first_tick": row.first_tick,
            "independently_evidenced": row.independently_evidenced,
            "lane": row.lane,
            "last_tick": row.last_tick,
            "organization_id": row.organization_id,
            "owner_agent_id": row.owner_agent_id,
            "reference": row.reference,
            "run_id": row.run_id,
            "status_token": row.status_token,
            "observed_boundary": row.observed_boundary,
        }

    def _declaration(
        row: OrganizationLineageDeclarationReceipt,
    ) -> Mapping[str, object]:
        return {
            "atom_digest": row.atom_digest,
            "carrier": row.carrier,
            "communication_id": row.communication_id,
            "effective_tick": row.effective_tick,
            "event_id": row.event_id,
            "kind": row.kind,
            "occurrence_tick": row.occurrence_tick,
            "observed_boundary": row.observed_boundary,
            "predecessor_tokens": list(row.predecessor_tokens),
            "recipient_agent_id": row.recipient_agent_id,
            "revision": row.revision,
            "root_communication_id": row.root_communication_id,
            "run_id": row.run_id,
            "speaker_agent_id": row.speaker_agent_id,
            "successor_tokens": list(row.successor_tokens),
        }

    payload = {
        "batch": None
        if boundary.batch is None
        else {
            "ambiguous_actor_count": boundary.batch.ambiguous_actor_count,
            "future_effective_rejected_count": (
                boundary.batch.future_effective_rejected_count
            ),
            "ignored_unrelated_count": boundary.batch.ignored_unrelated_count,
            "malformed_atom_count": boundary.batch.malformed_atom_count,
            "multi_atom_rejected_count": boundary.batch.multi_atom_rejected_count,
            "occurrence_tick": boundary.batch.occurrence_tick,
            "receipts": [_declaration(row) for row in boundary.batch.receipts],
            "revision": boundary.batch.revision,
            "run_id": boundary.batch.run_id,
        },
        "boundary_tick": boundary.boundary_tick,
        "claims": [_claim(row) for row in boundary.claims],
        "concepts": [
            {
                "concept_key": row.concept_key,
                "creation_tick": row.creation_tick,
                "lifecycle_marker": row.lifecycle_marker,
                "observed_boundary": row.observed_boundary,
                "organization_id": row.organization_id,
                "owner_agent_id": row.owner_agent_id,
                "run_id": row.run_id,
            }
            for row in boundary.concepts
        ],
        "config_fingerprint": boundary.config_fingerprint,
        "coverage": [
            {"owner_agent_id": row.owner_agent_id, "status": row.status}
            for row in boundary.coverage
        ],
        "declarations": [_declaration(row) for row in boundary.declarations],
        "native_edges": [
            {
                "from_ids": list(row.from_ids),
                "kind": row.kind,
                "lineage_id": row.lineage_id,
                "observed_boundary": row.observed_boundary,
                "owner_agent_id": row.owner_agent_id,
                "run_id": row.run_id,
                "source_tick": row.source_tick,
                "to_ids": list(row.to_ids),
            }
            for row in boundary.native_edges
        ],
        "physical_facts": [
            {
                "anchor_id": row.anchor_id,
                "fact_kind": row.fact_kind,
                "observed_boundary": row.observed_boundary,
                "physical_ref": row.physical_ref,
                "run_id": row.run_id,
            }
            for row in boundary.physical_facts
        ],
        "revision": boundary.revision,
        "run_id": boundary.run_id,
    }
    return json.dumps(
        payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")


def _endpoint_token(
    *,
    run_id: str,
    carrier: DeliveryKind,
    speaker_agent_id: str,
    concept_id: str,
) -> str:
    if carrier == "direct_delivery":
        return _digest(
            _ENDPOINT_NAMESPACE,
            ("direct", run_id, speaker_agent_id, concept_id),
        )
    return _digest(
        _ENDPOINT_NAMESPACE,
        ("forward", run_id, concept_id),
    )


def _atom_digest(declaration: OrganizationLifecycleDeclaration) -> str:
    relation = organization_lifecycle_relation(declaration)
    return _digest(
        _ATOM_NAMESPACE,
        (relation.subject, relation.predicate, relation.object),
    )


def _is_first_person(*, declared: object, speaker_entity: str) -> bool:
    hop = getattr(declared, "hop_count", None)
    if hop != 0:
        return False
    communication_id = getattr(declared, "communication_id", None)
    root = getattr(declared, "root_communication_id", None)
    parent = getattr(declared, "parent_communication_id", None)
    immediate = getattr(declared, "immediate_source_id", None)
    chain = getattr(declared, "source_agent_chain", None)
    if communication_id is None or root is None or immediate is None:
        return False
    if parent is not None:
        return False
    if communication_id != root:
        return False
    if getattr(immediate, "value", None) != speaker_entity:
        return False
    if type(chain) is not tuple or len(chain) != 1:
        return False
    return getattr(chain[0], "value", None) == speaker_entity


def _entity_to_agent(
    registrations: Sequence[AgentRegistration],
) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for registration in registrations:
        mapping[registration.entity_id.value] = registration.agent_id.value
    return mapping


def project_organization_lineage_owner(
    *,
    run_id: str,
    owner_agent_id: str,
    organization_concepts: object | None,
    observed_boundary: int,
    coverage_status: CoverageStatus,
) -> tuple[
    OrganizationLineageCoverageRow,
    tuple[OrganizationLineageConceptRow, ...],
    tuple[OrganizationLineageNativeEdge, ...],
    tuple[OrganizationLineageClaimRow, ...],
]:
    """Project one owner's concepts, native edges, and claim families."""

    owner = require_stable_id("owner_agent_id", owner_agent_id)
    stable_run = require_stable_id("run_id", run_id)
    boundary = require_exact_nonneg_int("observed_boundary", observed_boundary)
    coverage = OrganizationLineageCoverageRow(
        owner_agent_id=owner, status=coverage_status
    )
    if coverage_status != "captured":
        return coverage, (), (), ()
    if organization_concepts is None:
        _fail("organization_lineage_evidence_owner_invalid")
    ledger_owner = getattr(
        getattr(organization_concepts, "owner_id", None), "value", None
    )
    if ledger_owner != owner:
        _fail("organization_lineage_evidence_owner_invalid")

    concepts: list[OrganizationLineageConceptRow] = []
    claims: list[OrganizationLineageClaimRow] = []
    for concept in getattr(organization_concepts, "concepts", ()) or ():
        raw_organization_id = getattr(concept, "organization_id", None)
        if type(raw_organization_id) is not str:
            _fail("organization_lineage_evidence_invalid_token")
        organization_id: str = raw_organization_id
        raw_creation_tick = getattr(concept, "creation_tick", None)
        if type(raw_creation_tick) is not int:
            _fail("organization_lineage_evidence_invalid_integer")
        creation_tick: int = raw_creation_tick
        concept_key = organization_lineage_concept_key(
            run_id=stable_run,
            owner_agent_id=owner,
            organization_id=organization_id,
        )
        concepts.append(
            OrganizationLineageConceptRow(
                run_id=stable_run,
                owner_agent_id=owner,
                organization_id=organization_id,
                concept_key=concept_key,
                creation_tick=creation_tick,
                lifecycle_marker=_lifecycle_marker(getattr(concept, "status", None)),
                observed_boundary=boundary,
            )
        )
        for record in getattr(concept, "records", ()) or ():
            claims.append(
                OrganizationLineageClaimRow(
                    run_id=stable_run,
                    owner_agent_id=owner,
                    organization_id=organization_id,
                    concept_key=concept_key,
                    lane="record",
                    reference=_digest(
                        _CLAIM_REF_NAMESPACE,
                        (
                            "record",
                            _enum_token(getattr(record, "record_kind", None)),
                            str(getattr(record, "anchor_id", "")),
                            str(getattr(record, "custody_belief", "")),
                        ),
                    ),
                    status_token=_enum_token(getattr(record, "record_kind", None)),
                    first_tick=int(record.first_tick),
                    last_tick=int(record.last_tick),
                    evidence_ref_digests=tuple(
                        _opaque_ref(
                            run_id=stable_run,
                            owner_agent_id=owner,
                            ref=str(ref),
                        )
                        for ref in getattr(record, "evidence_refs", ()) or ()
                    ),
                    independently_evidenced=None,
                    expires_tick=None,
                    observed_boundary=boundary,
                )
            )
        for resource in getattr(concept, "resources", ()) or ():
            claims.append(
                OrganizationLineageClaimRow(
                    run_id=stable_run,
                    owner_agent_id=owner,
                    organization_id=organization_id,
                    concept_key=concept_key,
                    lane="resource",
                    reference=_digest(
                        _CLAIM_REF_NAMESPACE,
                        (
                            "resource",
                            _enum_token(getattr(resource, "resource_kind", None)),
                            str(getattr(resource, "anchor_id", "")),
                            str(getattr(resource, "access_belief", "")),
                        ),
                    ),
                    status_token=_enum_token(getattr(resource, "resource_kind", None)),
                    first_tick=int(resource.first_tick),
                    last_tick=int(resource.last_tick),
                    evidence_ref_digests=tuple(
                        _opaque_ref(
                            run_id=stable_run,
                            owner_agent_id=owner,
                            ref=str(ref),
                        )
                        for ref in getattr(resource, "evidence_refs", ()) or ()
                    ),
                    independently_evidenced=None,
                    expires_tick=None,
                    observed_boundary=boundary,
                )
            )
        for role in getattr(concept, "roles", ()) or ():
            occupants = tuple(
                sorted(
                    {
                        str(item)
                        for item in getattr(role, "occupant_ids", ()) or ()
                        if item
                    }
                )
            )
            claims.append(
                OrganizationLineageClaimRow(
                    run_id=stable_run,
                    owner_agent_id=owner,
                    organization_id=organization_id,
                    concept_key=concept_key,
                    lane="role",
                    reference=_digest(
                        _CLAIM_REF_NAMESPACE,
                        (
                            "role",
                            str(getattr(role, "office_id", "")),
                            _enum_token(getattr(role, "status", None)),
                            *occupants,
                        ),
                    ),
                    status_token=_enum_token(getattr(role, "status", None)),
                    first_tick=int(role.first_tick),
                    last_tick=int(role.last_tick),
                    evidence_ref_digests=tuple(
                        _opaque_ref(
                            run_id=stable_run,
                            owner_agent_id=owner,
                            ref=str(ref),
                        )
                        for ref in getattr(role, "evidence_refs", ()) or ()
                    ),
                    independently_evidenced=None,
                    expires_tick=None,
                    observed_boundary=boundary,
                )
            )
        for member in getattr(concept, "members", ()) or ():
            claims.append(
                OrganizationLineageClaimRow(
                    run_id=stable_run,
                    owner_agent_id=owner,
                    organization_id=organization_id,
                    concept_key=concept_key,
                    lane="membership",
                    reference=_digest(
                        _CLAIM_REF_NAMESPACE,
                        (
                            "membership",
                            str(getattr(member, "member_id", "")),
                            _enum_token(getattr(member, "status", None)),
                            _enum_token(getattr(member, "basis", None)),
                        ),
                    ),
                    status_token=_enum_token(getattr(member, "status", None)),
                    first_tick=int(member.first_tick),
                    last_tick=int(member.last_tick),
                    evidence_ref_digests=tuple(
                        _opaque_ref(
                            run_id=stable_run,
                            owner_agent_id=owner,
                            ref=str(ref),
                        )
                        for ref in getattr(member, "evidence_refs", ()) or ()
                    ),
                    independently_evidenced=bool(
                        getattr(member, "independently_evidenced", False)
                    ),
                    expires_tick=(
                        None
                        if getattr(member, "expires_tick", None) is None
                        else int(member.expires_tick)
                    ),
                    observed_boundary=boundary,
                )
            )

    edges: list[OrganizationLineageNativeEdge] = []
    for record in getattr(organization_concepts, "lineage", ()) or ():
        edges.append(
            OrganizationLineageNativeEdge(
                run_id=stable_run,
                owner_agent_id=owner,
                lineage_id=str(record.lineage_id),
                kind=_enum_token(getattr(record, "kind", None)),
                source_tick=int(record.tick),
                from_ids=tuple(str(item) for item in getattr(record, "from_ids", ())),
                to_ids=tuple(str(item) for item in getattr(record, "to_ids", ())),
                observed_boundary=boundary,
            )
        )

    concepts_sorted = tuple(
        sorted(concepts, key=lambda row: (row.owner_agent_id, row.organization_id))
    )
    edges_sorted = tuple(
        sorted(
            edges,
            key=lambda row: (row.owner_agent_id, row.source_tick, row.lineage_id),
        )
    )
    claims_sorted = tuple(
        sorted(
            claims,
            key=lambda row: (
                row.owner_agent_id,
                row.organization_id,
                row.lane,
                row.reference,
            ),
        )
    )
    return coverage, concepts_sorted, edges_sorted, claims_sorted


def project_organization_lineage_declarations(
    tick_result: TickResult,
    registrations: Sequence[AgentRegistration],
    *,
    run_id: str,
    observed_boundary: int,
) -> OrganizationLineageReceiptBatch:
    """Project lifecycle declarations from one committed tick batch."""

    if type(tick_result) is not TickResult:
        _fail("organization_lineage_evidence_invalid_input")
    stable_run = require_stable_id("run_id", run_id)
    occurrence_tick = tick_result.tick.value
    revision = tick_result.resulting_revision.value
    boundary = require_exact_nonneg_int("observed_boundary", observed_boundary)
    if boundary != occurrence_tick + 1:
        _fail("organization_lineage_evidence_tick_mismatch")
    entity_to_agent = _entity_to_agent(registrations)
    receipts: list[OrganizationLineageDeclarationReceipt] = []
    malformed_atom_count = 0
    multi_atom_rejected_count = 0
    ambiguous_actor_count = 0
    ignored_unrelated_count = 0
    future_effective_rejected_count = 0
    seen_event_ids: set[str] = set()

    for record in tick_result.events:
        event = record.event
        if type(event) is not WorldEvent:
            _fail("organization_lineage_evidence_corrupt_batch")
        if event.run_id != stable_run:
            _fail("organization_lineage_evidence_run_mismatch")
        if event.tick != occurrence_tick:
            _fail("organization_lineage_evidence_tick_mismatch")
        event_id = event.event_id.value
        if event_id in seen_event_ids:
            _fail("organization_lineage_evidence_corrupt_batch")
        seen_event_ids.add(event_id)
        details = event.details
        if not isinstance(details, (Talked, Told)):
            ignored_unrelated_count += 1
            continue
        if event.actor_id is None:
            ambiguous_actor_count += 1
            continue
        speaker_entity = event.actor_id.value
        recipient_entity = details.recipient_id.value
        speaker_agent = entity_to_agent.get(speaker_entity)
        recipient_agent = entity_to_agent.get(recipient_entity)
        if speaker_agent is None or recipient_agent is None:
            ambiguous_actor_count += 1
            continue
        declared = details.utterance.declared
        communication_id = getattr(
            getattr(declared, "communication_id", None), "value", None
        )
        root_id = getattr(
            getattr(declared, "root_communication_id", None), "value", None
        )
        if type(communication_id) is not str or type(root_id) is not str:
            ambiguous_actor_count += 1
            continue
        direct = _is_first_person(declared=declared, speaker_entity=speaker_entity)
        carrier: DeliveryKind = (
            "direct_delivery" if direct else "forwarded_testimony"
        )
        parsed: OrganizationLifecycleDeclaration | None = None
        lineage_frames = 0
        malformed_here = 0
        for relation in details.utterance.content.relations:
            if type(relation) is not CommunicationRelation:
                continue
            if relation.subject != ORGANIZATION_LIFECYCLE_FRAME_SUBJECT:
                continue
            lineage_frames += 1
            candidate = parse_organization_lifecycle_relation(relation)
            if candidate is None:
                malformed_here += 1
                continue
            if parsed is None:
                parsed = candidate
        if lineage_frames == 0:
            ignored_unrelated_count += 1
            continue
        if lineage_frames > 1:
            multi_atom_rejected_count += 1
            continue
        if parsed is None:
            malformed_atom_count += malformed_here
            continue
        effective = (
            occurrence_tick
            if parsed.effective_tick is None
            else parsed.effective_tick
        )
        if carrier == "direct_delivery" and effective > occurrence_tick:
            future_effective_rejected_count += 1
            continue
        receipts.append(
            OrganizationLineageDeclarationReceipt(
                run_id=stable_run,
                occurrence_tick=occurrence_tick,
                revision=revision,
                event_id=event_id,
                carrier=carrier,
                speaker_agent_id=speaker_agent,
                recipient_agent_id=recipient_agent,
                communication_id=communication_id,
                root_communication_id=root_id,
                atom_digest=_atom_digest(parsed),
                kind=parsed.kind.value,
                predecessor_tokens=tuple(
                    _endpoint_token(
                        run_id=stable_run,
                        carrier=carrier,
                        speaker_agent_id=speaker_agent,
                        concept_id=item,
                    )
                    for item in parsed.predecessor_ids
                ),
                successor_tokens=tuple(
                    _endpoint_token(
                        run_id=stable_run,
                        carrier=carrier,
                        speaker_agent_id=speaker_agent,
                        concept_id=item,
                    )
                    for item in parsed.successor_ids
                ),
                effective_tick=parsed.effective_tick,
                observed_boundary=boundary,
            )
        )

    batch = OrganizationLineageReceiptBatch(
        run_id=stable_run,
        occurrence_tick=occurrence_tick,
        revision=revision,
        receipts=tuple(receipts),
        malformed_atom_count=malformed_atom_count,
        multi_atom_rejected_count=multi_atom_rejected_count,
        ambiguous_actor_count=ambiguous_actor_count,
        ignored_unrelated_count=ignored_unrelated_count,
        future_effective_rejected_count=future_effective_rejected_count,
    )
    _LOG.debug(
        "organization_lineage_declarations_projected run_id=%s occurrence_tick=%s "
        "receipt_count=%s malformed=%s multi_atom=%s ambiguous=%s",
        stable_run,
        occurrence_tick,
        len(batch.receipts),
        batch.malformed_atom_count,
        batch.multi_atom_rejected_count,
        batch.ambiguous_actor_count,
    )
    return batch


def project_organization_lineage_physical_facts(
    *,
    run_id: str,
    observed_boundary: int,
    objective_facts: object,
    claim_anchor_kinds: Mapping[str, frozenset[str]],
) -> tuple[OrganizationLineagePhysicalFact, ...]:
    """Join exact artifact/repository anchors to detached objective facts."""

    stable_run = require_stable_id("run_id", run_id)
    boundary = require_exact_nonneg_int("observed_boundary", observed_boundary)
    artifacts = getattr(objective_facts, "artifacts", ()) or ()
    repositories = getattr(objective_facts, "repositories", ()) or ()
    artifact_ids = claim_anchor_kinds.get("artifact", frozenset())
    repository_ids = claim_anchor_kinds.get("repository", frozenset())
    rows: list[OrganizationLineagePhysicalFact] = []

    for artifact in artifacts:
        artifact_id = getattr(getattr(artifact, "artifact_id", None), "value", None)
        if type(artifact_id) is not str or artifact_id not in artifact_ids:
            continue
        holder = getattr(artifact, "holder_id", None)
        if holder is not None:
            holder_token = getattr(holder, "value", holder)
            rows.append(
                OrganizationLineagePhysicalFact(
                    run_id=stable_run,
                    observed_boundary=boundary,
                    fact_kind="artifact_holder",
                    anchor_id=artifact_id,
                    physical_ref=_digest(
                        _PHYSICAL_NAMESPACE, ("holder", str(holder_token))
                    ),
                )
            )
        custodian = getattr(artifact, "custodian_repository_id", None)
        if custodian is not None:
            custodian_token = getattr(custodian, "value", custodian)
            rows.append(
                OrganizationLineagePhysicalFact(
                    run_id=stable_run,
                    observed_boundary=boundary,
                    fact_kind="artifact_repository",
                    anchor_id=artifact_id,
                    physical_ref=_digest(
                        _PHYSICAL_NAMESPACE, ("repository", str(custodian_token))
                    ),
                )
            )

    for repository in repositories:
        repository_id = getattr(
            getattr(repository, "repository_id", None), "value", None
        )
        if type(repository_id) is not str or repository_id not in repository_ids:
            continue
        for member in getattr(repository, "member_artifact_ids", ()) or ():
            member_token = getattr(member, "value", member)
            rows.append(
                OrganizationLineagePhysicalFact(
                    run_id=stable_run,
                    observed_boundary=boundary,
                    fact_kind="repository_member",
                    anchor_id=repository_id,
                    physical_ref=_digest(
                        _PHYSICAL_NAMESPACE, ("member", str(member_token))
                    ),
                )
            )

    return tuple(
        sorted(
            rows,
            key=lambda row: (row.fact_kind, row.anchor_id, row.physical_ref),
        )
    )


def finalize_organization_lineage_boundary(
    boundary: OrganizationLineageBoundary,
) -> OrganizationLineageBoundary:
    """Validate budget constraints for one finalized boundary."""

    rows = count_organization_lineage_boundary_rows(boundary)
    payload = canonical_organization_lineage_boundary_bytes(boundary)
    if (
        rows > MAX_ORGANIZATION_LINEAGE_BOUNDARY_ROWS
        or len(payload) > MAX_ORGANIZATION_LINEAGE_BOUNDARY_BYTES
    ):
        _LOG.warning(
            "organization_lineage_boundary_budget_overflow row_count=%s byte_count=%s",
            rows,
            len(payload),
        )
        _fail("organization_lineage_evidence_budget_overflow")
    _LOG.debug(
        "organization_lineage_boundary_finalized run_id=%s boundary_tick=%s "
        "row_count=%s byte_count=%s",
        boundary.run_id,
        boundary.boundary_tick,
        rows,
        len(payload),
    )
    return boundary
