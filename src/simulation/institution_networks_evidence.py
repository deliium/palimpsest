"""Narrow finalized-boundary facts for institutional-network capture.

Inspect-only DTOs. Simulation projects allowlisted registrations, opaque
owner ledgers, and typed provenance rows. Analysis never imports this module
into world authority; experiments alone convert facts into evidence.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from world.identifiers import require_exact_nonneg_int, require_stable_id

__all__ = [
    "MAX_INSTITUTION_NETWORK_BOUNDARY_ROSTER",
    "MAX_INSTITUTION_NETWORK_BOUNDARY_ROWS",
    "InstitutionNetworkBatchReceipt",
    "InstitutionNetworkBoundaryFacts",
    "InstitutionNetworkCustodyRow",
    "InstitutionNetworkEvidenceError",
    "InstitutionNetworkKnowledgeRow",
    "InstitutionNetworkMandateRow",
    "InstitutionNetworkOwnerLedgerBundle",
    "InstitutionNetworkRegistrationRow",
    "InstitutionNetworkRepositoryRow",
    "count_institution_network_boundary_rows",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "simulation.institution_networks_evidence"
)

MAX_INSTITUTION_NETWORK_BOUNDARY_ROSTER: Final[int] = 128
MAX_INSTITUTION_NETWORK_BOUNDARY_ROWS: Final[int] = 4_096

_ERROR_CODES: Final[frozenset[str]] = frozenset(
    {
        "institution_networks_boundary_invalid_integer",
        "institution_networks_boundary_invalid_token",
        "institution_networks_boundary_invalid_input",
        "institution_networks_boundary_roster_overflow",
        "institution_networks_boundary_row_overflow",
        "institution_networks_boundary_hash_mismatch",
        "institution_networks_boundary_receipt_missing",
    }
)


class InstitutionNetworkEvidenceError(ValueError):
    """Fail-closed boundary projection error with a stable reason code."""

    @property
    def reason_code(self) -> str:
        if not self.args:
            return "institution_networks_boundary_invalid_input"
        return str(self.args[0])


@dataclass(frozen=True, slots=True)
class InstitutionNetworkRegistrationRow:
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
        if type(self.living) is not bool:
            raise InstitutionNetworkEvidenceError(
                "institution_networks_boundary_invalid_input"
            )


@dataclass(frozen=True, slots=True)
class InstitutionNetworkMandateRow:
    """Allowlisted representation mandate row (no raw ledger)."""

    owner_agent_id: str
    representative_entity_id: str
    status: str
    scope_subject: str
    first_tick: int
    last_tick: int

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "owner_agent_id",
            require_stable_id("owner_agent_id", self.owner_agent_id),
        )
        object.__setattr__(
            self,
            "representative_entity_id",
            require_stable_id(
                "representative_entity_id", self.representative_entity_id
            ),
        )
        object.__setattr__(self, "status", require_stable_id("status", self.status))
        object.__setattr__(
            self,
            "scope_subject",
            require_stable_id("scope_subject", self.scope_subject),
        )
        object.__setattr__(
            self, "first_tick", require_exact_nonneg_int("first_tick", self.first_tick)
        )
        object.__setattr__(
            self, "last_tick", require_exact_nonneg_int("last_tick", self.last_tick)
        )


@dataclass(frozen=True, slots=True)
class InstitutionNetworkKnowledgeRow:
    """Allowlisted practical-knowledge provenance for skills projection."""

    owner_agent_id: str
    teacher_agent_id: str
    capability_anchor: str
    teach_occurrence_id: str
    knowledge_entry_id: str
    acquired_tick: int
    active: bool
    recipe_id: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "owner_agent_id",
            require_stable_id("owner_agent_id", self.owner_agent_id),
        )
        object.__setattr__(
            self,
            "teacher_agent_id",
            require_stable_id("teacher_agent_id", self.teacher_agent_id),
        )
        object.__setattr__(
            self,
            "capability_anchor",
            require_stable_id("capability_anchor", self.capability_anchor),
        )
        object.__setattr__(
            self,
            "teach_occurrence_id",
            require_stable_id("teach_occurrence_id", self.teach_occurrence_id),
        )
        object.__setattr__(
            self,
            "knowledge_entry_id",
            require_stable_id("knowledge_entry_id", self.knowledge_entry_id),
        )
        object.__setattr__(
            self,
            "acquired_tick",
            require_exact_nonneg_int("acquired_tick", self.acquired_tick),
        )
        if type(self.active) is not bool:
            raise InstitutionNetworkEvidenceError(
                "institution_networks_boundary_invalid_input"
            )
        if self.recipe_id is not None:
            object.__setattr__(
                self, "recipe_id", require_stable_id("recipe_id", self.recipe_id)
            )


@dataclass(frozen=True, slots=True)
class InstitutionNetworkCustodyRow:
    """Matched custody fact for controlled-trial checkpoints only."""

    entity_id: str
    holder_entity_id: str
    kind: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "entity_id", require_stable_id("entity_id", self.entity_id)
        )
        object.__setattr__(
            self,
            "holder_entity_id",
            require_stable_id("holder_entity_id", self.holder_entity_id),
        )
        object.__setattr__(self, "kind", require_stable_id("kind", self.kind))


@dataclass(frozen=True, slots=True)
class InstitutionNetworkRepositoryRow:
    """Matched repository membership for controlled-trial checkpoints only."""

    repository_id: str
    member_id: str
    kind: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "repository_id",
            require_stable_id("repository_id", self.repository_id),
        )
        object.__setattr__(
            self, "member_id", require_stable_id("member_id", self.member_id)
        )
        object.__setattr__(self, "kind", require_stable_id("kind", self.kind))


@dataclass(frozen=True, slots=True)
class InstitutionNetworkOwnerLedgerBundle:
    """Opaque owner ledgers retained for experiments harvest only."""

    agent_id: str
    organization_concepts: object | None
    organization_operations: object | None
    representation: object | None
    practical_knowledge: object | None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "agent_id", require_stable_id("agent_id", self.agent_id)
        )


@dataclass(frozen=True, slots=True)
class InstitutionNetworkBatchReceipt:
    """Cross-check metadata for the preceding finalized occurrence."""

    occurrence_tick: int
    resulting_revision: int
    event_count: int
    attempt_id: str | None
    run_id: str
    occurrence_id: str | None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "occurrence_tick",
            require_exact_nonneg_int("occurrence_tick", self.occurrence_tick),
        )
        object.__setattr__(
            self,
            "resulting_revision",
            require_exact_nonneg_int("resulting_revision", self.resulting_revision),
        )
        object.__setattr__(
            self,
            "event_count",
            require_exact_nonneg_int("event_count", self.event_count),
        )
        object.__setattr__(self, "run_id", require_stable_id("run_id", self.run_id))
        if self.attempt_id is not None:
            object.__setattr__(
                self, "attempt_id", require_stable_id("attempt_id", self.attempt_id)
            )
        if self.occurrence_id is not None:
            object.__setattr__(
                self,
                "occurrence_id",
                require_stable_id("occurrence_id", self.occurrence_id),
            )


@dataclass(frozen=True, slots=True)
class InstitutionNetworkBoundaryFacts:
    """Sanitized boundary witness for one finalized institutional capture sample."""

    run_id: str
    config_fingerprint: str
    boundary_tick: int
    revision: int
    body_projection_hash: str | None
    history_length: int
    registrations: tuple[InstitutionNetworkRegistrationRow, ...]
    owner_ledgers: tuple[InstitutionNetworkOwnerLedgerBundle, ...]
    mandates: tuple[InstitutionNetworkMandateRow, ...]
    knowledge: tuple[InstitutionNetworkKnowledgeRow, ...]
    custody: tuple[InstitutionNetworkCustodyRow, ...] = ()
    repositories: tuple[InstitutionNetworkRepositoryRow, ...] = ()
    batch_receipt: InstitutionNetworkBatchReceipt | None = None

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
        if self.body_projection_hash is not None:
            object.__setattr__(
                self,
                "body_projection_hash",
                require_stable_id("body_projection_hash", self.body_projection_hash),
            )
        object.__setattr__(
            self,
            "history_length",
            require_exact_nonneg_int("history_length", self.history_length),
        )
        if type(self.registrations) is not tuple:
            raise InstitutionNetworkEvidenceError(
                "institution_networks_boundary_invalid_input"
            )
        if type(self.owner_ledgers) is not tuple:
            raise InstitutionNetworkEvidenceError(
                "institution_networks_boundary_invalid_input"
            )
        if type(self.mandates) is not tuple:
            raise InstitutionNetworkEvidenceError(
                "institution_networks_boundary_invalid_input"
            )
        if type(self.knowledge) is not tuple:
            raise InstitutionNetworkEvidenceError(
                "institution_networks_boundary_invalid_input"
            )
        if type(self.custody) is not tuple:
            raise InstitutionNetworkEvidenceError(
                "institution_networks_boundary_invalid_input"
            )
        if type(self.repositories) is not tuple:
            raise InstitutionNetworkEvidenceError(
                "institution_networks_boundary_invalid_input"
            )
        if len(self.registrations) > MAX_INSTITUTION_NETWORK_BOUNDARY_ROSTER:
            raise InstitutionNetworkEvidenceError(
                "institution_networks_boundary_roster_overflow"
            )


def count_institution_network_boundary_rows(
    *,
    registrations: Sequence[InstitutionNetworkRegistrationRow],
    mandates: Sequence[InstitutionNetworkMandateRow],
    knowledge: Sequence[InstitutionNetworkKnowledgeRow],
    custody: Sequence[InstitutionNetworkCustodyRow] = (),
    repositories: Sequence[InstitutionNetworkRepositoryRow] = (),
) -> int:
    """Count retained boundary rows against the frame budget."""

    return (
        len(registrations)
        + len(mandates)
        + len(knowledge)
        + len(custody)
        + len(repositories)
    )
