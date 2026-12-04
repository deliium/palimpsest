from __future__ import annotations

from dataclasses import dataclass, replace
from types import SimpleNamespace
from typing import Any, cast

from agents.cognition.legal_dispute_communication import (
    DisputeAct,
    DisputeFrame,
    encode_dispute_frame,
)
from agents.cognition.legal_disputes import (
    DisputeClaimPolarity,
    DisputeClaimRole,
    DisputeKind,
    DisputeSubjectKind,
)
from experiments.observer_institutions_legal import (
    associate_disputes,
    currentness_for_status,
)
from experiments.observer_institutions_publication import (
    ContributorMaps,
    build_observer_institutions_publication,
)
from simulation.observer_institutions import (
    InstitutionAgreementData,
    InstitutionLineageData,
    InstitutionRuleData,
)
from simulation.organization_models import (
    ORGANIZATION_SNAPSHOT_POLICY_VERSION,
    ORGANIZATION_SNAPSHOT_SCHEMA_VERSION,
    OrganizationCandidateRecord,
    OrganizationCollectiveDecisionRecord,
    OrganizationCoverage,
    OrganizationLineageEdgeRecord,
    OrganizationMemberRecord,
    OrganizationSnapshot,
    OrganizationStructuralRecord,
)

_ORG_ONE = "org-" + "1" * 16
_ORG_TWO = "org-" + "2" * 16
_ORG_STUB = "org-" + "3" * 16
_BOUNDARY = 8
_DIGEST = "a" * 64


def _snapshot() -> OrganizationSnapshot:
    candidate = OrganizationCandidateRecord(
        organization_id=_ORG_ONE,
        creation_tick=1,
        first_tick=1,
        last_tick=7,
        status="recognized",
        temporal_scope="ongoing",
        self_identified=True,
        members=(
            OrganizationMemberRecord(
                member_id="agent-a",
                status="explicit",
                basis="observed",
                temporal_scope="ongoing",
                first_tick=1,
                last_tick=7,
                strength=0.5,
                owner_support_count=2,
            ),
            OrganizationMemberRecord(
                member_id="agent-b",
                status="disputed",
                basis="testimony",
                temporal_scope="ongoing",
                first_tick=2,
                last_tick=7,
                strength=0.3,
                owner_support_count=1,
            ),
        ),
        structure=(
            OrganizationStructuralRecord(
                kind="resource",
                anchor_id="store-a",
                status="recognized",
                first_tick=1,
                last_tick=7,
            ),
            OrganizationStructuralRecord(
                kind="procedure",
                anchor_id="procedure-a",
                status="reported",
                first_tick=3,
                last_tick=6,
            ),
        ),
        collective_decisions=(
            OrganizationCollectiveDecisionRecord(
                decision_id="orgcpd-" + "a" * 16,
                organization_id=_ORG_ONE,
                proposal_ref="b" * 16,
                revision=1,
                procedure_ref=None,
                recognition="recognized",
                authority_basis="procedure_belief",
                support_count=3,
                oppose_count=1,
                abstain_count=0,
                contest_count=1,
                implementation_mode="physical",
                effect="store",
                target_kind="unknown",
                target_ref=None,
                decided_tick=4,
                window_end_tick=5,
                implementation_status="implemented",
                provenance_code="ok",
                resolved=False,
            ),
        ),
        collective_decision_count=1,
        collective_implementation_count=0,
    )
    second = OrganizationCandidateRecord(
        organization_id=_ORG_TWO,
        creation_tick=5,
        first_tick=5,
        last_tick=7,
        status="partial",
        temporal_scope="ongoing",
        self_identified=False,
    )
    third = OrganizationCandidateRecord(
        organization_id=_ORG_STUB,
        creation_tick=5,
        first_tick=5,
        last_tick=7,
        status="recognized",
        temporal_scope="ongoing",
        self_identified=False,
    )
    return OrganizationSnapshot(
        schema_version=ORGANIZATION_SNAPSHOT_SCHEMA_VERSION,
        policy_version=ORGANIZATION_SNAPSHOT_POLICY_VERSION,
        run_id="run-one",
        input_revision="rev-one",
        generated_tick=_BOUNDARY,
        publication_id="org-edge-" + "a" * 16,
        coverage=OrganizationCoverage(observed=3, expected=3, ratio=1.0),
        candidates=(candidate, second, third),
        edges=(
            OrganizationLineageEdgeRecord(
                kind="split", tick=5, from_id=_ORG_ONE, to_id=_ORG_TWO
            ),
            OrganizationLineageEdgeRecord(
                kind="split", tick=5, from_id=_ORG_ONE, to_id=_ORG_STUB
            ),
        ),
    )


@dataclass
class _Case:
    owner_id: str
    case_ref: str
    status: str
    first_tick: int
    last_tick: int
    party_ids: tuple[str, ...]


@dataclass
class _Authority:
    owner_id: str
    case_ref: str
    reference_id: str


@dataclass
class _Claim:
    owner_id: str
    case_ref: str
    first_tick: int
    last_tick: int
    counters_claim_ref: str | None = None


@dataclass
class _Rule:
    owner_id: str
    rule_id: str
    status: str


@dataclass
class _Row:
    owner_id: str
    case_ref: str
    status: str = "reported"
    kind: str = "reported"
    tick: int = 4


@dataclass
class _Treaty:
    owner_token: str
    party_tokens: tuple[str, ...]
    opened_tick: int
    last_tick: int
    current_version_id: str


def _case_ref() -> str:
    return "c" * 64


def _dispute_rows() -> SimpleNamespace:
    return SimpleNamespace(
        cases=(
            _Case(
                owner_id="agent-a",
                case_ref=_case_ref(),
                status="open",
                first_tick=3,
                last_tick=6,
                party_ids=("agent-a", "agent-b"),
            ),
        ),
        authority_references=(
            _Authority(
                owner_id="agent-a",
                case_ref=_case_ref(),
                reference_id="orgc-one",
            ),
        ),
        claims=(
            _Claim(
                owner_id="agent-a",
                case_ref=_case_ref(),
                first_tick=3,
                last_tick=4,
            ),
        ),
        rule_references=(_Row("agent-a", _case_ref()),),
        resolutions=(_Row("agent-a", _case_ref(), status="proposed"),),
        responses=(_Row("agent-a", _case_ref(), kind="accept"),),
    )


def _owner_rows() -> tuple[Any, ...]:
    concept = SimpleNamespace(organization_id="orgc-one")
    role = SimpleNamespace(
        owner_id="agent-a",
        organization_id="orgc-one",
        office_id="office-keeper",
        occupant_ids=("agent-b",),
        status="observed",
        first_tick=2,
        last_tick=6,
    )
    resource = SimpleNamespace(
        owner_id="agent-a",
        organization_id="orgc-one",
        anchor_id="store-a",
        access_belief="claimed",
        first_tick=1,
        last_tick=7,
    )
    procedure = SimpleNamespace(
        owner_id="agent-a",
        organization_id="orgc-one",
        anchor_id="procedure-a",
        status="reported",
        first_tick=3,
        last_tick=6,
    )
    commitment = SimpleNamespace(
        owner_id="agent-a",
        organization_id="orgc-one",
        commitment_id="commitment-a",
        status="active",
        first_tick=4,
        last_tick=7,
    )
    return (
        SimpleNamespace(
            owner_id="agent-a",
            concepts=(concept,),
            roles=(role,),
            resources=(resource,),
            procedures=(procedure,),
            lineage=(),
            commitments=(commitment,),
        ),
    )


def _maps() -> ContributorMaps:
    return ContributorMaps(
        owner_concept_map={
            ("agent-a", "orgc-one"): _ORG_ONE,
            ("agent-a", "office-keeper"): _ORG_ONE,
        },
        owner_party_map={
            ("agent-a", "orgc-one"): _ORG_ONE,
            ("agent-a", "office-keeper"): _ORG_ONE,
        },
        owner_default_org={"agent-a": _ORG_ONE},
    )


def _event() -> object:
    frame = DisputeFrame(
        act=DisputeAct.CLAIM,
        case_ref=_case_ref(),
        role=DisputeClaimRole.CLAIM,
        kind=DisputeKind.CONTESTED_DEBT,
        polarity=DisputeClaimPolarity.AFFIRM,
        party_ref="agent-a",
        subject_kind=DisputeSubjectKind.UNSPECIFIED,
        subject_token="debt-a",
    )
    encoded = encode_dispute_frame(frame)
    _prefix, predicate, body = encoded.split(":", 2)
    relation = SimpleNamespace(subject="dsp_v1", predicate=predicate, object=body)
    return SimpleNamespace(
        event_id=SimpleNamespace(value="evt-one"),
        tick=5,
        sequence=2,
        details=SimpleNamespace(
            utterance=SimpleNamespace(
                content=SimpleNamespace(relations=(relation,))
            )
        ),
    )


def test_publication_has_every_requested_family() -> None:
    publication = build_observer_institutions_publication(
        run_id="run-one",
        boundary=_BOUNDARY,
        predecessor_publication_hash=None,
        organization_snapshot=_snapshot(),
        owner_rows=_owner_rows(),
        contributor_maps=_maps(),
        source_digests={"organization": _DIGEST},
        dispute_rows=_dispute_rows(),
        formal_rule_rows=SimpleNamespace(
            rules=(_Rule("agent-a", "rule-one", "recognized"),),
            responses=(),
        ),
        diplomacy_rows=SimpleNamespace(
            treaties=(
                _Treaty(
                    owner_token="agent-a",
                    party_tokens=("orgc-one", "orgc-two"),
                    opened_tick=2,
                    last_tick=7,
                    current_version_id="version-one",
                ),
            ),
            instruments=(),
        ),
        committed_events=(_event(),),
    )
    kinds = {row.kind for row in publication.rows}
    assert {
        "candidate",
        "membership",
        "role",
        "resource",
        "procedure",
        "decision",
        "lineage",
        "dispute_rule",
        "agreement",
    } <= kinds
    assert publication.sources[0].digest == _DIGEST
    disputes = [
        row.data
        for row in publication.rows
        if row.kind == "dispute_rule"
        and type(row.data) is InstitutionRuleData
    ]
    assert any(item.record_kind == "case" for item in disputes)
    assert any(item.record_kind == "claim" for item in disputes)
    assert any(item.currentness == "current" for item in disputes)
    agreements = [
        row.data
        for row in publication.rows
        if row.kind == "agreement"
        and type(row.data) is InstitutionAgreementData
    ]
    assert {item.instrument_kind for item in agreements} == {
        "internal_commitment",
        "diplomatic_instrument",
    }


def test_split_lineage_is_one_junction_with_all_endpoints() -> None:
    publication = build_observer_institutions_publication(
        run_id="run-one",
        boundary=_BOUNDARY,
        predecessor_publication_hash=None,
        organization_snapshot=_snapshot(),
        contributor_maps=_maps(),
    )
    lineage = [
        cast(InstitutionLineageData, row.data)
        for row in publication.rows
        if row.kind == "lineage"
    ]
    assert len(lineage) == 3
    assert {item.transition_id for item in lineage} == {
        lineage[0].transition_id
    }
    assert lineage[0].transition_kind == "split"
    assert lineage[0].predecessor_ids == (_ORG_ONE,)
    assert set(lineage[0].successor_ids) == {_ORG_TWO, _ORG_STUB}


def test_played_capture_lineage_is_projected(
    organization_lineage_played_snapshot: Any,
) -> None:
    snapshot = organization_lineage_played_snapshot
    concept_map = {
        (node.owner_agent_id, node.organization_id): _ORG_ONE
        for node in snapshot.nodes
    }
    publication = build_observer_institutions_publication(
        run_id=snapshot.run_id,
        boundary=snapshot.last_covered_boundary,
        predecessor_publication_hash=None,
        organization_snapshot=replace(_snapshot(), run_id=snapshot.run_id),
        contributor_maps=ContributorMaps(
            owner_concept_map=concept_map,
            owner_party_map=concept_map,
            owner_default_org={},
        ),
        organization_lineage_snapshot=snapshot,
    )
    lineage = [
        row.data
        for row in publication.rows
        if row.kind == "lineage"
        and type(row.data) is InstitutionLineageData
    ]
    assert any(
        item.provenance == "declaration"
        and item.transition_kind == "create_successor"
        and item.predecessor_ids
        and item.successor_ids
        for item in lineage
    )


def test_unlinked_disputes_stay_partial() -> None:
    publication = build_observer_institutions_publication(
        run_id="run-one",
        boundary=_BOUNDARY,
        predecessor_publication_hash=None,
        organization_snapshot=_snapshot(),
        contributor_maps=ContributorMaps(
            owner_concept_map={},
            owner_party_map={},
            owner_default_org={},
        ),
        dispute_rows=_dispute_rows(),
        formal_rule_rows=SimpleNamespace(rules=(), responses=()),
    )
    coverage = {item.family: item for item in publication.coverage}
    assert coverage["disputes_rules"].availability == "partial"
    assert coverage["disputes_rules"].reason == "unlinked"
    assert not [
        row for row in publication.rows if row.kind == "dispute_rule"
    ]


def test_wrong_run_is_rejected() -> None:
    import pytest

    from simulation.observer_institutions import InstitutionPublicationError

    with pytest.raises(InstitutionPublicationError):
        build_observer_institutions_publication(
            run_id="run-two",
            boundary=_BOUNDARY,
            predecessor_publication_hash=None,
            organization_snapshot=_snapshot(),
            contributor_maps=_maps(),
        )


def test_occurrence_is_attached_only_to_matching_case() -> None:
    publication = build_observer_institutions_publication(
        run_id="run-one",
        boundary=_BOUNDARY,
        predecessor_publication_hash=None,
        organization_snapshot=_snapshot(),
        contributor_maps=_maps(),
        dispute_rows=_dispute_rows(),
        committed_events=(_event(),),
    )
    cases = [
        row
        for row in publication.rows
        if row.kind == "dispute_rule"
        and type(row.data) is InstitutionRuleData
        and row.data.record_kind == "case"
    ]
    assert len(cases) == 1
    assert cases[0].occurrence is not None
    assert cases[0].occurrence.tick == 5


def test_case_status_mapping_is_not_a_verdict() -> None:
    assert currentness_for_status("open") == "current"
    assert currentness_for_status("apparently_resolved") == "not_current"
    assert currentness_for_status("invented") == "unknown"


def test_dispute_association_requires_same_owner_reference() -> None:
    rows = _dispute_rows()
    associated = associate_disputes(
        rows,
        owner_reference_map={("agent-x", "orgc-one"): _ORG_ONE},
    )
    assert associated == ()
    associated = associate_disputes(
        rows, owner_reference_map=_maps().owner_concept_map
    )
    assert {item.record_kind for item in associated} >= {"case", "claim"}

