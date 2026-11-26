"""Narrow finalized-boundary facts for organization-politics capture.

Inspect-only DTOs. Simulation projects allowlisted registrations, opaque
scope digests, and typed declaration/help/death receipts. Analysis never
imports this module into world authority; experiments alone convert facts
into calculator inputs.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Literal

from agents.cognition.organization_agency_communication import (
    parse_organization_agency_claim_relation,
)
from agents.cognition.organization_operations_communication import (
    parse_organization_operation_claim_relation,
)
from simulation.lifecycle import TickResult
from simulation.registrations import AgentRegistration
from world.communications import CommunicationRelation
from world.events import Died, Helped, Talked, Told, WorldEvent
from world.identifiers import require_exact_nonneg_int, require_stable_id

__all__ = [
    "FAMILY_ORDER",
    "RECEIPT_FAMILIES",
    "OrganizationPoliticsBoundary",
    "OrganizationPoliticsEvidenceError",
    "OrganizationPoliticsReceiptBatch",
    "PoliticsAgencyDeclarationReceipt",
    "PoliticsBenefitReceipt",
    "PoliticsDeathReceipt",
    "PoliticsOfficeRow",
    "PoliticsOperationDeclarationReceipt",
    "PoliticsRegistrationRow",
    "PoliticsScopeRow",
    "normalize_agency_claim_key",
    "normalize_operation_claim_key",
    "project_organization_politics_owner_scope",
    "project_organization_politics_receipts",
    "quarantine_conflicting_declaration_roots",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "simulation.organization_politics_evidence"
)

RECEIPT_FAMILIES: Final[tuple[str, ...]] = (
    "agency",
    "death",
    "help",
    "operation",
)
FAMILY_ORDER: Final[Mapping[str, int]] = {
    "agency": 0,
    "death": 1,
    "help": 2,
    "operation": 3,
}

_ERROR_CODES: Final[frozenset[str]] = frozenset(
    {
        "organization_politics_evidence_invalid_integer",
        "organization_politics_evidence_invalid_token",
        "organization_politics_evidence_invalid_input",
        "organization_politics_evidence_run_mismatch",
        "organization_politics_evidence_tick_mismatch",
        "organization_politics_evidence_revision_mismatch",
        "organization_politics_evidence_duplicate_event",
        "organization_politics_evidence_duplicate_key",
        "organization_politics_evidence_order",
        "organization_politics_evidence_corrupt_batch",
    }
)

ReceiptFamily = Literal["agency", "operation", "help", "death"]


class OrganizationPoliticsEvidenceError(ValueError):
    """Fail-closed boundary projection error with a stable reason code."""

    @property
    def reason_code(self) -> str:
        if not self.args:
            return "organization_politics_evidence_invalid_input"
        return str(self.args[0])


def _require_bool(name: str, value: object) -> bool:
    if type(value) is not bool:
        raise OrganizationPoliticsEvidenceError(
            "organization_politics_evidence_invalid_input"
        )
    return value


def _optional_stable(name: str, value: object) -> str | None:
    if value is None:
        return None
    return require_stable_id(name, value)


def _optional_nonneg(name: str, value: object) -> int | None:
    if value is None:
        return None
    return require_exact_nonneg_int(name, value)


@dataclass(frozen=True, slots=True)
class PoliticsRegistrationRow:
    """One registered body/agent pair at a finalized boundary."""

    entity_id: str
    agent_id: str
    living: bool

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "entity_id", require_stable_id("entity_id", self.entity_id)
        )
        object.__setattr__(
            self, "agent_id", require_stable_id("agent_id", self.agent_id)
        )
        _require_bool("living", self.living)


@dataclass(frozen=True, slots=True)
class PoliticsOfficeRow:
    """Opaque office facts linked to one owner concept at a boundary."""

    owner_agent_id: str
    office_id: str
    function: str
    context_key: str
    recognized_status: str
    role_ref_office_id: str
    role_ref_signature: str
    linked_concept_id: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "owner_agent_id",
            require_stable_id("owner_agent_id", self.owner_agent_id),
        )
        object.__setattr__(
            self, "office_id", require_stable_id("office_id", self.office_id)
        )
        object.__setattr__(
            self, "function", require_stable_id("function", self.function)
        )
        object.__setattr__(
            self, "context_key", require_stable_id("context_key", self.context_key)
        )
        object.__setattr__(
            self,
            "recognized_status",
            require_stable_id("recognized_status", self.recognized_status),
        )
        object.__setattr__(
            self,
            "role_ref_office_id",
            require_stable_id("role_ref_office_id", self.role_ref_office_id),
        )
        object.__setattr__(
            self,
            "role_ref_signature",
            require_stable_id("role_ref_signature", self.role_ref_signature),
        )
        if self.linked_concept_id is not None:
            object.__setattr__(
                self,
                "linked_concept_id",
                require_stable_id("linked_concept_id", self.linked_concept_id),
            )


@dataclass(frozen=True, slots=True)
class PoliticsScopeRow:
    """Minimal organization-concept facts sampled at one finalized boundary."""

    owner_agent_id: str
    concept_id: str
    status: str
    first_tick: int
    last_tick: int
    member_ids: tuple[str, ...]
    label_token_digest: str | None
    role_office_ids: tuple[str, ...]
    procedure_anchor_refs: tuple[str, ...]
    physical_target_refs: tuple[str, ...]
    structural_signature: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "owner_agent_id",
            require_stable_id("owner_agent_id", self.owner_agent_id),
        )
        object.__setattr__(
            self, "concept_id", require_stable_id("concept_id", self.concept_id)
        )
        object.__setattr__(self, "status", require_stable_id("status", self.status))
        object.__setattr__(
            self, "first_tick", require_exact_nonneg_int("first_tick", self.first_tick)
        )
        object.__setattr__(
            self, "last_tick", require_exact_nonneg_int("last_tick", self.last_tick)
        )
        if self.last_tick < self.first_tick:
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_invalid_input"
            )
        members = tuple(
            require_stable_id("member_id", member) for member in self.member_ids
        )
        if len(set(members)) != len(members):
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_duplicate_key"
            )
        object.__setattr__(self, "member_ids", tuple(sorted(members)))
        if self.label_token_digest is not None:
            object.__setattr__(
                self,
                "label_token_digest",
                require_stable_id("label_token_digest", self.label_token_digest),
            )
        roles = tuple(
            require_stable_id("role_office_id", item) for item in self.role_office_ids
        )
        if len(set(roles)) != len(roles):
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_duplicate_key"
            )
        object.__setattr__(self, "role_office_ids", tuple(sorted(roles)))
        procedures = tuple(
            require_stable_id("procedure_anchor_ref", item)
            for item in self.procedure_anchor_refs
        )
        if len(set(procedures)) != len(procedures):
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_duplicate_key"
            )
        object.__setattr__(self, "procedure_anchor_refs", tuple(sorted(procedures)))
        targets = tuple(
            require_stable_id("physical_target_ref", item)
            for item in self.physical_target_refs
        )
        if len(set(targets)) != len(targets):
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_duplicate_key"
            )
        object.__setattr__(self, "physical_target_refs", tuple(sorted(targets)))
        object.__setattr__(
            self,
            "structural_signature",
            require_stable_id("structural_signature", self.structural_signature),
        )


@dataclass(frozen=True, slots=True)
class PoliticsAgencyDeclarationReceipt:
    """One first-person or ancestral org_ca_v1 declaration receipt."""

    run_id: str
    tick: int
    revision: int
    batch_ordinal: int
    event_id: str
    actor_id: str
    recipient_id: str
    declared_root: str
    first_person: bool
    act: str
    stance: str
    proposal_ref: str | None
    procedure_ref: str | None
    domain: str | None
    effect: str | None
    target_ref: str | None
    proposal_revision: int | None
    terms_ref: str | None
    report_kind: str | None
    family: Literal["agency"] = "agency"

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", require_stable_id("run_id", self.run_id))
        object.__setattr__(
            self, "tick", require_exact_nonneg_int("tick", self.tick)
        )
        object.__setattr__(
            self, "revision", require_exact_nonneg_int("revision", self.revision)
        )
        object.__setattr__(
            self,
            "batch_ordinal",
            require_exact_nonneg_int("batch_ordinal", self.batch_ordinal),
        )
        object.__setattr__(
            self, "event_id", require_stable_id("event_id", self.event_id)
        )
        object.__setattr__(
            self, "actor_id", require_stable_id("actor_id", self.actor_id)
        )
        object.__setattr__(
            self, "recipient_id", require_stable_id("recipient_id", self.recipient_id)
        )
        object.__setattr__(
            self,
            "declared_root",
            require_stable_id("declared_root", self.declared_root),
        )
        _require_bool("first_person", self.first_person)
        object.__setattr__(self, "act", require_stable_id("act", self.act))
        object.__setattr__(self, "stance", require_stable_id("stance", self.stance))
        object.__setattr__(
            self, "proposal_ref", _optional_stable("proposal_ref", self.proposal_ref)
        )
        object.__setattr__(
            self,
            "procedure_ref",
            _optional_stable("procedure_ref", self.procedure_ref),
        )
        object.__setattr__(
            self, "domain", _optional_stable("domain", self.domain)
        )
        object.__setattr__(
            self, "effect", _optional_stable("effect", self.effect)
        )
        object.__setattr__(
            self, "target_ref", _optional_stable("target_ref", self.target_ref)
        )
        object.__setattr__(
            self,
            "proposal_revision",
            _optional_nonneg("proposal_revision", self.proposal_revision),
        )
        object.__setattr__(
            self, "terms_ref", _optional_stable("terms_ref", self.terms_ref)
        )
        object.__setattr__(
            self, "report_kind", _optional_stable("report_kind", self.report_kind)
        )
        if self.family != "agency":
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_invalid_input"
            )


@dataclass(frozen=True, slots=True)
class PoliticsOperationDeclarationReceipt:
    """One first-person or ancestral org_op_v1 declaration receipt."""

    run_id: str
    tick: int
    revision: int
    batch_ordinal: int
    event_id: str
    actor_id: str
    recipient_id: str
    declared_root: str
    first_person: bool
    act: str
    stance: str
    label_token_digest: str | None
    target_ref: str | None
    anchor_kind: str
    anchor_ref: str | None
    authority_ref: str | None
    expires_tick: int | None
    family: Literal["operation"] = "operation"

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", require_stable_id("run_id", self.run_id))
        object.__setattr__(
            self, "tick", require_exact_nonneg_int("tick", self.tick)
        )
        object.__setattr__(
            self, "revision", require_exact_nonneg_int("revision", self.revision)
        )
        object.__setattr__(
            self,
            "batch_ordinal",
            require_exact_nonneg_int("batch_ordinal", self.batch_ordinal),
        )
        object.__setattr__(
            self, "event_id", require_stable_id("event_id", self.event_id)
        )
        object.__setattr__(
            self, "actor_id", require_stable_id("actor_id", self.actor_id)
        )
        object.__setattr__(
            self, "recipient_id", require_stable_id("recipient_id", self.recipient_id)
        )
        object.__setattr__(
            self,
            "declared_root",
            require_stable_id("declared_root", self.declared_root),
        )
        _require_bool("first_person", self.first_person)
        object.__setattr__(self, "act", require_stable_id("act", self.act))
        object.__setattr__(self, "stance", require_stable_id("stance", self.stance))
        object.__setattr__(
            self,
            "label_token_digest",
            _optional_stable("label_token_digest", self.label_token_digest),
        )
        object.__setattr__(
            self, "target_ref", _optional_stable("target_ref", self.target_ref)
        )
        object.__setattr__(
            self, "anchor_kind", require_stable_id("anchor_kind", self.anchor_kind)
        )
        object.__setattr__(
            self, "anchor_ref", _optional_stable("anchor_ref", self.anchor_ref)
        )
        object.__setattr__(
            self,
            "authority_ref",
            _optional_stable("authority_ref", self.authority_ref),
        )
        object.__setattr__(
            self, "expires_tick", _optional_nonneg("expires_tick", self.expires_tick)
        )
        if self.family != "operation":
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_invalid_input"
            )


@dataclass(frozen=True, slots=True)
class PoliticsBenefitReceipt:
    """One successful Help with a positive health delta."""

    run_id: str
    tick: int
    revision: int
    batch_ordinal: int
    event_id: str
    actor_id: str
    recipient_id: str
    family: Literal["help"] = "help"

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", require_stable_id("run_id", self.run_id))
        object.__setattr__(
            self, "tick", require_exact_nonneg_int("tick", self.tick)
        )
        object.__setattr__(
            self, "revision", require_exact_nonneg_int("revision", self.revision)
        )
        object.__setattr__(
            self,
            "batch_ordinal",
            require_exact_nonneg_int("batch_ordinal", self.batch_ordinal),
        )
        object.__setattr__(
            self, "event_id", require_stable_id("event_id", self.event_id)
        )
        object.__setattr__(
            self, "actor_id", require_stable_id("actor_id", self.actor_id)
        )
        object.__setattr__(
            self, "recipient_id", require_stable_id("recipient_id", self.recipient_id)
        )
        if self.actor_id == self.recipient_id:
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_invalid_input"
            )
        if self.family != "help":
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_invalid_input"
            )


@dataclass(frozen=True, slots=True)
class PoliticsDeathReceipt:
    """One committed death keyed by the deceased person, not the event actor."""

    run_id: str
    tick: int
    revision: int
    batch_ordinal: int
    event_id: str
    actor_id: str
    family: Literal["death"] = "death"

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", require_stable_id("run_id", self.run_id))
        object.__setattr__(
            self, "tick", require_exact_nonneg_int("tick", self.tick)
        )
        object.__setattr__(
            self, "revision", require_exact_nonneg_int("revision", self.revision)
        )
        object.__setattr__(
            self,
            "batch_ordinal",
            require_exact_nonneg_int("batch_ordinal", self.batch_ordinal),
        )
        object.__setattr__(
            self, "event_id", require_stable_id("event_id", self.event_id)
        )
        object.__setattr__(
            self, "actor_id", require_stable_id("actor_id", self.actor_id)
        )
        if self.family != "death":
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_invalid_input"
            )


PoliticsReceipt = (
    PoliticsAgencyDeclarationReceipt
    | PoliticsOperationDeclarationReceipt
    | PoliticsBenefitReceipt
    | PoliticsDeathReceipt
)


@dataclass(frozen=True, slots=True)
class OrganizationPoliticsReceiptBatch:
    """Projected receipts and closed counters for one committed tick batch."""

    run_id: str
    tick: int
    revision: int
    receipts: tuple[PoliticsReceipt, ...]
    relay_excluded_count: int
    missing_root_count: int
    ambiguous_actor_count: int
    ignored_unrelated_count: int
    duplicate_frame_excluded_count: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", require_stable_id("run_id", self.run_id))
        object.__setattr__(
            self, "tick", require_exact_nonneg_int("tick", self.tick)
        )
        object.__setattr__(
            self, "revision", require_exact_nonneg_int("revision", self.revision)
        )
        for name in (
            "relay_excluded_count",
            "missing_root_count",
            "ambiguous_actor_count",
            "ignored_unrelated_count",
            "duplicate_frame_excluded_count",
        ):
            object.__setattr__(
                self,
                name,
                require_exact_nonneg_int(name, getattr(self, name)),
            )
        _validate_receipt_order(self.receipts)


@dataclass(frozen=True, slots=True)
class OrganizationPoliticsBoundary:
    """Finalized inspect-only boundary facts for organization-politics capture."""

    run_id: str
    boundary_tick: int
    revision: int
    registrations: tuple[PoliticsRegistrationRow, ...]
    scope_rows: tuple[PoliticsScopeRow, ...]
    offices: tuple[PoliticsOfficeRow, ...]
    batch: OrganizationPoliticsReceiptBatch | None
    coverage_reason_codes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", require_stable_id("run_id", self.run_id))
        object.__setattr__(
            self,
            "boundary_tick",
            require_exact_nonneg_int("boundary_tick", self.boundary_tick),
        )
        object.__setattr__(
            self, "revision", require_exact_nonneg_int("revision", self.revision)
        )
        if self.batch is not None and type(self.batch) is not (
            OrganizationPoliticsReceiptBatch
        ):
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_invalid_input"
            )
        codes = tuple(
            require_stable_id("coverage_reason_code", code)
            for code in self.coverage_reason_codes
        )
        if len(set(codes)) != len(codes):
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_duplicate_key"
            )
        object.__setattr__(self, "coverage_reason_codes", tuple(sorted(codes)))
        entity_ids = [row.entity_id for row in self.registrations]
        if len(set(entity_ids)) != len(entity_ids):
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_duplicate_key"
            )
        scope_keys = [(row.owner_agent_id, row.concept_id) for row in self.scope_rows]
        if len(set(scope_keys)) != len(scope_keys):
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_duplicate_key"
            )


def normalize_agency_claim_key(
    receipt: PoliticsAgencyDeclarationReceipt,
) -> tuple[object, ...]:
    """Return the normalized claim fingerprint for root conflict detection."""

    if type(receipt) is not PoliticsAgencyDeclarationReceipt:
        raise TypeError("receipt must be PoliticsAgencyDeclarationReceipt")
    return (
        receipt.actor_id,
        receipt.recipient_id,
        receipt.act,
        receipt.stance,
        receipt.proposal_ref,
        receipt.procedure_ref,
        receipt.domain,
        receipt.effect,
        receipt.target_ref,
        receipt.proposal_revision,
        receipt.terms_ref,
        receipt.report_kind,
    )


def normalize_operation_claim_key(
    receipt: PoliticsOperationDeclarationReceipt,
) -> tuple[object, ...]:
    """Return the normalized claim fingerprint for root conflict detection."""

    if type(receipt) is not PoliticsOperationDeclarationReceipt:
        raise TypeError("receipt must be PoliticsOperationDeclarationReceipt")
    return (
        receipt.actor_id,
        receipt.recipient_id,
        receipt.act,
        receipt.stance,
        receipt.label_token_digest,
        receipt.target_ref,
        receipt.anchor_kind,
        receipt.anchor_ref,
        receipt.authority_ref,
        receipt.expires_tick,
    )


def quarantine_conflicting_declaration_roots(
    receipts: Sequence[PoliticsReceipt],
) -> tuple[tuple[PoliticsReceipt, ...], frozenset[tuple[str, str]]]:
    """Keep first identical (root, family) claims; quarantine conflicting reuse.

    Relays never invalidate a direct declaration. Only first-person agency and
    operation receipts participate in root conflict detection.
    """

    direct: dict[tuple[str, str], list[PoliticsReceipt]] = {}
    for receipt in receipts:
        if type(receipt) is PoliticsAgencyDeclarationReceipt:
            if not receipt.first_person:
                continue
            key = (receipt.declared_root, "agency")
            direct.setdefault(key, []).append(receipt)
        elif type(receipt) is PoliticsOperationDeclarationReceipt:
            if not receipt.first_person:
                continue
            key = (receipt.declared_root, "operation")
            direct.setdefault(key, []).append(receipt)

    quarantined: set[tuple[str, str]] = set()
    for key, group in direct.items():
        first = group[0]
        if type(first) is PoliticsAgencyDeclarationReceipt:
            expected = normalize_agency_claim_key(first)
            for item in group[1:]:
                assert type(item) is PoliticsAgencyDeclarationReceipt
                if normalize_agency_claim_key(item) != expected:
                    quarantined.add(key)
                    break
        else:
            assert type(first) is PoliticsOperationDeclarationReceipt
            expected_op = normalize_operation_claim_key(first)
            for item in group[1:]:
                assert type(item) is PoliticsOperationDeclarationReceipt
                if normalize_operation_claim_key(item) != expected_op:
                    quarantined.add(key)
                    break

    kept: list[PoliticsReceipt] = []
    seen_identical: set[tuple[str, str]] = set()
    for receipt in receipts:
        if type(receipt) is PoliticsAgencyDeclarationReceipt:
            key = (receipt.declared_root, "agency")
            if key in quarantined:
                continue
            if receipt.first_person:
                if key in seen_identical:
                    continue
                seen_identical.add(key)
            kept.append(receipt)
        elif type(receipt) is PoliticsOperationDeclarationReceipt:
            key = (receipt.declared_root, "operation")
            if key in quarantined:
                continue
            if receipt.first_person:
                if key in seen_identical:
                    continue
                seen_identical.add(key)
            kept.append(receipt)
        else:
            kept.append(receipt)
    return tuple(kept), frozenset(quarantined)


def _validate_receipt_order(receipts: Sequence[PoliticsReceipt]) -> None:
    seen: set[tuple[str, str]] = set()
    previous: tuple[int, int, int] | None = None
    for receipt in receipts:
        family = receipt.family
        if family not in FAMILY_ORDER:
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_invalid_input"
            )
        key = (receipt.event_id, family)
        if key in seen:
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_duplicate_key"
            )
        seen.add(key)
        current = (receipt.tick, receipt.batch_ordinal, FAMILY_ORDER[family])
        if previous is not None and current < previous:
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_order"
            )
        previous = current


def _entity_to_agent(
    registrations: Sequence[AgentRegistration],
) -> dict[str, str]:
    mapping: dict[str, str] = {}
    ambiguous: set[str] = set()
    for registration in registrations:
        if type(registration) is not AgentRegistration:
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_invalid_input"
            )
        entity = registration.entity_id.value
        agent = registration.agent_id.value
        existing = mapping.get(entity)
        if existing is None:
            mapping[entity] = agent
        elif existing != agent:
            ambiguous.add(entity)
    for entity in ambiguous:
        mapping.pop(entity, None)
    return mapping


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


def _label_digest(label_token: str | None) -> str | None:
    if label_token is None:
        return None
    from agents.cognition.organization_operations import organization_operation_ref

    return organization_operation_ref(label_token, namespace="target")


def _enum_or_str(value: object) -> str:
    if value is None:
        return ""
    token = getattr(value, "value", value)
    return str(token)


def project_organization_politics_owner_scope(
    *,
    owner_agent_id: str,
    organization_concepts: object | None,
    office_concepts: object | None,
) -> tuple[
    tuple[PoliticsScopeRow, ...],
    tuple[PoliticsOfficeRow, ...],
    tuple[str, ...],
]:
    """Project opaque organization/office scope from one owner checkpoint.

    Returns scope rows, office rows, and closed coverage reason codes. Never
    exports raw labels or owner ledgers.
    """

    from agents.cognition.offices import office_role_signature
    from agents.cognition.organization_operations import organization_operation_ref

    owner = require_stable_id("owner_agent_id", owner_agent_id)
    coverage: list[str] = []
    scope_rows: list[PoliticsScopeRow] = []
    office_rows: list[PoliticsOfficeRow] = []

    if organization_concepts is None and office_concepts is None:
        return (), (), ("owner_scope_unavailable",)

    linked_by_office: dict[str, str] = {}
    if organization_concepts is not None:
        for concept in getattr(organization_concepts, "concepts", ()) or ():
            concept_id = getattr(concept, "organization_id", None)
            if not isinstance(concept_id, str) or not concept_id:
                coverage.append("organization_concept_unresolved")
                continue
            member_ids = tuple(
                sorted(
                    {
                        str(getattr(member, "member_id", ""))
                        for member in getattr(concept, "members", ()) or ()
                        if getattr(member, "member_id", None)
                    }
                )
            )
            role_office_ids = tuple(
                sorted(
                    {
                        str(getattr(role, "office_id", ""))
                        for role in getattr(concept, "roles", ()) or ()
                        if getattr(role, "office_id", None)
                    }
                )
            )
            for office_id in role_office_ids:
                linked_by_office.setdefault(office_id, concept_id)
            label_token = None
            for identity in getattr(concept, "identities", ()) or ():
                token = getattr(identity, "label_token", None)
                if isinstance(token, str) and token:
                    label_token = token
                    break
            procedure_refs = tuple(
                sorted(
                    {
                        organization_operation_ref(
                            str(getattr(procedure, "anchor_id", "")),
                            namespace="anchor",
                        )
                        for procedure in getattr(concept, "procedures", ()) or ()
                        if getattr(procedure, "anchor_id", None)
                    }
                )
            )
            physical_refs = tuple(
                sorted(
                    {
                        organization_operation_ref(
                            str(getattr(resource, "anchor_id", "")),
                            namespace="anchor",
                        )
                        for resource in getattr(concept, "resources", ()) or ()
                        if getattr(resource, "anchor_id", None)
                    }
                    | {
                        organization_operation_ref(
                            str(getattr(goal, "anchor_id", "")),
                            namespace="target",
                        )
                        for goal in getattr(concept, "goals", ()) or ()
                        if getattr(goal, "anchor_id", None)
                    }
                )
            )
            signature = (
                getattr(concept, "structural_signature", None)
                or getattr(concept, "inception_digest", None)
                or concept_id
            )
            scope_rows.append(
                PoliticsScopeRow(
                    owner_agent_id=owner,
                    concept_id=concept_id,
                    status=_enum_or_str(getattr(concept, "status", "unknown"))
                    or "unknown",
                    first_tick=int(getattr(concept, "first_tick", 0) or 0),
                    last_tick=int(getattr(concept, "last_tick", 0) or 0),
                    member_ids=member_ids,
                    label_token_digest=_label_digest(label_token),
                    role_office_ids=role_office_ids,
                    procedure_anchor_refs=procedure_refs,
                    physical_target_refs=physical_refs,
                    structural_signature=str(signature),
                )
            )

    if office_concepts is not None:
        for office in getattr(office_concepts, "concepts", ()) or ():
            raw_office_id = getattr(office, "office_id", None)
            if not isinstance(raw_office_id, str) or not raw_office_id:
                coverage.append("office_concept_unresolved")
                continue
            function = getattr(office, "function", None)
            context_key = getattr(office, "context_key", None)
            if function is None or not isinstance(context_key, str) or not context_key:
                coverage.append("office_concept_unresolved")
                continue
            duties = tuple(duty.kind for duty in getattr(office, "duties", ()) or ())
            signature = office_role_signature(function, context_key, duties)
            office_rows.append(
                PoliticsOfficeRow(
                    owner_agent_id=owner,
                    office_id=raw_office_id,
                    function=_enum_or_str(function),
                    context_key=context_key,
                    recognized_status=_enum_or_str(getattr(office, "status", "unknown"))
                    or "unknown",
                    role_ref_office_id=organization_operation_ref(
                        raw_office_id, namespace="role_signature"
                    ),
                    role_ref_signature=organization_operation_ref(
                        signature, namespace="role_signature"
                    ),
                    linked_concept_id=linked_by_office.get(raw_office_id),
                )
            )

    scope_rows.sort(key=lambda row: (row.owner_agent_id, row.concept_id))
    office_rows.sort(key=lambda row: (row.owner_agent_id, row.office_id))
    return tuple(scope_rows), tuple(office_rows), tuple(sorted(set(coverage)))


def project_organization_politics_receipts(
    tick_result: TickResult,
    registrations: Sequence[AgentRegistration],
    *,
    run_id: str,
) -> OrganizationPoliticsReceiptBatch:
    """Project allowlisted politics receipts from one committed tick batch.

    Pure and silent: closed counters are returned on the batch; the wrapper
    owns logging. Unrelated event/claim kinds are ignored rather than failing
    the capture.
    """

    if type(tick_result) is not TickResult:
        raise OrganizationPoliticsEvidenceError(
            "organization_politics_evidence_invalid_input"
        )
    stable_run = require_stable_id("run_id", run_id)
    tick = tick_result.tick.value
    revision = tick_result.resulting_revision.value
    entity_to_agent = _entity_to_agent(registrations)
    ambiguous_actor_count = 0
    relay_excluded_count = 0
    missing_root_count = 0
    ignored_unrelated_count = 0
    duplicate_frame_excluded_count = 0
    receipts: list[PoliticsReceipt] = []
    seen_event_ids: set[str] = set()

    for record in tick_result.events:
        event = record.event
        if type(event) is not WorldEvent:
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_corrupt_batch"
            )
        if event.run_id != stable_run:
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_run_mismatch"
            )
        if event.tick != tick:
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_tick_mismatch"
            )
        if event.resulting_revision.value != revision:
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_revision_mismatch"
            )
        event_id = event.event_id.value
        if event_id in seen_event_ids:
            raise OrganizationPoliticsEvidenceError(
                "organization_politics_evidence_duplicate_event"
            )
        seen_event_ids.add(event_id)
        details = event.details
        ordinal = event.sequence

        if isinstance(details, (Talked, Told)):
            talk_details = details
            if event.actor_id is None:
                ambiguous_actor_count += 1
                continue
            speaker_entity = event.actor_id.value
            recipient_entity = talk_details.recipient_id.value
            speaker_agent = entity_to_agent.get(speaker_entity)
            recipient_agent = entity_to_agent.get(recipient_entity)
            if speaker_agent is None or recipient_agent is None:
                ambiguous_actor_count += 1
                continue
            declared = talk_details.utterance.declared
            root_obj = getattr(declared, "root_communication_id", None)
            root_id = getattr(root_obj, "value", None)
            if type(root_id) is not str or not root_id:
                missing_root_count += 1
                continue
            first_person = _is_first_person(
                declared=declared, speaker_entity=speaker_entity
            )
            if not first_person:
                # Ancestry still records the declaration, but relays never
                # supply independent support in later analysis.
                relay_excluded_count += 1
            agency_claim = None
            operation_claim = None
            agency_frames = 0
            operation_frames = 0
            for relation in talk_details.utterance.content.relations:
                if type(relation) is not CommunicationRelation:
                    continue
                parsed_agency = parse_organization_agency_claim_relation(relation)
                if parsed_agency is not None:
                    agency_frames += 1
                    if agency_frames == 1:
                        agency_claim = parsed_agency
                    continue
                parsed_operation = parse_organization_operation_claim_relation(
                    relation
                )
                if parsed_operation is not None:
                    operation_frames += 1
                    if operation_frames == 1:
                        operation_claim = parsed_operation
                    continue
                ignored_unrelated_count += 1
            if agency_frames > 1:
                duplicate_frame_excluded_count += 1
                agency_claim = None
            if operation_frames > 1:
                duplicate_frame_excluded_count += 1
                operation_claim = None
            if agency_claim is not None:
                domain = agency_claim.domain
                effect = agency_claim.effect
                receipts.append(
                    PoliticsAgencyDeclarationReceipt(
                        run_id=stable_run,
                        tick=tick,
                        revision=revision,
                        batch_ordinal=ordinal,
                        event_id=event_id,
                        actor_id=speaker_agent,
                        recipient_id=recipient_agent,
                        declared_root=root_id,
                        first_person=first_person,
                        act=agency_claim.act.value,
                        stance=agency_claim.stance,
                        proposal_ref=agency_claim.proposal_ref,
                        procedure_ref=agency_claim.procedure_ref,
                        domain=None if domain is None else domain.value,
                        effect=None if effect is None else effect.value,
                        target_ref=agency_claim.target_ref,
                        proposal_revision=agency_claim.revision,
                        terms_ref=agency_claim.terms_ref,
                        report_kind=(
                            None
                            if agency_claim.report_kind is None
                            else agency_claim.report_kind.value
                        ),
                    )
                )
            if operation_claim is not None:
                receipts.append(
                    PoliticsOperationDeclarationReceipt(
                        run_id=stable_run,
                        tick=tick,
                        revision=revision,
                        batch_ordinal=ordinal,
                        event_id=event_id,
                        actor_id=speaker_agent,
                        recipient_id=recipient_agent,
                        declared_root=root_id,
                        first_person=first_person,
                        act=operation_claim.act.value,
                        stance=operation_claim.stance,
                        label_token_digest=_label_digest(operation_claim.label_token),
                        target_ref=operation_claim.target_ref,
                        anchor_kind=operation_claim.anchor_kind,
                        anchor_ref=operation_claim.anchor_ref,
                        authority_ref=operation_claim.authority_ref,
                        expires_tick=operation_claim.expires_tick,
                    )
                )
            if (
                agency_claim is None
                and operation_claim is None
                and agency_frames == 0
                and operation_frames == 0
            ):
                ignored_unrelated_count += 1
            continue

        if type(details) is Helped:
            health_delta = details.health_delta
            if (
                health_delta is None
                or type(health_delta) is not float
                or health_delta <= 0.0
            ):
                ignored_unrelated_count += 1
                continue
            if event.actor_id is None:
                ambiguous_actor_count += 1
                continue
            giver_entity = event.actor_id.value
            target_entity = details.target_id.value
            if giver_entity == target_entity:
                ignored_unrelated_count += 1
                continue
            giver_agent = entity_to_agent.get(giver_entity)
            target_agent = entity_to_agent.get(target_entity)
            if giver_agent is None or target_agent is None:
                ambiguous_actor_count += 1
                continue
            receipts.append(
                PoliticsBenefitReceipt(
                    run_id=stable_run,
                    tick=tick,
                    revision=revision,
                    batch_ordinal=ordinal,
                    event_id=event_id,
                    actor_id=giver_agent,
                    recipient_id=target_agent,
                )
            )
            continue

        if type(details) is Died:
            deceased_entity = details.body_id.value
            deceased_agent = entity_to_agent.get(deceased_entity)
            if deceased_agent is None:
                ambiguous_actor_count += 1
                continue
            receipts.append(
                PoliticsDeathReceipt(
                    run_id=stable_run,
                    tick=tick,
                    revision=revision,
                    batch_ordinal=ordinal,
                    event_id=event_id,
                    actor_id=deceased_agent,
                )
            )
            continue

        ignored_unrelated_count += 1

    receipts.sort(
        key=lambda item: (
            item.tick,
            item.batch_ordinal,
            FAMILY_ORDER[item.family],
            item.event_id,
        )
    )
    return OrganizationPoliticsReceiptBatch(
        run_id=stable_run,
        tick=tick,
        revision=revision,
        receipts=tuple(receipts),
        relay_excluded_count=relay_excluded_count,
        missing_root_count=missing_root_count,
        ambiguous_actor_count=ambiguous_actor_count,
        ignored_unrelated_count=ignored_unrelated_count,
        duplicate_frame_excluded_count=duplicate_frame_excluded_count,
    )
