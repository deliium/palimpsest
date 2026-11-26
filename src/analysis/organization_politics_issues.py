"""Classify exact organization-politics disagreements from sealed receipts.

Pure analysis over finalized ``OrganizationPoliticsBoundary`` facts. Does not
import experiments. Logging emits DEBUG counts only; never claim content.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final, Literal

from analysis.offices import OfficeSnapshotRow, align_office_roles
from analysis.organization_detection import (
    detect_organization_candidates_with_contributors,
)
from analysis.organization_evidence import OrganizationWindowEvidence
from analysis.organization_identity import assign_organization_identities
from analysis.organizations import (
    OrganizationConceptRow,
    OrganizationHarvestRows,
    OrganizationIdentityRow,
    OrganizationMemberRow,
    OrganizationOwnerRow,
    OrganizationProcedureRow,
    OrganizationResourceRow,
    OrganizationRoleRow,
)
from simulation.organization_politics_evidence import (
    OrganizationPoliticsBoundary,
    PoliticsAgencyDeclarationReceipt,
    PoliticsBenefitReceipt,
    PoliticsDeathReceipt,
    PoliticsOfficeRow,
    PoliticsOperationDeclarationReceipt,
    PoliticsReceipt,
    PoliticsRegistrationRow,
    PoliticsScopeRow,
)
from world.identifiers import require_exact_nonneg_int, require_stable_id

__all__ = [
    "ANALYSIS_WORK_BUDGET",
    "MAX_CANDIDATE_PEOPLE",
    "MAX_OPENING_CONTRIBUTIONS",
    "MAX_SCOPED_RECEIPTS",
    "ORGANIZATION_POLITICS_WINDOW_TICKS",
    "OrganizationPoliticsCalculatorInputs",
    "OrganizationPoliticsClassification",
    "OrganizationPoliticsHelpAttribution",
    "PoliticsCoverageReason",
    "PoliticsCoverageRow",
    "PoliticsHelpRow",
    "PoliticsIssueKind",
    "PoliticsIssueRow",
    "PoliticsPositionRow",
    "adapt_politics_boundaries",
    "adapt_politics_scope_to_harvest",
    "attribute_organization_politics_help",
    "classify_organization_politics",
    "derive_politics_issue_id",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "analysis.organization_politics_issues"
)

ORGANIZATION_POLITICS_WINDOW_TICKS: Final[int] = 32
ANALYSIS_WORK_BUDGET: Final[int] = 1_000_000
MAX_OPENING_CONTRIBUTIONS: Final[int] = 128
MAX_CANDIDATE_PEOPLE: Final[int] = 128
MAX_SCOPED_RECEIPTS: Final[int] = 512

_OP_REF_NAMESPACE: Final[str] = "palimpsest.organization.operation-ref.v1"
_OP_REF_HEX: Final[int] = 16
_HEX: Final[frozenset[str]] = frozenset("0123456789abcdef")

PoliticsIssueKind = Literal[
    "competing_proposals",
    "role_competition",
    "resource_dispute",
    "succession_dispute",
    "procedural_conflict",
]

PoliticsCoverageReason = Literal[
    "ambiguous_organization",
    "unresolved_anchor",
    "unresolved_revision",
    "shared_or_relayed_root",
    "pruned_context",
    "insufficient_evidence",
    "analysis_work_limit",
]

_ISSUE_KINDS: Final[tuple[PoliticsIssueKind, ...]] = (
    "competing_proposals",
    "role_competition",
    "resource_dispute",
    "succession_dispute",
    "procedural_conflict",
)


class OrganizationPoliticsAnalysisError(ValueError):
    """Fail-closed analysis error; messages are stable codes only."""

    def __init__(self, reason_code: str) -> None:
        self.reason_code = require_stable_id("reason_code", reason_code)
        super().__init__(reason_code)


def _operation_ref(value: str, *, namespace: str) -> str:
    """Mirror cognition ``organization_operation_ref`` without importing agents."""

    if namespace not in {"target", "anchor", "role_signature", "decision_content"}:
        raise OrganizationPoliticsAnalysisError("organization_politics_invalid_ref")
    return hashlib.sha256(
        "\x1f".join((_OP_REF_NAMESPACE, namespace, value)).encode("utf-8")
    ).hexdigest()[:_OP_REF_HEX]


def _as_digest(value: str) -> str:
    if len(value) == _OP_REF_HEX and all(char in _HEX for char in value):
        return value
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:_OP_REF_HEX]


def _encode_comparison_key(parts: Sequence[object]) -> tuple[str, ...]:
    encoded: list[str] = []
    for part in parts:
        if part is None:
            encoded.append("")
        elif isinstance(part, tuple):
            encoded.append("|".join(str(item) for item in part))
        else:
            encoded.append(str(part))
    return tuple(encoded)


def derive_politics_issue_id(
    *,
    run_id: str,
    organization_id: str,
    window_start: int,
    kind: str,
    comparison_key: Sequence[str],
) -> str:
    """Full lowercase SHA-256 of the canonical issue identity tuple."""

    payload = json.dumps(
        {
            "run_id": require_stable_id("run_id", run_id),
            "organization_id": require_stable_id("organization_id", organization_id),
            "window_start": require_exact_nonneg_int("window_start", window_start),
            "kind": require_stable_id("kind", kind),
            "comparison_key": list(comparison_key),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class PoliticsIssueRow:
    """One collapsed disagreement finding inside an organization window."""

    issue_id: str
    organization_id: str
    window_start: int
    kind: PoliticsIssueKind
    comparison_key: tuple[str, ...]
    first_tick: int
    last_tick: int
    witness_refs: tuple[tuple[str, str], ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "issue_id", require_stable_id("issue_id", self.issue_id)
        )
        if len(self.issue_id) != 64 or any(char not in _HEX for char in self.issue_id):
            raise OrganizationPoliticsAnalysisError("organization_politics_invalid_id")
        object.__setattr__(
            self,
            "organization_id",
            require_stable_id("organization_id", self.organization_id),
        )
        object.__setattr__(
            self,
            "window_start",
            require_exact_nonneg_int("window_start", self.window_start),
        )
        if self.kind not in _ISSUE_KINDS:
            raise OrganizationPoliticsAnalysisError(
                "organization_politics_invalid_kind"
            )
        object.__setattr__(
            self,
            "first_tick",
            require_exact_nonneg_int("first_tick", self.first_tick),
        )
        object.__setattr__(
            self, "last_tick", require_exact_nonneg_int("last_tick", self.last_tick)
        )
        if self.last_tick < self.first_tick:
            raise OrganizationPoliticsAnalysisError(
                "organization_politics_invalid_tick"
            )
        refs = tuple(
            (
                require_stable_id("event_id", event_id),
                require_stable_id("family", family),
            )
            for event_id, family in self.witness_refs
        )
        object.__setattr__(self, "witness_refs", refs)
        object.__setattr__(self, "comparison_key", tuple(self.comparison_key))


@dataclass(frozen=True, slots=True)
class PoliticsPositionRow:
    """Effective current-revision declaration position at a window end."""

    organization_id: str
    window_start: int
    actor_id: str
    proposal_ref: str
    proposal_revision: int
    stance: str
    event_id: str
    tick: int

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "organization_id",
            require_stable_id("organization_id", self.organization_id),
        )
        object.__setattr__(
            self,
            "window_start",
            require_exact_nonneg_int("window_start", self.window_start),
        )
        object.__setattr__(
            self, "actor_id", require_stable_id("actor_id", self.actor_id)
        )
        object.__setattr__(
            self,
            "proposal_ref",
            require_stable_id("proposal_ref", self.proposal_ref),
        )
        object.__setattr__(
            self,
            "proposal_revision",
            require_exact_nonneg_int("proposal_revision", self.proposal_revision),
        )
        object.__setattr__(self, "stance", require_stable_id("stance", self.stance))
        object.__setattr__(
            self, "event_id", require_stable_id("event_id", self.event_id)
        )
        object.__setattr__(self, "tick", require_exact_nonneg_int("tick", self.tick))


@dataclass(frozen=True, slots=True)
class PoliticsHelpRow:
    """One org-qualified positive Helped receipt inside a covered window."""

    organization_id: str
    window_start: int
    giver_id: str
    recipient_id: str
    event_id: str
    tick: int

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "organization_id",
            require_stable_id("organization_id", self.organization_id),
        )
        object.__setattr__(
            self,
            "window_start",
            require_exact_nonneg_int("window_start", self.window_start),
        )
        object.__setattr__(
            self, "giver_id", require_stable_id("giver_id", self.giver_id)
        )
        object.__setattr__(
            self,
            "recipient_id",
            require_stable_id("recipient_id", self.recipient_id),
        )
        object.__setattr__(
            self, "event_id", require_stable_id("event_id", self.event_id)
        )
        object.__setattr__(self, "tick", require_exact_nonneg_int("tick", self.tick))
        if self.giver_id == self.recipient_id:
            raise OrganizationPoliticsAnalysisError(
                "organization_politics_invalid_help"
            )


@dataclass(frozen=True, slots=True)
class OrganizationPoliticsHelpAttribution:
    """Sorted help rows plus closed exclusion denominators for faction inputs."""

    help_rows: tuple[PoliticsHelpRow, ...] = ()
    coverage: tuple[PoliticsCoverageRow, ...] = ()
    report_error: str | None = None


@dataclass(frozen=True, slots=True)
class PoliticsCoverageRow:
    """Closed denominator / exclusion count for one kind and reason."""

    window_start: int
    kind: str
    reason: PoliticsCoverageReason
    count: int
    organization_id: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "window_start",
            require_exact_nonneg_int("window_start", self.window_start),
        )
        object.__setattr__(self, "kind", require_stable_id("kind", self.kind))
        object.__setattr__(
            self, "reason", require_stable_id("reason", self.reason)
        )
        object.__setattr__(
            self, "count", require_exact_nonneg_int("count", self.count)
        )
        if self.organization_id is not None:
            object.__setattr__(
                self,
                "organization_id",
                require_stable_id("organization_id", self.organization_id),
            )


@dataclass(frozen=True, slots=True)
class OrganizationPoliticsCalculatorInputs:
    """Analysis-side sealed boundary inputs; no experiments import."""

    run_id: str
    boundaries: tuple[OrganizationPoliticsBoundary, ...]
    ticks_committed: int
    uncovered_tail_ticks: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", require_stable_id("run_id", self.run_id))
        object.__setattr__(
            self,
            "ticks_committed",
            require_exact_nonneg_int("ticks_committed", self.ticks_committed),
        )
        object.__setattr__(
            self,
            "uncovered_tail_ticks",
            require_exact_nonneg_int(
                "uncovered_tail_ticks", self.uncovered_tail_ticks
            ),
        )
        object.__setattr__(self, "boundaries", tuple(self.boundaries))


@dataclass(frozen=True, slots=True)
class OrganizationPoliticsClassification:
    """Sorted issue rows, window-end positions, and coverage denominators."""

    issues: tuple[PoliticsIssueRow, ...] = ()
    positions: tuple[PoliticsPositionRow, ...] = ()
    coverage: tuple[PoliticsCoverageRow, ...] = ()
    report_error: str | None = None


def adapt_politics_boundaries(
    *,
    run_id: str,
    boundaries: Sequence[OrganizationPoliticsBoundary],
    ticks_committed: int,
    uncovered_tail_ticks: int = 0,
) -> OrganizationPoliticsCalculatorInputs:
    """Thin adapter from sealed simulation DTOs into calculator inputs."""

    return OrganizationPoliticsCalculatorInputs(
        run_id=run_id,
        boundaries=tuple(boundaries),
        ticks_committed=ticks_committed,
        uncovered_tail_ticks=uncovered_tail_ticks,
    )


def adapt_politics_scope_to_harvest(
    scope_rows: Sequence[PoliticsScopeRow],
    offices: Sequence[PoliticsOfficeRow],
) -> tuple[OrganizationHarvestRows, ...]:
    """Map opening-boundary scope facts into organization harvest rows."""

    offices_by_owner: dict[str, list[PoliticsOfficeRow]] = defaultdict(list)
    for office in offices:
        offices_by_owner[office.owner_agent_id].append(office)
    by_owner: dict[str, list[PoliticsScopeRow]] = defaultdict(list)
    for row in scope_rows:
        by_owner[row.owner_agent_id].append(row)
    harvest: list[OrganizationHarvestRows] = []
    for owner_id in sorted(by_owner):
        concepts: list[OrganizationConceptRow] = []
        members: list[OrganizationMemberRow] = []
        roles: list[OrganizationRoleRow] = []
        resources: list[OrganizationResourceRow] = []
        procedures: list[OrganizationProcedureRow] = []
        identities: list[OrganizationIdentityRow] = []
        owner_offices = {
            office.office_id: office for office in offices_by_owner.get(owner_id, ())
        }
        for scope in sorted(by_owner[owner_id], key=lambda item: item.concept_id):
            concepts.append(
                OrganizationConceptRow(
                    owner_id=owner_id,
                    organization_id=scope.concept_id,
                    creation_tick=scope.first_tick,
                    status=scope.status,
                    temporal_scope="ongoing",
                    strength=1.0,
                    member_evidence_count=len(scope.member_ids),
                    structural_channel_count=len(scope.role_office_ids)
                    + len(scope.procedure_anchor_refs)
                    + len(scope.physical_target_refs),
                    first_tick=scope.first_tick,
                    last_tick=scope.last_tick,
                    predecessor_ids=(),
                    structural_signature=scope.structural_signature,
                )
            )
            for member_id in scope.member_ids:
                members.append(
                    OrganizationMemberRow(
                        owner_id=owner_id,
                        organization_id=scope.concept_id,
                        member_id=member_id,
                        status="explicit",
                        basis="claim",
                        temporal_scope="ongoing",
                        first_tick=scope.first_tick,
                        last_tick=scope.last_tick,
                        expires_tick=None,
                        strength=1.0,
                        channels=("organization",),
                        independently_evidenced=True,
                    )
                )
            for office_id in scope.role_office_ids:
                matched_office = owner_offices.get(office_id)
                roles.append(
                    OrganizationRoleRow(
                        owner_id=owner_id,
                        organization_id=scope.concept_id,
                        office_id=office_id,
                        function=(
                            matched_office.function
                            if matched_office is not None
                            else "unknown"
                        ),
                        context_key=(
                            matched_office.context_key
                            if matched_office is not None
                            else "unknown"
                        ),
                        occupant_ids=(),
                        status=(
                            matched_office.recognized_status
                            if matched_office is not None
                            else "unknown"
                        ),
                        first_tick=scope.first_tick,
                        last_tick=scope.last_tick,
                    )
                )
            for anchor in scope.physical_target_refs:
                resources.append(
                    OrganizationResourceRow(
                        owner_id=owner_id,
                        organization_id=scope.concept_id,
                        resource_kind="item",
                        anchor_id=anchor,
                        access_belief="known",
                        first_tick=scope.first_tick,
                        last_tick=scope.last_tick,
                    )
                )
            for anchor in scope.procedure_anchor_refs:
                procedures.append(
                    OrganizationProcedureRow(
                        owner_id=owner_id,
                        organization_id=scope.concept_id,
                        procedure_kind="artifact",
                        anchor_id=anchor,
                        recurrence=0,
                        status="recognized",
                        first_tick=scope.first_tick,
                        last_tick=scope.last_tick,
                    )
                )
            if scope.label_token_digest is not None:
                identities.append(
                    OrganizationIdentityRow(
                        owner_id=owner_id,
                        organization_id=scope.concept_id,
                        label_token=scope.label_token_digest,
                        conceptualization="named",
                        stance="member",
                        first_tick=scope.first_tick,
                        last_tick=scope.last_tick,
                    )
                )
        harvest.append(
            OrganizationHarvestRows(
                owner=OrganizationOwnerRow(
                    owner_id=owner_id,
                    concept_count=len(concepts),
                    lineage_count=0,
                    notices=(),
                    policy_version="organization-politics.v1",
                ),
                concepts=tuple(concepts),
                members=tuple(members),
                roles=tuple(roles),
                resources=tuple(resources),
                procedures=tuple(procedures),
                identities=tuple(identities),
            )
        )
    return tuple(harvest)


@dataclass
class _WorkBudget:
    remaining: int
    exhausted: bool = False

    def debit(self, amount: int = 1) -> bool:
        if self.exhausted:
            return False
        if amount < 0:
            raise OrganizationPoliticsAnalysisError(
                "organization_politics_invalid_budget"
            )
        if self.remaining < amount:
            self.remaining = 0
            self.exhausted = True
            return False
        self.remaining -= amount
        return True


@dataclass
class _CoverageCounter:
    counts: dict[tuple[int, str, str, str | None], int] = field(default_factory=dict)

    def add(
        self,
        *,
        window_start: int,
        kind: str,
        reason: PoliticsCoverageReason,
        organization_id: str | None = None,
        amount: int = 1,
    ) -> None:
        key = (window_start, kind, reason, organization_id)
        self.counts[key] = self.counts.get(key, 0) + amount

    def rows(self) -> tuple[PoliticsCoverageRow, ...]:
        items = [
            PoliticsCoverageRow(
                window_start=window_start,
                kind=kind,
                reason=reason,  # type: ignore[arg-type]
                count=count,
                organization_id=organization_id,
            )
            for (
                window_start,
                kind,
                reason,
                organization_id,
            ), count in self.counts.items()
            if count > 0
        ]
        items.sort(
            key=lambda row: (
                row.window_start,
                row.kind,
                row.reason,
                row.organization_id or "",
            )
        )
        return tuple(items)


@dataclass(frozen=True, slots=True)
class _OrgBinding:
    organization_id: str
    candidate_key: str
    member_ids: frozenset[str]
    contributor_concepts: frozenset[tuple[str, str]]
    role_office_ids: frozenset[str]
    procedure_refs: frozenset[str]
    resource_refs: frozenset[str]
    label_digests: frozenset[str]


@dataclass
class _ProposalState:
    proposer: str
    domain: str | None
    target_ref: str | None
    procedure_ref: str | None
    terms_ref: str | None
    revision: int
    open: bool
    open_event: str
    open_tick: int
    open_root: str
    poisoned: bool = False
    withdrawn: bool = False


@dataclass
class _Finding:
    organization_id: str
    window_start: int
    kind: PoliticsIssueKind
    comparison_key: tuple[str, ...]
    first_tick: int
    last_tick: int
    witness_refs: tuple[tuple[str, str], ...]


def _registration_maps(
    registrations: Sequence[PoliticsRegistrationRow],
) -> tuple[dict[str, str], dict[str, str]]:
    entity_to_agent = {row.entity_id: row.agent_id for row in registrations}
    agent_to_entity = {row.agent_id: row.entity_id for row in registrations}
    return entity_to_agent, agent_to_entity


def _person_tokens(
    person: str, entity_to_agent: Mapping[str, str], agent_to_entity: Mapping[str, str]
) -> set[str]:
    tokens = {person}
    if person in entity_to_agent:
        tokens.add(entity_to_agent[person])
    if person in agent_to_entity:
        tokens.add(agent_to_entity[person])
    return tokens


def _canonical_agent(
    person: str, entity_to_agent: Mapping[str, str]
) -> str:
    return entity_to_agent.get(person, person)


def _member_hit(
    person: str,
    members: Iterable[str],
    entity_to_agent: Mapping[str, str],
    agent_to_entity: Mapping[str, str],
) -> bool:
    member_set = set(members)
    return bool(_person_tokens(person, entity_to_agent, agent_to_entity) & member_set)


def _lane_presence(
    harvest: Sequence[OrganizationHarvestRows],
) -> tuple[tuple[str, bool], ...]:
    presence = {
        "roles": False,
        "goals": False,
        "resources": False,
        "procedures": False,
        "records": False,
        "commitments": False,
        "identities": False,
    }
    for owner in harvest:
        for family in presence:
            if getattr(owner, family):
                presence[family] = True
    return tuple(sorted(presence.items()))


def _opening_window_evidence(
    *,
    window_index: int,
    start: int,
    stop: int,
    boundary: OrganizationPoliticsBoundary,
) -> tuple[OrganizationWindowEvidence | None, int]:
    harvest = adapt_politics_scope_to_harvest(boundary.scope_rows, boundary.offices)
    contributions = sum(len(owner.concepts) for owner in harvest)
    if contributions > MAX_OPENING_CONTRIBUTIONS:
        return None, contributions
    known: set[str] = set()
    for owner in harvest:
        known.update(member.member_id for member in owner.members)
    return (
        OrganizationWindowEvidence(
            window_index=window_index,
            start_tick=start,
            end_tick=stop - 1,
            owner_rows=harvest,
            known_person_ids=tuple(sorted(known)),
            lane_presence=_lane_presence(harvest),
        ),
        contributions,
    )


def _bindings_for_window(
    *,
    window_index: int,
    evidence: OrganizationWindowEvidence,
    opening: OrganizationPoliticsBoundary,
    budget: _WorkBudget,
    coverage: _CoverageCounter,
    window_start: int,
) -> dict[str, _OrgBinding] | None:
    contributions = sum(len(owner.concepts) for owner in evidence.owner_rows)
    # Debit pairwise contribution comparisons that detection will perform.
    pair_count = contributions * (contributions - 1) // 2
    if pair_count and not budget.debit(max(pair_count, 1)):
        coverage.add(
            window_start=window_start,
            kind="all",
            reason="analysis_work_limit",
            amount=1,
        )
        return None
    attribution = detect_organization_candidates_with_contributors((evidence,))
    if budget.exhausted:
        return None
    assignment = assign_organization_identities(attribution.result)
    candidate_to_org = dict(assignment.candidate_ids)
    contributors_by_key: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for w_index, candidate_key, owner_id, concept_id in attribution.contributors:
        if w_index != window_index:
            continue
        contributors_by_key[candidate_key].add((owner_id, concept_id))
    offices_by_concept: dict[tuple[str, str], set[str]] = defaultdict(set)
    procedures_by_concept: dict[tuple[str, str], set[str]] = defaultdict(set)
    resources_by_concept: dict[tuple[str, str], set[str]] = defaultdict(set)
    labels_by_concept: dict[tuple[str, str], set[str]] = defaultdict(set)
    for scope in opening.scope_rows:
        key = (scope.owner_agent_id, scope.concept_id)
        offices_by_concept[key].update(scope.role_office_ids)
        procedures_by_concept[key].update(scope.procedure_anchor_refs)
        resources_by_concept[key].update(scope.physical_target_refs)
        if scope.label_token_digest is not None:
            labels_by_concept[key].add(scope.label_token_digest)
    bindings: dict[str, _OrgBinding] = {}
    for candidate in attribution.result.candidates:
        if candidate.window_index != window_index:
            continue
        if len(candidate.member_ids) > MAX_CANDIDATE_PEOPLE:
            coverage.add(
                window_start=window_start,
                kind="all",
                reason="analysis_work_limit",
                amount=1,
            )
            continue
        org_id = candidate_to_org.get(candidate.candidate_key)
        if org_id is None:
            continue
        contrib = contributors_by_key.get(candidate.candidate_key, set())
        role_ids: set[str] = set()
        proc_refs: set[str] = set()
        res_refs: set[str] = set()
        labels: set[str] = set()
        for owner_id, concept_id in contrib:
            key = (owner_id, concept_id)
            role_ids.update(offices_by_concept.get(key, ()))
            proc_refs.update(procedures_by_concept.get(key, ()))
            res_refs.update(resources_by_concept.get(key, ()))
            labels.update(labels_by_concept.get(key, ()))
            labels.update(candidate.identity_tokens)
        bindings[org_id] = _OrgBinding(
            organization_id=org_id,
            candidate_key=candidate.candidate_key,
            member_ids=frozenset(candidate.member_ids),
            contributor_concepts=frozenset(contrib),
            role_office_ids=frozenset(role_ids),
            procedure_refs=frozenset(proc_refs),
            resource_refs=frozenset(res_refs),
            label_digests=frozenset(labels),
        )
    return bindings


def _scope_index(
    boundary: OrganizationPoliticsBoundary | None,
) -> dict[tuple[str, str], PoliticsScopeRow]:
    if boundary is None:
        return {}
    return {(row.owner_agent_id, row.concept_id): row for row in boundary.scope_rows}


def _label_concepts_for_owner(
    boundary: OrganizationPoliticsBoundary | None,
    owner_id: str,
    digest: str,
) -> set[str]:
    if boundary is None:
        return set()
    matched = {
        row.concept_id
        for row in boundary.scope_rows
        if row.owner_agent_id == owner_id and row.label_token_digest == digest
    }
    return matched


def _qualify_actor(
    *,
    actor_id: str,
    recipient_id: str,
    label_digest: str | None,
    bindings: Mapping[str, _OrgBinding],
    preceding: OrganizationPoliticsBoundary | None,
    entity_to_agent: Mapping[str, str],
    agent_to_entity: Mapping[str, str],
    coverage: _CoverageCounter,
    window_start: int,
    kind: str,
) -> str | None:
    if preceding is None:
        coverage.add(
            window_start=window_start,
            kind=kind,
            reason="pruned_context",
        )
        return None
    scope_map = _scope_index(preceding)
    hits: set[str] = set()
    for org_id, binding in bindings.items():
        live_concepts = {
            (owner_id, concept_id)
            for owner_id, concept_id in binding.contributor_concepts
            if (owner_id, concept_id) in scope_map
            and _member_hit(
                actor_id,
                scope_map[(owner_id, concept_id)].member_ids,
                entity_to_agent,
                agent_to_entity,
            )
        }
        if not live_concepts:
            continue
        if label_digest is not None:
            label_concepts = _label_concepts_for_owner(
                preceding, recipient_id, label_digest
            )
            if not label_concepts:
                coverage.add(
                    window_start=window_start,
                    kind=kind,
                    reason="unresolved_anchor",
                )
                continue
            if len(label_concepts) != 1:
                coverage.add(
                    window_start=window_start,
                    kind=kind,
                    reason="ambiguous_organization",
                )
                continue
            concept_id = next(iter(label_concepts))
            if not any(
                owner_id == recipient_id and cid == concept_id
                for owner_id, cid in live_concepts
            ) and not any(cid == concept_id for _, cid in live_concepts):
                # Require the digest to resolve uniquely into a contributing concept.
                overlapping = {
                    cid for _, cid in live_concepts if cid in label_concepts
                }
                if len(overlapping) != 1:
                    coverage.add(
                        window_start=window_start,
                        kind=kind,
                        reason="ambiguous_organization",
                    )
                    continue
            else:
                overlapping = {concept_id}
            if not overlapping:
                continue
        hits.add(org_id)
    if len(hits) == 1:
        return next(iter(hits))
    if len(hits) > 1:
        coverage.add(
            window_start=window_start,
            kind=kind,
            reason="ambiguous_organization",
        )
    else:
        coverage.add(
            window_start=window_start,
            kind=kind,
            reason="insufficient_evidence",
        )
    return None


def _office_rows_for_org(
    *,
    binding: _OrgBinding,
    boundary: OrganizationPoliticsBoundary,
) -> list[OfficeSnapshotRow]:
    rows: list[OfficeSnapshotRow] = []
    for office in boundary.offices:
        if office.office_id not in binding.role_office_ids:
            continue
        if office.linked_concept_id is not None:
            linked = {
                concept_id for _, concept_id in binding.contributor_concepts
            }
            if office.linked_concept_id not in linked and office.office_id not in (
                binding.role_office_ids
            ):
                continue
        rows.append(
            OfficeSnapshotRow(
                owner_id=office.owner_agent_id,
                office_id=office.office_id,
                function=office.function,
                context_key=_as_digest(office.context_key),
                status=office.recognized_status,
                first_tick=0,
                last_tick=0,
            )
        )
    return rows


def _resolve_office(
    *,
    authority_ref: str | None,
    binding: _OrgBinding,
    boundary: OrganizationPoliticsBoundary,
) -> tuple[str | None, str | None]:
    """Return (aligned_role_key, office_id) or (None, None) when unresolved."""

    if authority_ref is None:
        return None, None
    matched = [
        office
        for office in boundary.offices
        if office.office_id in binding.role_office_ids
        and (
            office.role_ref_office_id == authority_ref
            or office.role_ref_signature == authority_ref
        )
    ]
    if not matched:
        return None, None
    snapshots = _office_rows_for_org(binding=binding, boundary=boundary)
    alignments = {
        item.alignment_key: item
        for item in align_office_roles(snapshots)
        if not item.ambiguous
    }
    keys: set[str] = set()
    office_ids: set[str] = set()
    for office in matched:
        snap = OfficeSnapshotRow(
            owner_id=office.owner_agent_id,
            office_id=office.office_id,
            function=office.function,
            context_key=_as_digest(office.context_key),
            status=office.recognized_status,
            first_tick=0,
            last_tick=0,
        )
        key = snap.alignment_key
        if key not in alignments:
            continue
        keys.add(key)
        office_ids.add(office.office_id)
    if len(keys) != 1 or not office_ids:
        return None, None
    return next(iter(keys)), sorted(office_ids)[0]


def _resolve_person_ref(
    target_ref: str | None,
    *,
    attributed: Iterable[str],
    entity_to_agent: Mapping[str, str],
    agent_to_entity: Mapping[str, str],
) -> str | None:
    if target_ref is None:
        return None
    hits: set[str] = set()
    for person in attributed:
        for token in _person_tokens(person, entity_to_agent, agent_to_entity):
            if _operation_ref(token, namespace="target") == target_ref:
                hits.add(_canonical_agent(person, entity_to_agent))
    if len(hits) == 1:
        return next(iter(hits))
    return None


def _collapse_findings(findings: list[_Finding]) -> list[_Finding]:
    best: dict[tuple[str, int, str, tuple[str, ...]], _Finding] = {}
    for finding in findings:
        key = (
            finding.organization_id,
            finding.window_start,
            finding.kind,
            finding.comparison_key,
        )
        existing = best.get(key)
        if existing is None:
            best[key] = finding
            continue
        if finding.first_tick < existing.first_tick or (
            finding.first_tick == existing.first_tick
            and finding.witness_refs < existing.witness_refs
        ):
            best[key] = _Finding(
                organization_id=finding.organization_id,
                window_start=finding.window_start,
                kind=finding.kind,
                comparison_key=finding.comparison_key,
                first_tick=finding.first_tick,
                last_tick=max(existing.last_tick, finding.last_tick),
                witness_refs=finding.witness_refs,
            )
        else:
            best[key] = _Finding(
                organization_id=existing.organization_id,
                window_start=existing.window_start,
                kind=existing.kind,
                comparison_key=existing.comparison_key,
                first_tick=existing.first_tick,
                last_tick=max(existing.last_tick, finding.last_tick),
                witness_refs=existing.witness_refs,
            )
    return list(best.values())


def classify_organization_politics(
    inputs: OrganizationPoliticsCalculatorInputs,
    *,
    work_budget: int = ANALYSIS_WORK_BUDGET,
) -> OrganizationPoliticsClassification:
    """Classify exact disagreements inside sealed 32-tick organization windows."""

    if type(inputs) is not OrganizationPoliticsCalculatorInputs:
        raise OrganizationPoliticsAnalysisError("organization_politics_invalid_input")
    budget = _WorkBudget(remaining=require_exact_nonneg_int("work_budget", work_budget))
    coverage = _CoverageCounter()
    boundaries = {
        boundary.boundary_tick: boundary for boundary in inputs.boundaries
    }
    covered = inputs.ticks_committed - inputs.uncovered_tail_ticks
    if covered < 0:
        raise OrganizationPoliticsAnalysisError("organization_politics_invalid_input")
    window_count = covered // ORGANIZATION_POLITICS_WINDOW_TICKS
    findings: list[_Finding] = []
    positions: list[PoliticsPositionRow] = []

    for window_index in range(window_count):
        if budget.exhausted:
            break
        start = window_index * ORGANIZATION_POLITICS_WINDOW_TICKS
        stop = start + ORGANIZATION_POLITICS_WINDOW_TICKS
        opening = boundaries.get(start)
        if opening is None:
            coverage.add(
                window_start=start,
                kind="all",
                reason="pruned_context",
            )
            continue
        evidence, contribution_count = _opening_window_evidence(
            window_index=window_index,
            start=start,
            stop=stop,
            boundary=opening,
        )
        if evidence is None:
            coverage.add(
                window_start=start,
                kind="all",
                reason="analysis_work_limit",
                amount=1,
            )
            _LOG.debug(
                "organization_politics_work_limit window_start=%s contributions=%s",
                start,
                contribution_count,
            )
            continue
        bindings = _bindings_for_window(
            window_index=window_index,
            evidence=evidence,
            opening=opening,
            budget=budget,
            coverage=coverage,
            window_start=start,
        )
        if bindings is None:
            if budget.exhausted:
                break
            continue
        if not bindings:
            continue

        entity_to_agent, agent_to_entity = _registration_maps(opening.registrations)
        # Refresh registration maps from later boundaries when present.
        for tick in range(start, stop + 1):
            boundary = boundaries.get(tick)
            if boundary is None:
                continue
            e2a, a2e = _registration_maps(boundary.registrations)
            entity_to_agent.update(e2a)
            agent_to_entity.update(a2e)

        receipts: list[PoliticsReceipt] = []
        for tick in range(start, stop):
            boundary = boundaries.get(tick + 1)
            if boundary is None or boundary.batch is None:
                continue
            if boundary.batch.tick != tick:
                coverage.add(
                    window_start=start,
                    kind="all",
                    reason="pruned_context",
                )
                continue
            receipts.extend(boundary.batch.receipts)
        receipts.sort(
            key=lambda item: (item.tick, item.batch_ordinal, item.family, item.event_id)
        )
        if len(receipts) > MAX_SCOPED_RECEIPTS:
            for org_id in bindings:
                coverage.add(
                    window_start=start,
                    kind="all",
                    reason="analysis_work_limit",
                    organization_id=org_id,
                )
            continue

        window_findings, window_positions = _classify_window(
            run_id=inputs.run_id,
            window_start=start,
            window_stop=stop,
            bindings=bindings,
            receipts=receipts,
            boundaries=boundaries,
            opening=opening,
            entity_to_agent=entity_to_agent,
            agent_to_entity=agent_to_entity,
            budget=budget,
            coverage=coverage,
        )
        if budget.exhausted:
            break
        findings.extend(window_findings)
        positions.extend(window_positions)

    if budget.exhausted:
        _LOG.debug(
            "organization_politics_budget_exhausted windows=%s",
            window_count,
        )
        return OrganizationPoliticsClassification(
            report_error="analysis_work_limit"
        )

    collapsed = _collapse_findings(findings)
    issue_rows = [
        PoliticsIssueRow(
            issue_id=derive_politics_issue_id(
                run_id=inputs.run_id,
                organization_id=item.organization_id,
                window_start=item.window_start,
                kind=item.kind,
                comparison_key=item.comparison_key,
            ),
            organization_id=item.organization_id,
            window_start=item.window_start,
            kind=item.kind,
            comparison_key=item.comparison_key,
            first_tick=item.first_tick,
            last_tick=item.last_tick,
            witness_refs=item.witness_refs,
        )
        for item in collapsed
    ]
    issue_rows.sort(
        key=lambda row: (
            row.window_start,
            row.organization_id,
            row.kind,
            row.comparison_key,
            row.issue_id,
        )
    )
    positions.sort(
        key=lambda row: (
            row.window_start,
            row.organization_id,
            row.proposal_ref,
            row.proposal_revision,
            row.actor_id,
        )
    )
    _LOG.debug(
        "organization_politics_classified windows=%s issues=%s positions=%s "
        "coverage=%s",
        window_count,
        len(issue_rows),
        len(positions),
        len(coverage.counts),
    )
    return OrganizationPoliticsClassification(
        issues=tuple(issue_rows),
        positions=tuple(positions),
        coverage=coverage.rows(),
    )


def _qualify_help_pair(
    *,
    giver_id: str,
    recipient_id: str,
    bindings: Mapping[str, _OrgBinding],
    preceding: OrganizationPoliticsBoundary | None,
    entity_to_agent: Mapping[str, str],
    agent_to_entity: Mapping[str, str],
    coverage: _CoverageCounter,
    window_start: int,
) -> str | None:
    """Require both help parties in exactly one live organization candidate."""

    if preceding is None:
        coverage.add(
            window_start=window_start,
            kind="faction_patterns",
            reason="pruned_context",
        )
        return None
    scope_map = _scope_index(preceding)
    hits: set[str] = set()
    for org_id, binding in bindings.items():
        live_members: set[str] = set()
        for owner_id, concept_id in binding.contributor_concepts:
            scope = scope_map.get((owner_id, concept_id))
            if scope is None:
                continue
            live_members.update(scope.member_ids)
        if not live_members:
            continue
        if _member_hit(
            giver_id, live_members, entity_to_agent, agent_to_entity
        ) and _member_hit(
            recipient_id, live_members, entity_to_agent, agent_to_entity
        ):
            hits.add(org_id)
    if len(hits) == 1:
        return next(iter(hits))
    if len(hits) > 1:
        coverage.add(
            window_start=window_start,
            kind="faction_patterns",
            reason="ambiguous_organization",
        )
    else:
        coverage.add(
            window_start=window_start,
            kind="faction_patterns",
            reason="insufficient_evidence",
        )
    return None


def attribute_organization_politics_help(
    inputs: OrganizationPoliticsCalculatorInputs,
    *,
    work_budget: int = ANALYSIS_WORK_BUDGET,
) -> OrganizationPoliticsHelpAttribution:
    """Attribute positive Helped receipts with the same org-scope rules as issues."""

    if type(inputs) is not OrganizationPoliticsCalculatorInputs:
        raise OrganizationPoliticsAnalysisError("organization_politics_invalid_input")
    budget = _WorkBudget(remaining=require_exact_nonneg_int("work_budget", work_budget))
    coverage = _CoverageCounter()
    boundaries = {
        boundary.boundary_tick: boundary for boundary in inputs.boundaries
    }
    covered = inputs.ticks_committed - inputs.uncovered_tail_ticks
    if covered < 0:
        raise OrganizationPoliticsAnalysisError("organization_politics_invalid_input")
    window_count = covered // ORGANIZATION_POLITICS_WINDOW_TICKS
    help_rows: list[PoliticsHelpRow] = []

    for window_index in range(window_count):
        if budget.exhausted:
            break
        start = window_index * ORGANIZATION_POLITICS_WINDOW_TICKS
        stop = start + ORGANIZATION_POLITICS_WINDOW_TICKS
        opening = boundaries.get(start)
        if opening is None:
            coverage.add(
                window_start=start,
                kind="faction_patterns",
                reason="pruned_context",
            )
            continue
        evidence, _contribution_count = _opening_window_evidence(
            window_index=window_index,
            start=start,
            stop=stop,
            boundary=opening,
        )
        if evidence is None:
            coverage.add(
                window_start=start,
                kind="faction_patterns",
                reason="analysis_work_limit",
                amount=1,
            )
            continue
        bindings = _bindings_for_window(
            window_index=window_index,
            evidence=evidence,
            opening=opening,
            budget=budget,
            coverage=coverage,
            window_start=start,
        )
        if bindings is None:
            if budget.exhausted:
                break
            continue
        if not bindings:
            continue

        entity_to_agent, agent_to_entity = _registration_maps(opening.registrations)
        for tick in range(start, stop + 1):
            boundary = boundaries.get(tick)
            if boundary is None:
                continue
            e2a, a2e = _registration_maps(boundary.registrations)
            entity_to_agent.update(e2a)
            agent_to_entity.update(a2e)

        for tick in range(start, stop):
            if budget.exhausted:
                break
            boundary = boundaries.get(tick + 1)
            if boundary is None or boundary.batch is None:
                continue
            if boundary.batch.tick != tick:
                coverage.add(
                    window_start=start,
                    kind="faction_patterns",
                    reason="pruned_context",
                )
                continue
            prior = boundaries.get(tick)
            for receipt in boundary.batch.receipts:
                if type(receipt) is not PoliticsBenefitReceipt:
                    continue
                if not budget.debit():
                    break
                org_id = _qualify_help_pair(
                    giver_id=receipt.actor_id,
                    recipient_id=receipt.recipient_id,
                    bindings=bindings,
                    preceding=prior,
                    entity_to_agent=entity_to_agent,
                    agent_to_entity=agent_to_entity,
                    coverage=coverage,
                    window_start=start,
                )
                if org_id is None:
                    continue
                help_rows.append(
                    PoliticsHelpRow(
                        organization_id=org_id,
                        window_start=start,
                        giver_id=_canonical_agent(receipt.actor_id, entity_to_agent),
                        recipient_id=_canonical_agent(
                            receipt.recipient_id, entity_to_agent
                        ),
                        event_id=receipt.event_id,
                        tick=receipt.tick,
                    )
                )

    if budget.exhausted:
        _LOG.debug(
            "organization_politics_help_budget_exhausted windows=%s",
            window_count,
        )
        return OrganizationPoliticsHelpAttribution(
            report_error="analysis_work_limit"
        )

    help_rows.sort(
        key=lambda row: (
            row.window_start,
            row.organization_id,
            row.tick,
            row.event_id,
            row.giver_id,
            row.recipient_id,
        )
    )
    _LOG.debug(
        "organization_politics_help_attributed windows=%s help=%s coverage=%s",
        window_count,
        len(help_rows),
        len(coverage.counts),
    )
    return OrganizationPoliticsHelpAttribution(
        help_rows=tuple(help_rows),
        coverage=coverage.rows(),
    )


def _classify_window(
    *,
    run_id: str,
    window_start: int,
    window_stop: int,
    bindings: Mapping[str, _OrgBinding],
    receipts: Sequence[PoliticsReceipt],
    boundaries: Mapping[int, OrganizationPoliticsBoundary],
    opening: OrganizationPoliticsBoundary,
    entity_to_agent: Mapping[str, str],
    agent_to_entity: Mapping[str, str],
    budget: _WorkBudget,
    coverage: _CoverageCounter,
) -> tuple[list[_Finding], list[PoliticsPositionRow]]:
    del run_id  # used by caller for issue ids
    proposals: dict[tuple[str, str], _ProposalState] = {}
    positions: dict[tuple[str, str, str], tuple[str, int, str, int, str]] = {}
    # key: (org, proposal_ref, actor) -> (stance, revision, event_id, tick, root)
    assignments: dict[tuple[str, str, str], dict[str, object]] = {}
    # (org, aligned_key, actor) -> nomination state
    controls: dict[tuple[str, str, str], dict[str, object]] = {}
    # (org, anchor_key, actor)
    procedures: dict[tuple[str, str, str], dict[str, object]] = {}
    incumbents: dict[tuple[str, str], dict[str, object]] = {}
    # (org, aligned_key) -> incumbent state
    deaths: dict[str, tuple[int, str]] = {}
    findings: list[_Finding] = []
    succession_pairs: set[tuple[str, str, tuple[str, ...]]] = set()

    def preceding(tick: int) -> OrganizationPoliticsBoundary | None:
        return boundaries.get(tick)

    # Validation pass: mark poisoned proposal refs before emitting findings.
    tentative: dict[tuple[str, str], _ProposalState] = {}
    poisoned_refs: set[tuple[str, str]] = set()
    for receipt in receipts:
        if type(receipt) is not PoliticsAgencyDeclarationReceipt:
            continue
        if receipt.act != "propose" or receipt.proposal_ref is None:
            continue
        org_id = _qualify_actor(
            actor_id=receipt.actor_id,
            recipient_id=receipt.recipient_id,
            label_digest=None,
            bindings=bindings,
            preceding=preceding(receipt.tick),
            entity_to_agent=entity_to_agent,
            agent_to_entity=agent_to_entity,
            coverage=coverage,
            window_start=window_start,
            kind="competing_proposals",
        )
        if org_id is None:
            continue
        key = (org_id, receipt.proposal_ref)
        if key in poisoned_refs:
            continue
        existing = tentative.get(key)
        fingerprint = (
            receipt.domain,
            receipt.target_ref,
            receipt.procedure_ref,
            receipt.terms_ref,
            receipt.actor_id,
        )
        if existing is None:
            tentative[key] = _ProposalState(
                proposer=receipt.actor_id,
                domain=receipt.domain,
                target_ref=receipt.target_ref,
                procedure_ref=receipt.procedure_ref,
                terms_ref=receipt.terms_ref,
                revision=receipt.proposal_revision or 1,
                open=True,
                open_event=receipt.event_id,
                open_tick=receipt.tick,
                open_root=receipt.declared_root,
            )
            continue
        if (
            existing.proposer == receipt.actor_id
            and existing.domain == receipt.domain
            and existing.target_ref == receipt.target_ref
            and existing.procedure_ref == receipt.procedure_ref
            and existing.terms_ref == receipt.terms_ref
        ):
            continue  # duplicate identical open
        if existing.proposer != receipt.actor_id or (
            existing.domain,
            existing.target_ref,
            existing.procedure_ref,
            existing.terms_ref,
        ) != fingerprint[:4]:
            poisoned_refs.add(key)
            tentative.pop(key, None)

    for receipt in receipts:
        if budget.exhausted:
            return findings, []
        tick = receipt.tick
        prior = preceding(tick)
        if type(receipt) is PoliticsDeathReceipt:
            deaths[receipt.actor_id] = (tick, receipt.event_id)
            _evaluate_tick(
                tick=tick,
                bindings=bindings,
                proposals=proposals,
                positions=positions,
                assignments=assignments,
                controls=controls,
                procedures=procedures,
                incumbents=incumbents,
                deaths=deaths,
                findings=findings,
                succession_pairs=succession_pairs,
                opening=opening,
                entity_to_agent=entity_to_agent,
                agent_to_entity=agent_to_entity,
                budget=budget,
                coverage=coverage,
                window_start=window_start,
            )
            continue

        if type(receipt) is PoliticsAgencyDeclarationReceipt:
            if not receipt.first_person:
                coverage.add(
                    window_start=window_start,
                    kind="competing_proposals",
                    reason="shared_or_relayed_root",
                )
                continue
            org_id = _qualify_actor(
                actor_id=receipt.actor_id,
                recipient_id=receipt.recipient_id,
                label_digest=None,
                bindings=bindings,
                preceding=prior,
                entity_to_agent=entity_to_agent,
                agent_to_entity=agent_to_entity,
                coverage=coverage,
                window_start=window_start,
                kind="competing_proposals",
            )
            if org_id is None or receipt.proposal_ref is None:
                continue
            key = (org_id, receipt.proposal_ref)
            if key in poisoned_refs:
                coverage.add(
                    window_start=window_start,
                    kind="competing_proposals",
                    reason="insufficient_evidence",
                )
                continue
            state = proposals.get(key)
            if receipt.act == "propose":
                if state is not None and state.withdrawn:
                    # Identical repeated open cannot reactivate a withdrawn proposal.
                    continue
                if state is None:
                    revision = (
                        1
                        if receipt.proposal_revision is None
                        else receipt.proposal_revision
                    )
                    proposals[key] = _ProposalState(
                        proposer=receipt.actor_id,
                        domain=receipt.domain,
                        target_ref=receipt.target_ref,
                        procedure_ref=receipt.procedure_ref,
                        terms_ref=receipt.terms_ref,
                        revision=revision,
                        open=True,
                        open_event=receipt.event_id,
                        open_tick=receipt.tick,
                        open_root=receipt.declared_root,
                    )
            elif receipt.act == "amend":
                if (
                    state is None
                    or not state.open
                    or state.proposer != receipt.actor_id
                    or receipt.proposal_revision is None
                    or receipt.proposal_revision != state.revision + 1
                ):
                    coverage.add(
                        window_start=window_start,
                        kind="competing_proposals",
                        reason="unresolved_revision",
                    )
                else:
                    state.revision = receipt.proposal_revision
                    if receipt.terms_ref is not None:
                        state.terms_ref = receipt.terms_ref
            elif receipt.act == "withdraw":
                if state is not None and state.proposer == receipt.actor_id:
                    state.open = False
                    state.withdrawn = True
                    # Clear all stances on this proposal.
                    for pos_key in list(positions):
                        if pos_key[0] == org_id and pos_key[1] == receipt.proposal_ref:
                            positions.pop(pos_key, None)
                else:
                    positions.pop(
                        (org_id, receipt.proposal_ref, receipt.actor_id),
                        None,
                    )
            elif receipt.act in {"support", "oppose", "abstain"}:
                if (
                    state is None
                    or not state.open
                    or receipt.proposal_revision is None
                    or receipt.proposal_revision != state.revision
                ):
                    coverage.add(
                        window_start=window_start,
                        kind="competing_proposals",
                        reason="unresolved_revision",
                    )
                else:
                    positions[(org_id, receipt.proposal_ref, receipt.actor_id)] = (
                        receipt.stance
                        if receipt.stance in {"support", "oppose", "abstain"}
                        else receipt.act,
                        state.revision,
                        receipt.event_id,
                        receipt.tick,
                        receipt.declared_root,
                    )
            _evaluate_tick(
                tick=tick,
                bindings=bindings,
                proposals=proposals,
                positions=positions,
                assignments=assignments,
                controls=controls,
                procedures=procedures,
                incumbents=incumbents,
                deaths=deaths,
                findings=findings,
                succession_pairs=succession_pairs,
                opening=opening,
                entity_to_agent=entity_to_agent,
                agent_to_entity=agent_to_entity,
                budget=budget,
                coverage=coverage,
                window_start=window_start,
            )
            continue

        if type(receipt) is PoliticsOperationDeclarationReceipt:
            if not receipt.first_person:
                coverage.add(
                    window_start=window_start,
                    kind="role_competition",
                    reason="shared_or_relayed_root",
                )
                continue
            kind_hint = (
                "procedural_conflict"
                if receipt.act == "invoke_procedure"
                else (
                    "resource_dispute"
                    if receipt.act
                    in {"authorize_control", "revoke_control"}
                    else "role_competition"
                )
            )
            org_id = _qualify_actor(
                actor_id=receipt.actor_id,
                recipient_id=receipt.recipient_id,
                label_digest=receipt.label_token_digest,
                bindings=bindings,
                preceding=prior,
                entity_to_agent=entity_to_agent,
                agent_to_entity=agent_to_entity,
                coverage=coverage,
                window_start=window_start,
                kind=kind_hint,
            )
            if org_id is None:
                continue
            binding = bindings[org_id]
            # Role alignment is frozen from the window-opening office projection;
            # mid-window office churn must not erase an already qualified anchor.
            office_boundary = opening
            if receipt.act in {"assign", "remove"}:
                aligned, office_id = _resolve_office(
                    authority_ref=receipt.authority_ref,
                    binding=binding,
                    boundary=office_boundary,
                )
                if aligned is None or office_id is None:
                    coverage.add(
                        window_start=window_start,
                        kind="role_competition",
                        reason="unresolved_anchor",
                    )
                else:
                    nominee = _resolve_person_ref(
                        receipt.target_ref,
                        attributed=binding.member_ids,
                        entity_to_agent=entity_to_agent,
                        agent_to_entity=agent_to_entity,
                    )
                    if nominee is None and receipt.act == "assign":
                        coverage.add(
                            window_start=window_start,
                            kind="role_competition",
                            reason="unresolved_anchor",
                        )
                    elif receipt.act == "remove":
                        assignments.pop((org_id, aligned, receipt.actor_id), None)
                        if receipt.stance == "removed" or receipt.act == "remove":
                            assignments[(org_id, aligned, receipt.actor_id)] = {
                                "stance": "removed",
                                "nominee": nominee,
                                "event_id": receipt.event_id,
                                "tick": tick,
                                "root": receipt.declared_root,
                                "office_id": office_id,
                            }
                    elif receipt.stance in {"assigned", "claimed"}:
                        assignments[(org_id, aligned, receipt.actor_id)] = {
                            "stance": receipt.stance,
                            "nominee": nominee,
                            "event_id": receipt.event_id,
                            "tick": tick,
                            "root": receipt.declared_root,
                            "office_id": office_id,
                        }
                        # Track uncontested incumbent for succession.
                        incumbents.setdefault(
                            (org_id, aligned),
                            {
                                "person": nominee,
                                "event_id": receipt.event_id,
                                "tick": tick,
                                "root": receipt.declared_root,
                                "contested": False,
                                "office_id": office_id,
                            },
                        )
                    elif receipt.stance == "disputed":
                        assignments[(org_id, aligned, receipt.actor_id)] = {
                            "stance": "disputed",
                            "nominee": nominee,
                            "event_id": receipt.event_id,
                            "tick": tick,
                            "root": receipt.declared_root,
                            "office_id": office_id,
                        }
                        if (org_id, aligned) in incumbents:
                            incumbents[(org_id, aligned)]["contested"] = True
            elif receipt.act in {"authorize_control", "revoke_control"}:
                if receipt.anchor_kind not in {"item", "resource"} or (
                    receipt.anchor_ref is None
                ):
                    coverage.add(
                        window_start=window_start,
                        kind="resource_dispute",
                        reason="unresolved_anchor",
                    )
                elif receipt.anchor_ref not in binding.resource_refs:
                    coverage.add(
                        window_start=window_start,
                        kind="resource_dispute",
                        reason="unresolved_anchor",
                    )
                else:
                    anchor_key = f"{receipt.anchor_kind}:{receipt.anchor_ref}"
                    controls[(org_id, anchor_key, receipt.actor_id)] = {
                        "act": receipt.act,
                        "stance": receipt.stance,
                        "event_id": receipt.event_id,
                        "tick": tick,
                        "root": receipt.declared_root,
                        "anchor_kind": receipt.anchor_kind,
                        "anchor_ref": receipt.anchor_ref,
                    }
            elif receipt.act == "invoke_procedure":
                if (
                    receipt.anchor_kind != "artifact"
                    or receipt.anchor_ref is None
                    or receipt.anchor_ref not in binding.procedure_refs
                ):
                    coverage.add(
                        window_start=window_start,
                        kind="procedural_conflict",
                        reason="unresolved_anchor",
                    )
                else:
                    procedures[(org_id, receipt.anchor_ref, receipt.actor_id)] = {
                        "stance": receipt.stance,
                        "event_id": receipt.event_id,
                        "tick": tick,
                        "root": receipt.declared_root,
                        "procedure_key": receipt.anchor_ref,
                    }
            _evaluate_tick(
                tick=tick,
                bindings=bindings,
                proposals=proposals,
                positions=positions,
                assignments=assignments,
                controls=controls,
                procedures=procedures,
                incumbents=incumbents,
                deaths=deaths,
                findings=findings,
                succession_pairs=succession_pairs,
                opening=opening,
                entity_to_agent=entity_to_agent,
                agent_to_entity=agent_to_entity,
                budget=budget,
                coverage=coverage,
                window_start=window_start,
            )

    # Emit window-end positions for still-open proposals.
    end_positions: list[PoliticsPositionRow] = []
    for (org_id, proposal_ref, actor_id), (
        stance,
        revision,
        event_id,
        tick,
        _root,
    ) in positions.items():
        state = proposals.get((org_id, proposal_ref))
        if state is None or not state.open or state.revision != revision:
            continue
        if stance not in {"support", "oppose"}:
            continue
        end_positions.append(
            PoliticsPositionRow(
                organization_id=org_id,
                window_start=window_start,
                actor_id=actor_id,
                proposal_ref=proposal_ref,
                proposal_revision=revision,
                stance=stance,
                event_id=event_id,
                tick=tick,
            )
        )
    return findings, end_positions


def _evaluate_tick(
    *,
    tick: int,
    bindings: Mapping[str, _OrgBinding],
    proposals: Mapping[tuple[str, str], _ProposalState],
    positions: Mapping[tuple[str, str, str], tuple[str, int, str, int, str]],
    assignments: Mapping[tuple[str, str, str], dict[str, object]],
    controls: Mapping[tuple[str, str, str], dict[str, object]],
    procedures: Mapping[tuple[str, str, str], dict[str, object]],
    incumbents: Mapping[tuple[str, str], dict[str, object]],
    deaths: Mapping[str, tuple[int, str]],
    findings: list[_Finding],
    succession_pairs: set[tuple[str, str, tuple[str, ...]]],
    opening: OrganizationPoliticsBoundary,
    entity_to_agent: Mapping[str, str],
    agent_to_entity: Mapping[str, str],
    budget: _WorkBudget,
    coverage: _CoverageCounter,
    window_start: int,
) -> None:
    del opening, entity_to_agent, agent_to_entity
    # Competing proposals
    by_org: dict[str, list[tuple[str, _ProposalState]]] = defaultdict(list)
    for (org_id, proposal_ref), proposal_state in proposals.items():
        if proposal_state.open and not proposal_state.poisoned:
            by_org[org_id].append((proposal_ref, proposal_state))
    for org_id, open_props in by_org.items():
        for left_i in range(len(open_props)):
            for right_i in range(left_i + 1, len(open_props)):
                if not budget.debit():
                    return
                left_ref, left = open_props[left_i]
                right_ref, right = open_props[right_i]
                if left.proposer == right.proposer:
                    continue
                if (left.domain, left.target_ref, left.procedure_ref) != (
                    right.domain,
                    right.target_ref,
                    right.procedure_ref,
                ):
                    continue
                if left.target_ref is None and left.procedure_ref is None:
                    coverage.add(
                        window_start=window_start,
                        kind="competing_proposals",
                        reason="unresolved_anchor",
                        organization_id=org_id,
                    )
                    continue
                if left.terms_ref is None or right.terms_ref is None:
                    continue
                if left.terms_ref == right.terms_ref:
                    continue
                # Opposite camps: each supports one and opposes the other.
                supporters_left = [
                    (actor, meta)
                    for (o, pref, actor), meta in positions.items()
                    if o == org_id
                    and pref == left_ref
                    and meta[0] == "support"
                    and meta[1] == left.revision
                ]
                opposers_left = [
                    (actor, meta)
                    for (o, pref, actor), meta in positions.items()
                    if o == org_id
                    and pref == left_ref
                    and meta[0] == "oppose"
                    and meta[1] == left.revision
                ]
                supporters_right = [
                    (actor, meta)
                    for (o, pref, actor), meta in positions.items()
                    if o == org_id
                    and pref == right_ref
                    and meta[0] == "support"
                    and meta[1] == right.revision
                ]
                opposers_right = [
                    (actor, meta)
                    for (o, pref, actor), meta in positions.items()
                    if o == org_id
                    and pref == right_ref
                    and meta[0] == "oppose"
                    and meta[1] == right.revision
                ]
                camp_a = None
                camp_b = None
                for actor_a, meta_a in supporters_left:
                    for actor_b, meta_b in opposers_left:
                        if actor_a == actor_b:
                            continue
                        # actor_a supports left, actor_b opposes left;
                        # require actor_a opposes right and actor_b supports right.
                        a_opposes_right = any(
                            actor == actor_a for actor, _ in opposers_right
                        )
                        b_supports_right = any(
                            actor == actor_b for actor, _ in supporters_right
                        )
                        if not (a_opposes_right and b_supports_right):
                            continue
                        if meta_a[4] == meta_b[4]:
                            coverage.add(
                                window_start=window_start,
                                kind="competing_proposals",
                                reason="shared_or_relayed_root",
                                organization_id=org_id,
                            )
                            continue
                        camp_a = (actor_a, meta_a)
                        camp_b = (actor_b, meta_b)
                        break
                    if camp_a is not None:
                        break
                if camp_a is None or camp_b is None:
                    coverage.add(
                        window_start=window_start,
                        kind="competing_proposals",
                        reason="insufficient_evidence",
                        organization_id=org_id,
                    )
                    continue
                ordered = tuple(
                    sorted(
                        (
                            (left_ref, left.revision),
                            (right_ref, right.revision),
                        )
                    )
                )
                comparison = _encode_comparison_key(
                    (
                        left.domain,
                        left.target_ref,
                        left.procedure_ref,
                        ordered,
                    )
                )
                witnesses = tuple(
                    sorted(
                        {
                            (left.open_event, "agency"),
                            (right.open_event, "agency"),
                            (camp_a[1][2], "agency"),
                            (camp_b[1][2], "agency"),
                        }
                    )
                )
                findings.append(
                    _Finding(
                        organization_id=org_id,
                        window_start=window_start,
                        kind="competing_proposals",
                        comparison_key=comparison,
                        first_tick=tick,
                        last_tick=tick,
                        witness_refs=witnesses,
                    )
                )

    # Succession first so role competition can exclude successor pairs.
    for (org_id, aligned), incumbent in incumbents.items():
        if incumbent.get("contested"):
            continue
        person = incumbent.get("person")
        if not isinstance(person, str):
            continue
        death = deaths.get(person)
        if death is None:
            continue
        death_tick, death_event = death
        if death_tick > tick:
            continue
        incumbent_tick = incumbent.get("tick")
        if not isinstance(incumbent_tick, int) or incumbent_tick >= death_tick:
            continue
        noms: list[tuple[str, dict[str, object]]] = []
        for (o, role, actor), state in assignments.items():
            if o != org_id or role != aligned:
                continue
            if state.get("stance") not in {"assigned", "claimed"}:
                continue
            nominee = state.get("nominee")
            if not isinstance(nominee, str) or nominee == person:
                continue
            nomination_tick = state.get("tick")
            if not isinstance(nomination_tick, int) or nomination_tick <= death_tick:
                continue
            if nomination_tick > tick:
                continue
            noms.append((actor, state))
        # Distinct speakers, distinct nominees.
        for left_i in range(len(noms)):
            for right_i in range(left_i + 1, len(noms)):
                if not budget.debit():
                    return
                actor_a, state_a = noms[left_i]
                actor_b, state_b = noms[right_i]
                if actor_a == actor_b:
                    continue
                nom_a = state_a["nominee"]
                nom_b = state_b["nominee"]
                if not isinstance(nom_a, str) or not isinstance(nom_b, str):
                    continue
                if nom_a == nom_b:
                    continue
                if state_a.get("root") == state_b.get("root"):
                    coverage.add(
                        window_start=window_start,
                        kind="succession_dispute",
                        reason="shared_or_relayed_root",
                        organization_id=org_id,
                    )
                    continue
                nominees = tuple(sorted((nom_a, nom_b)))
                comparison = _encode_comparison_key(
                    (aligned, person, death_event, nominees)
                )
                succession_pairs.add((org_id, aligned, nominees))
                findings.append(
                    _Finding(
                        organization_id=org_id,
                        window_start=window_start,
                        kind="succession_dispute",
                        comparison_key=comparison,
                        first_tick=tick,
                        last_tick=tick,
                        witness_refs=tuple(
                            sorted(
                                {
                                    (str(incumbent["event_id"]), "operation"),
                                    (death_event, "death"),
                                    (str(state_a["event_id"]), "operation"),
                                    (str(state_b["event_id"]), "operation"),
                                }
                            )
                        ),
                    )
                )

    # Role competition
    by_role: dict[tuple[str, str], list[tuple[str, dict[str, object]]]] = defaultdict(
        list
    )
    challenges: dict[
        tuple[str, str], list[tuple[str, dict[str, object]]]
    ] = defaultdict(list)
    for (org_id, aligned, actor), state in assignments.items():
        if state.get("stance") in {"assigned", "claimed"}:
            by_role[(org_id, aligned)].append((actor, state))
        elif state.get("stance") in {"disputed", "removed"}:
            challenges[(org_id, aligned)].append((actor, state))
    for (org_id, aligned), noms in by_role.items():
        for left_i in range(len(noms)):
            for right_i in range(left_i + 1, len(noms)):
                if not budget.debit():
                    return
                actor_a, state_a = noms[left_i]
                actor_b, state_b = noms[right_i]
                if actor_a == actor_b:
                    continue
                nom_a = state_a.get("nominee")
                nom_b = state_b.get("nominee")
                if not isinstance(nom_a, str) or not isinstance(nom_b, str):
                    continue
                if nom_a == nom_b:
                    continue
                if state_a.get("root") == state_b.get("root"):
                    coverage.add(
                        window_start=window_start,
                        kind="role_competition",
                        reason="shared_or_relayed_root",
                        organization_id=org_id,
                    )
                    continue
                nominees = tuple(sorted((nom_a, nom_b)))
                if (org_id, aligned, nominees) in succession_pairs:
                    continue
                challenge = None
                for challenger, cstate in challenges.get((org_id, aligned), ()):
                    cnom = cstate.get("nominee")
                    if cnom in {nom_a, nom_b} or cstate.get("stance") == "removed":
                        if challenger in {actor_a, actor_b}:
                            continue
                        challenge = (challenger, cstate)
                        break
                if challenge is None:
                    coverage.add(
                        window_start=window_start,
                        kind="role_competition",
                        reason="insufficient_evidence",
                        organization_id=org_id,
                    )
                    continue
                comparison = _encode_comparison_key((aligned, nominees))
                findings.append(
                    _Finding(
                        organization_id=org_id,
                        window_start=window_start,
                        kind="role_competition",
                        comparison_key=comparison,
                        first_tick=tick,
                        last_tick=tick,
                        witness_refs=tuple(
                            sorted(
                                {
                                    (str(state_a["event_id"]), "operation"),
                                    (str(state_b["event_id"]), "operation"),
                                    (str(challenge[1]["event_id"]), "operation"),
                                }
                            )
                        ),
                    )
                )

    # Resource disputes
    by_anchor: dict[tuple[str, str], list[tuple[str, dict[str, object]]]] = defaultdict(
        list
    )
    for (org_id, anchor_key, actor), state in controls.items():
        by_anchor[(org_id, anchor_key)].append((actor, state))
    for (org_id, _anchor_key), rows in by_anchor.items():
        recognized = [
            (actor, state)
            for actor, state in rows
            if state.get("act") == "authorize_control"
            and state.get("stance") == "recognized"
        ]
        opposed = [
            (actor, state)
            for actor, state in rows
            if (
                state.get("act") == "revoke_control"
                and state.get("stance") == "former"
            )
            or (
                state.get("act") == "authorize_control"
                and state.get("stance") == "disputed"
            )
        ]
        for actor_a, state_a in recognized:
            for actor_b, state_b in opposed:
                if not budget.debit():
                    return
                if actor_a == actor_b:
                    continue
                if state_a.get("root") == state_b.get("root"):
                    coverage.add(
                        window_start=window_start,
                        kind="resource_dispute",
                        reason="shared_or_relayed_root",
                        organization_id=org_id,
                    )
                    continue
                kind = str(state_a["anchor_kind"])
                ref = str(state_a["anchor_ref"])
                comparison = _encode_comparison_key((kind, ref))
                findings.append(
                    _Finding(
                        organization_id=org_id,
                        window_start=window_start,
                        kind="resource_dispute",
                        comparison_key=comparison,
                        first_tick=tick,
                        last_tick=tick,
                        witness_refs=tuple(
                            sorted(
                                {
                                    (str(state_a["event_id"]), "operation"),
                                    (str(state_b["event_id"]), "operation"),
                                }
                            )
                        ),
                    )
                )

    # Procedural conflicts
    by_proc: dict[tuple[str, str], list[tuple[str, dict[str, object]]]] = defaultdict(
        list
    )
    for (org_id, proc_key, actor), state in procedures.items():
        by_proc[(org_id, proc_key)].append((actor, state))
    for (org_id, proc_key), rows in by_proc.items():
        recognized = [
            (actor, state)
            for actor, state in rows
            if state.get("stance") == "recognized"
        ]
        disputed = [
            (actor, state)
            for actor, state in rows
            if state.get("stance") == "disputed"
        ]
        for actor_a, state_a in recognized:
            for actor_b, state_b in disputed:
                if not budget.debit():
                    return
                if actor_a == actor_b:
                    continue
                if state_a.get("root") == state_b.get("root"):
                    coverage.add(
                        window_start=window_start,
                        kind="procedural_conflict",
                        reason="shared_or_relayed_root",
                        organization_id=org_id,
                    )
                    continue
                comparison = _encode_comparison_key((proc_key,))
                findings.append(
                    _Finding(
                        organization_id=org_id,
                        window_start=window_start,
                        kind="procedural_conflict",
                        comparison_key=comparison,
                        first_tick=tick,
                        last_tick=tick,
                        witness_refs=tuple(
                            sorted(
                                {
                                    (str(state_a["event_id"]), "operation"),
                                    (str(state_b["event_id"]), "operation"),
                                }
                            )
                        ),
                    )
                )
