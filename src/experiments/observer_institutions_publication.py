"""Compose retained institution-explorer evidence from native publications.

All joins happen here, before redaction, against the exact same-owner concept and
authority references that produced the analytical candidate. The output is a
projection-only publication; it never mutates a native artifact and never reruns
cognition.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from analysis.organization_detection import (
    detect_organization_candidates_with_contributors,
)
from analysis.organization_evidence import build_organization_windows
from analysis.organization_identity import (
    OrganizationIdentityAssignment,
    assign_organization_identities,
)
from analysis.organizations import OrganizationHarvestRows
from experiments.observer_institutions_legal import (
    LegalAssociation,
    associate_agreements,
    associate_commitments,
    associate_disputes,
    associate_formal_rules,
)
from simulation.observer_institutions import (
    InstitutionAgreementData,
    InstitutionCandidateData,
    InstitutionCoverage,
    InstitutionDecisionData,
    InstitutionLineageData,
    InstitutionMembershipData,
    InstitutionProcedureData,
    InstitutionPublicationError,
    InstitutionReferencedRecordData,
    InstitutionRoleData,
    InstitutionRow,
    InstitutionRowData,
    InstitutionRuleData,
    InstitutionSource,
    InstitutionsPublication,
    stored_families,
)
from simulation.observer_institutions_occurrences import attach_case_occurrences
from simulation.organization_lineage_models import OrganizationLineageSnapshot
from simulation.organization_models import (
    OrganizationCandidateRecord,
    OrganizationCollectiveDecisionRecord,
    OrganizationLineageEdgeRecord,
    OrganizationSnapshot,
)

__all__ = [
    "ContributorMaps",
    "build_contributor_maps",
    "build_observer_institutions_publication",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.observer_institutions_publication"
)

_ROW_PREFIX: Final[str] = "oins-"
_LEGAL_TO_DATA_KIND: Final[dict[str, str]] = {
    "case": "case",
    "claim": "claim",
    "counterclaim": "counterclaim",
    "rule_reference": "rule_reference",
    "proposal": "proposal",
    "response": "response",
    "rule": "rule",
    "rule_response": "rule_response",
}
_CURRENTNESS: Final[frozenset[str]] = frozenset(
    {"current", "not_current", "unknown"}
)


def _token_for(*parts: object) -> str:
    material = "|".join(str(item) for item in parts)
    return hashlib.sha256(
        f"palimpsest.observer_institutions.row.v1|{material}".encode()
    ).hexdigest()[:32]


def _row_id(prefix: str, *parts: object) -> str:
    return f"{_ROW_PREFIX}{prefix}-{_token_for(*parts)}"


def _organisation_rows(
    snapshot: OrganizationSnapshot,
    *,
    boundary: int,
) -> tuple[InstitutionRow, ...]:
    rows: list[InstitutionRow] = []
    for candidate in snapshot.candidates:
        last_tick = min(candidate.last_tick, boundary)
        first_tick = min(candidate.first_tick, last_tick)
        rows.append(
            InstitutionRow(
                row_id=candidate.organization_id,
                organization_id=candidate.organization_id,
                kind="candidate",
                evidence_class="analytical",
                source="organization",
                first_tick=first_tick,
                last_tick=last_tick,
                recorded_boundary=boundary,
                data=InstitutionCandidateData(
                    status=candidate.status,
                    evidence_span_start=first_tick,
                    evidence_span_end=last_tick,
                ),
            )
        )
        for member in candidate.members:
            member_first = min(member.first_tick, boundary)
            member_last = max(member_first, min(member.last_tick, boundary))
            rows.append(
                InstitutionRow(
                    row_id=_row_id(
                        "mem",
                        candidate.organization_id,
                        member.member_id,
                        member.status,
                        member.basis,
                    ),
                    organization_id=candidate.organization_id,
                    kind="membership",
                    evidence_class="owner_claim",
                    source="organization",
                    first_tick=member_first,
                    last_tick=member_last,
                    recorded_boundary=boundary,
                    data=InstitutionMembershipData(
                        member_token=member.member_id,
                        status=member.status,
                        basis=member.basis,
                        temporal_scope=member.temporal_scope,
                        support_count=member.owner_support_count,
                        contest_count=1 if member.status == "disputed" else 0,
                        expiry_tick=member.expires_tick,
                    ),
                )
            )
        for structural in candidate.structure:
            if structural.kind == "resource":
                rows.append(
                    InstitutionRow(
                        row_id=_row_id(
                            "res",
                            candidate.organization_id,
                            structural.anchor_id,
                            structural.status,
                        ),
                        organization_id=candidate.organization_id,
                        kind="resource",
                        evidence_class="owner_claim",
                        source="organization",
                        first_tick=min(structural.first_tick, boundary),
                        last_tick=min(structural.last_tick, boundary),
                        recorded_boundary=boundary,
                        data=InstitutionReferencedRecordData(
                            reference=structural.anchor_id,
                            reference_kind="resource_reference",
                            status=structural.status,
                        ),
                    )
                )
            elif structural.kind == "procedure":
                rows.append(
                    InstitutionRow(
                        row_id=_row_id(
                            "proc",
                            candidate.organization_id,
                            structural.anchor_id,
                            structural.status,
                        ),
                        organization_id=candidate.organization_id,
                        kind="procedure",
                        evidence_class="owner_claim",
                        source="organization",
                        first_tick=min(structural.first_tick, boundary),
                        last_tick=min(structural.last_tick, boundary),
                        recorded_boundary=boundary,
                        data=InstitutionProcedureData(
                            reference=structural.anchor_id,
                            status=structural.status,
                        ),
                    )
                )
        for decision in candidate.collective_decisions:
            rows.extend(
                _decision_rows(candidate, decision, boundary)
            )
    return tuple(rows)


def _decision_rows(
    candidate: OrganizationCandidateRecord,
    decision: OrganizationCollectiveDecisionRecord,
    boundary: int,
) -> tuple[InstitutionRow, ...]:
    rows = [
        InstitutionRow(
            row_id=_row_id(
                "dec", candidate.organization_id, decision.decision_id
            ),
            organization_id=candidate.organization_id,
            kind="decision",
            evidence_class="owner_claim",
            source="organization",
            first_tick=min(decision.decided_tick, boundary),
            last_tick=min(decision.window_end_tick, boundary),
            recorded_boundary=boundary,
            data=InstitutionDecisionData(
                decision_kind="collective_decision",
                status=decision.recognition,
                support_count=decision.support_count,
                contest_count=decision.contest_count,
                parent_ref=decision.proposal_ref,
            ),
        )
    ]
    for implementation in decision.implementations:
        rows.append(
            InstitutionRow(
                row_id=_row_id(
                    "impl",
                    candidate.organization_id,
                    implementation.implementation_id,
                ),
                organization_id=candidate.organization_id,
                kind="decision",
                evidence_class="owner_claim",
                source="organization",
                first_tick=min(implementation.observed_tick, boundary),
                last_tick=min(implementation.observed_tick, boundary),
                recorded_boundary=boundary,
                data=InstitutionDecisionData(
                    decision_kind="implementation",
                    status=implementation.status,
                    support_count=0,
                    contest_count=0,
                    parent_ref=decision.decision_id,
                ),
            )
        )
    return tuple(rows)


def _owner_rows(
    owner_rows: Sequence[OrganizationHarvestRows],
    *,
    owner_concept_map: Mapping[tuple[str, str], str],
    boundary: int,
) -> tuple[InstitutionRow, ...]:
    rows: list[InstitutionRow] = []
    for owner in owner_rows:
        owner_id = str(getattr(owner, "owner_id", ""))
        for concept in tuple(getattr(owner, "concepts", ()) or ()):
            concept_id = str(getattr(concept, "organization_id", ""))
            organization_id = owner_concept_map.get((owner_id, concept_id))
            if organization_id is None:
                continue
            for role in tuple(getattr(owner, "roles", ()) or ()):
                if str(getattr(role, "organization_id", "")) != concept_id:
                    continue
                occupant_values: tuple[str | None, ...] = tuple(
                    str(item) for item in role.occupant_ids
                )
                occupants = occupant_values or (None,)
                for occupant in occupants:
                    first_tick = min(int(role.first_tick), boundary)
                    last_tick = max(first_tick, min(int(role.last_tick), boundary))
                    rows.append(
                        InstitutionRow(
                            row_id=_row_id(
                                "role",
                                organization_id,
                                role.office_id,
                                occupant or "",
                                role.status,
                                first_tick,
                            ),
                            organization_id=organization_id,
                            kind="role",
                            evidence_class="owner_claim",
                            source="office",
                            first_tick=first_tick,
                            last_tick=last_tick,
                            recorded_boundary=boundary,
                            data=InstitutionRoleData(
                                role_ref=role.office_id,
                                record_kind=(
                                    "assignment" if occupant else "reference"
                                ),
                                status=role.status,
                                owner_token=owner_id,
                                occupant_token=occupant,
                            ),
                        )
                    )
            for resource in tuple(getattr(owner, "resources", ()) or ()):
                if str(getattr(resource, "organization_id", "")) != concept_id:
                    continue
                first_tick = min(int(resource.first_tick), boundary)
                last_tick = max(first_tick, min(int(resource.last_tick), boundary))
                rows.append(
                    InstitutionRow(
                        row_id=_row_id(
                            "res-owner",
                            organization_id,
                            resource.anchor_id,
                            resource.access_belief,
                            first_tick,
                        ),
                        organization_id=organization_id,
                        kind="resource",
                        evidence_class="owner_claim",
                        source="organization",
                        first_tick=first_tick,
                        last_tick=last_tick,
                        recorded_boundary=boundary,
                        data=InstitutionReferencedRecordData(
                            reference=resource.anchor_id,
                            reference_kind="resource_reference",
                            status=resource.access_belief,
                        ),
                    )
                )
            for procedure in tuple(getattr(owner, "procedures", ()) or ()):
                if str(getattr(procedure, "organization_id", "")) != concept_id:
                    continue
                first_tick = min(int(procedure.first_tick), boundary)
                last_tick = max(first_tick, min(int(procedure.last_tick), boundary))
                rows.append(
                    InstitutionRow(
                        row_id=_row_id(
                            "proc-owner",
                            organization_id,
                            procedure.anchor_id,
                            procedure.status,
                            first_tick,
                        ),
                        organization_id=organization_id,
                        kind="procedure",
                        evidence_class="owner_claim",
                        source="organization",
                        first_tick=first_tick,
                        last_tick=last_tick,
                        recorded_boundary=boundary,
                        data=InstitutionProcedureData(
                            reference=procedure.anchor_id,
                            status=procedure.status,
                        ),
                    )
                )
    return tuple(rows)


def _lineage_rows(
    snapshot: OrganizationSnapshot,
    owner_rows: Sequence[OrganizationHarvestRows],
    *,
    owner_concept_map: Mapping[tuple[str, str], str],
    boundary: int,
) -> tuple[InstitutionRow, ...]:
    rows: list[InstitutionRow] = []
    grouped: dict[tuple[str, int, str], list[OrganizationLineageEdgeRecord]] = {}
    for edge in snapshot.edges:
        if edge.kind == "split" and edge.from_id is not None:
            grouped.setdefault(("split", edge.tick, edge.from_id), []).append(edge)
        elif edge.kind == "merge" and edge.to_id is not None:
            grouped.setdefault(("merge", edge.tick, edge.to_id), []).append(edge)
        elif edge.kind == "dissolved" and edge.from_id is not None:
            grouped.setdefault(("dissolve", edge.tick, edge.from_id), []).append(edge)
    candidates = {candidate.organization_id for candidate in snapshot.candidates}
    for (kind, tick, anchor_id), edges in sorted(grouped.items()):
        predecessors: tuple[str, ...]
        successors: tuple[str, ...]
        if kind == "split":
            predecessors = (anchor_id,)
            successors = tuple(sorted({edge.to_id for edge in edges if edge.to_id}))
        elif kind == "merge":
            predecessors = tuple(
                sorted({edge.from_id for edge in edges if edge.from_id})
            )
            successors = (anchor_id,)
        else:
            predecessors = (anchor_id,)
            successors = ()
        if not predecessors or (kind != "dissolve" and not successors):
            continue
        transition_id = _row_id("trn", kind, tick, anchor_id)
        touched = {
            item
            for item in (*predecessors, *successors)
            if item in candidates
        }
        if not touched:
            continue
        for organization_id in sorted(touched):
            rows.append(
                InstitutionRow(
                    row_id=_row_id(
                        "lin", organization_id, transition_id, kind
                    ),
                    organization_id=organization_id,
                    kind="lineage",
                    evidence_class="analytical",
                    source="organization_lineage",
                    first_tick=min(tick, boundary),
                    last_tick=min(tick, boundary),
                    recorded_boundary=boundary,
                    data=InstitutionLineageData(
                        transition_id=transition_id,
                        transition_kind=kind,
                        provenance="analytical",
                        predecessor_ids=predecessors,
                        successor_ids=successors,
                    ),
                )
            )

    for owner in owner_rows:
        owner_id = str(getattr(owner, "owner_id", ""))
        for lineage in tuple(getattr(owner, "lineage", ()) or ()):
            kind = str(getattr(lineage, "kind", ""))
            if kind not in {"split", "merge", "dissolve", "create_successor",
                            "absorb"}:
                continue
            predecessors = tuple(
                str(item) for item in getattr(lineage, "from_ids", ())
            )
            successors = tuple(
                str(item) for item in getattr(lineage, "to_ids", ())
            )
            organizations = {
                owner_concept_map[(owner_id, item)]
                for item in (*predecessors, *successors)
                if (owner_id, item) in owner_concept_map
            }
            if not organizations:
                continue
            transition_id = str(getattr(lineage, "lineage_id", ""))
            if not transition_id:
                continue
            tick = min(int(getattr(lineage, "tick", 0)), boundary)
            for organization_id in sorted(organizations):
                rows.append(
                    InstitutionRow(
                        row_id=_row_id(
                            "lin-owner", organization_id, transition_id
                        ),
                        organization_id=organization_id,
                        kind="lineage",
                        evidence_class="owner_claim",
                        source="organization_lineage",
                        first_tick=tick,
                        last_tick=tick,
                        recorded_boundary=boundary,
                        data=InstitutionLineageData(
                            transition_id=transition_id,
                            transition_kind=kind,
                            provenance="declaration",
                            predecessor_ids=predecessors,
                            successor_ids=successors,
                        ),
                    )
                )
    return tuple(rows)


def _capture_lineage_rows(
    snapshot: OrganizationLineageSnapshot,
    *,
    owner_concept_map: Mapping[tuple[str, str], str],
    boundary: int,
) -> tuple[InstitutionRow, ...]:
    """Project exact retained historical lineage into candidate-qualified rows."""

    nodes = {node.node_id: node for node in snapshot.nodes}

    def _qualified(node_ids: tuple[str, ...]) -> tuple[str, ...]:
        found: set[str] = set()
        for node_id in node_ids:
            node = nodes.get(node_id)
            if node is None:
                continue
            organization_id = owner_concept_map.get(
                (node.owner_agent_id, node.organization_id)
            )
            if organization_id is not None:
                found.add(organization_id)
        return tuple(sorted(found))

    rows: list[InstitutionRow] = []
    for transition in snapshot.transitions:
        if transition.observed_boundary > boundary:
            continue
        predecessors = _qualified(transition.predecessor_node_ids)
        successors = _qualified(transition.successor_node_ids)
        organizations = set(predecessors) | set(successors)
        if not organizations:
            continue
        kind = transition.kind
        if kind == "split" and (len(predecessors) != 1 or len(successors) < 2):
            continue
        if kind == "merge" and (len(predecessors) < 2 or len(successors) != 1):
            continue
        if kind == "absorb" and (len(predecessors) < 2 or len(successors) < 1):
            continue
        if kind == "dissolve" and not predecessors:
            continue
        if kind == "create_successor" and (
            not predecessors or not successors
        ):
            continue
        tick = (
            transition.effective_tick
            if transition.effective_tick is not None
            else transition.observed_boundary
        )
        tick = min(max(0, tick), boundary)
        for organization_id in sorted(organizations):
            rows.append(
                InstitutionRow(
                    row_id=_row_id(
                        "lin-capture",
                        organization_id,
                        transition.transition_id,
                    ),
                    organization_id=organization_id,
                    kind="lineage",
                    evidence_class="owner_claim",
                    source="organization_lineage",
                    first_tick=tick,
                    last_tick=tick,
                    recorded_boundary=boundary,
                    data=InstitutionLineageData(
                        transition_id=transition.transition_id,
                        transition_kind=kind,
                        provenance=transition.provenance,
                        predecessor_ids=predecessors,
                        successor_ids=successors,
                    ),
                )
            )
    return tuple(rows)


def _legal_rows(
    legal: Sequence[LegalAssociation],
    *,
    boundary: int,
    case_index: dict[str, str] | None = None,
) -> tuple[InstitutionRow, ...]:
    rows: list[InstitutionRow] = []
    for association in legal:
        first_tick = min(max(0, association.first_tick), boundary)
        last_tick = max(first_tick, min(association.last_tick, boundary))
        data: InstitutionRowData
        if association.record_kind == "commitment":
            data = InstitutionAgreementData(
                instrument_kind="internal_commitment",
                status=association.status,
            )
            kind = "agreement"
            source = association.source
        elif association.record_kind == "agreement":
            data = InstitutionAgreementData(
                instrument_kind="diplomatic_instrument",
                status=association.status,
            )
            kind = "agreement"
            source = association.source
        else:
            record_kind = _LEGAL_TO_DATA_KIND.get(
                association.record_kind, "case"
            )
            currentness = (
                association.currentness
                if association.currentness in _CURRENTNESS
                else "unknown"
            )
            data = InstitutionRuleData(
                record_kind=record_kind,
                status=association.status,
                currentness=currentness,
                owner_token=association.owner_id,
                parent_ref=association.parent_ref,
                authority_ref=association.authority_ref,
            )
            kind = "dispute_rule"
            source = association.source
        row_id = _row_id(
            "legal",
            association.organization_id,
            association.record_kind,
            association.owner_id,
            association.case_ref or "",
            association.parent_ref or "",
            first_tick,
            association.status,
        )
        if (
            case_index is not None
            and association.record_kind == "case"
            and association.case_ref is not None
        ):
            case_index[association.case_ref] = row_id
        rows.append(
            InstitutionRow(
                row_id=row_id,
                organization_id=association.organization_id,
                kind=kind,
                evidence_class="owner_claim",
                source=source,
                first_tick=first_tick,
                last_tick=last_tick,
                recorded_boundary=boundary,
                data=data,
            )
        )
    return tuple(rows)


def _coverage(
    *,
    owner_rows_present: bool,
    lineage_present: bool,
    legal_present: bool,
    legal_associated: bool,
    agreement_present: bool,
    agreement_associated: bool,
) -> tuple[InstitutionCoverage, ...]:
    result: list[InstitutionCoverage] = []
    for family in stored_families():
        if family == "organizations":
            result.append(InstitutionCoverage(family, "complete"))
        elif family in {"roles", "resources", "procedures"}:
            result.append(
                InstitutionCoverage(
                    family,
                    "complete" if owner_rows_present else "unavailable",
                    None if owner_rows_present else "not_captured",
                )
            )
        elif family == "membership":
            result.append(InstitutionCoverage(family, "complete"))
        elif family == "decisions":
            result.append(InstitutionCoverage(family, "complete"))
        elif family == "lineage":
            result.append(
                InstitutionCoverage(
                    family,
                    "complete" if lineage_present else "partial",
                    None if lineage_present else "unlinked",
                )
            )
        elif family == "disputes_rules":
            if not legal_present:
                result.append(
                    InstitutionCoverage(family, "unavailable", "not_captured")
                )
            elif legal_associated:
                result.append(InstitutionCoverage(family, "complete"))
            else:
                result.append(
                    InstitutionCoverage(family, "partial", "unlinked")
                )
        elif family == "agreements":
            if not agreement_present:
                result.append(
                    InstitutionCoverage(family, "unavailable", "not_captured")
                )
            elif agreement_associated:
                result.append(InstitutionCoverage(family, "complete"))
            else:
                result.append(
                    InstitutionCoverage(family, "partial", "unlinked")
                )
    return tuple(result)


@dataclass(frozen=True, slots=True)
class ContributorMaps:
    """Exact owner-concept/office associations for one harvest."""

    owner_concept_map: Mapping[tuple[str, str], str]
    owner_party_map: Mapping[tuple[str, str], str]
    owner_default_org: Mapping[str, str]


def build_contributor_maps(
    owner_rows: Sequence[OrganizationHarvestRows],
    *,
    window_ticks: int,
    assignment: OrganizationIdentityAssignment | None = None,
) -> ContributorMaps:
    """Rebuild the exact detection attribution used by the organization harvest."""

    windows = build_organization_windows(owner_rows, window_ticks)
    attribution = detect_organization_candidates_with_contributors(windows)
    resolved = (
        assignment
        if assignment is not None
        else assign_organization_identities(attribution.result)
    )
    key_to_org = dict(resolved.candidate_ids)
    raw: dict[tuple[str, str], set[str]] = {}
    for _window, candidate_key, owner_id, concept_id in attribution.contributors:
        organization_id = key_to_org.get(candidate_key)
        if organization_id is None:
            continue
        raw.setdefault((owner_id, concept_id), set()).add(organization_id)
    owner_concept_map = {
        key: next(iter(values))
        for key, values in raw.items()
        if len(values) == 1
    }
    owner_party_map = dict(owner_concept_map)
    for owner in owner_rows:
        owner_id = str(getattr(owner, "owner_id", ""))
        for concept in tuple(getattr(owner, "concepts", ()) or ()):
            concept_id = str(getattr(concept, "organization_id", ""))
            organization_id = owner_concept_map.get((owner_id, concept_id))
            if organization_id is None:
                continue
            for role in tuple(getattr(owner, "roles", ()) or ()):
                if str(getattr(role, "organization_id", "")) != concept_id:
                    continue
                party = str(getattr(role, "office_id", ""))
                if party:
                    owner_party_map.setdefault((owner_id, party), organization_id)
    by_owner: dict[str, set[str]] = {}
    for (owner_id, _concept), organization_id in owner_concept_map.items():
        by_owner.setdefault(owner_id, set()).add(organization_id)
    owner_default_org = {
        owner_id: next(iter(values))
        for owner_id, values in by_owner.items()
        if len(values) == 1
    }
    _LOG.debug(
        "observer_institutions_contributors concepts=%s offices=%s owners=%s",
        len(owner_concept_map),
        len(owner_party_map),
        len(owner_default_org),
    )
    return ContributorMaps(
        owner_concept_map=owner_concept_map,
        owner_party_map=owner_party_map,
        owner_default_org=owner_default_org,
    )


def build_observer_institutions_publication(
    *,
    run_id: str,
    boundary: int,
    predecessor_publication_hash: str | None,
    organization_snapshot: OrganizationSnapshot,
    owner_rows: Sequence[OrganizationHarvestRows] = (),
    window_ticks: int = 100,
    assignment: OrganizationIdentityAssignment | None = None,
    contributor_maps: ContributorMaps | None = None,
    source_digests: Mapping[str, str] | None = None,
    dispute_rows: object | None = None,
    formal_rule_rows: object | None = None,
    diplomacy_rows: object | None = None,
    organization_lineage_snapshot: OrganizationLineageSnapshot | None = None,
    committed_events: Sequence[object] = (),
) -> InstitutionsPublication:
    """Build one immutable projection from exact native evidence."""

    if type(organization_snapshot) is not OrganizationSnapshot:
        raise InstitutionPublicationError(
            "observer_institutions_organization_snapshot"
        )
    if organization_snapshot.run_id != run_id:
        raise InstitutionPublicationError(
            "observer_institutions_organization_run"
        )
    maps = (
        contributor_maps
        if contributor_maps is not None
        else build_contributor_maps(
            owner_rows, window_ticks=window_ticks, assignment=assignment
        )
    )
    natural_rows = [
        *_organisation_rows(organization_snapshot, boundary=boundary),
        *_owner_rows(
            owner_rows,
            owner_concept_map=maps.owner_concept_map,
            boundary=boundary,
        ),
        *_lineage_rows(
            organization_snapshot,
            owner_rows,
            owner_concept_map=maps.owner_concept_map,
            boundary=boundary,
        ),
        *(
            _capture_lineage_rows(
                organization_lineage_snapshot,
                owner_concept_map=maps.owner_concept_map,
                boundary=boundary,
            )
            if organization_lineage_snapshot is not None
            else ()
        ),
    ]
    legal: list[LegalAssociation] = []
    if dispute_rows is not None:
        legal.extend(
            associate_disputes(
                dispute_rows, owner_reference_map=maps.owner_concept_map
            )
        )
    if formal_rule_rows is not None:
        legal.extend(
            associate_formal_rules(
                formal_rule_rows, owner_default_org=maps.owner_default_org
            )
        )
    agreements: list[LegalAssociation] = []
    if diplomacy_rows is not None:
        agreements.extend(
            associate_agreements(
                diplomacy_rows, owner_party_map=maps.owner_party_map
            )
        )
    if owner_rows:
        agreements.extend(
            associate_commitments(
                owner_rows, owner_concept_map=maps.owner_concept_map
            )
        )
    case_index: dict[str, str] = {}
    case_parties = {
        association.case_ref: frozenset(association.party_ids)
        for association in legal
        if association.record_kind == "case" and association.case_ref is not None
    }
    legal_rows = _legal_rows(
        legal, boundary=boundary, case_index=case_index
    )
    agreement_rows = _legal_rows(agreements, boundary=boundary)
    rows = tuple(
        [*natural_rows, *legal_rows, *agreement_rows]
    )
    rows = attach_case_occurrences(
        rows,
        events=committed_events,
        case_index=case_index,
        case_parties=case_parties,
    )
    source_manifest: list[InstitutionSource] = []
    for source, digest in sorted((source_digests or {}).items()):
        source_manifest.append(
            InstitutionSource(source=source, publication_id=source, digest=digest)
        )
    coverage = _coverage(
        owner_rows_present=bool(owner_rows),
        lineage_present=True,
        legal_present=dispute_rows is not None or formal_rule_rows is not None,
        legal_associated=bool(legal_rows),
        agreement_present=diplomacy_rows is not None or bool(owner_rows),
        agreement_associated=bool(agreement_rows),
    )
    publication = InstitutionsPublication(
        run_id=run_id,
        boundary=boundary,
        predecessor_publication_hash=predecessor_publication_hash,
        sources=tuple(source_manifest),
        coverage=coverage,
        rows=rows,
    )
    _LOG.info(
        "observer_institutions_publication_built run_id=%s boundary=%s rows=%s "
        "legal=%s agreements=%s",
        run_id,
        boundary,
        len(rows),
        len(legal_rows),
        len(agreement_rows),
    )
    return publication
