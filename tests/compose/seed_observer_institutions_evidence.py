"""Publish constructed V4-61 institution-explorer evidence for Compose lanes.

Test-only authored rows run through the same production composer and filesystem
publisher as the durable producer. The helper never writes speech bodies,
credentials, or researcher objective-alignment classifications.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import dataclass
from pathlib import Path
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
from experiments.observer_institutions_publication import (
    ContributorMaps,
    build_observer_institutions_publication,
)
from persistence.observer_institutions_filesystem import create_institution_writer
from simulation.observer_institutions import InstitutionLineageData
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
_ORG_FOUR = "org-" + "4" * 16
_DIGEST = "a" * 64
_CASE_REF = "c" * 64
_CASE_REF_TWO = "d" * 64


@dataclass(frozen=True, slots=True)
class InstitutionsSeed:
    run_id: str
    boundary: int
    organization_id: str
    related_organization_id: str
    case_row_id: str
    agreement_row_id: str
    transition_id: str


def _snapshot(run_id: str, boundary: int) -> OrganizationSnapshot:
    candidate = OrganizationCandidateRecord(
        organization_id=_ORG_ONE,
        creation_tick=1,
        first_tick=1,
        last_tick=min(7, boundary),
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
                last_tick=min(7, boundary),
                strength=0.5,
                owner_support_count=2,
            ),
            OrganizationMemberRecord(
                member_id="agent-b",
                status="disputed",
                basis="testimony",
                temporal_scope="ongoing",
                first_tick=2,
                last_tick=min(7, boundary),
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
                last_tick=min(7, boundary),
            ),
            OrganizationStructuralRecord(
                kind="procedure",
                anchor_id="procedure-a",
                status="reported",
                first_tick=3,
                last_tick=min(6, boundary),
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
                decided_tick=min(4, boundary),
                window_end_tick=min(5, boundary),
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
        first_tick=min(5, boundary),
        last_tick=min(7, boundary),
        status="partial",
        temporal_scope="ongoing",
        self_identified=False,
    )
    third = OrganizationCandidateRecord(
        organization_id=_ORG_STUB,
        creation_tick=5,
        first_tick=min(5, boundary),
        last_tick=min(7, boundary),
        status="recognized",
        temporal_scope="ongoing",
        self_identified=False,
    )
    fourth = OrganizationCandidateRecord(
        organization_id=_ORG_FOUR,
        creation_tick=5,
        first_tick=min(5, boundary),
        last_tick=min(7, boundary),
        status="recognized",
        temporal_scope="ongoing",
        self_identified=False,
    )
    return OrganizationSnapshot(
        schema_version=ORGANIZATION_SNAPSHOT_SCHEMA_VERSION,
        policy_version=ORGANIZATION_SNAPSHOT_POLICY_VERSION,
        run_id=run_id,
        input_revision="rev-one",
        generated_tick=boundary,
        publication_id="org-edge-" + "a" * 16,
        coverage=OrganizationCoverage(observed=4, expected=4, ratio=1.0),
        candidates=(candidate, second, third, fourth),
        edges=(
            OrganizationLineageEdgeRecord(
                kind="split", tick=min(5, boundary), from_id=_ORG_ONE, to_id=_ORG_TWO
            ),
            OrganizationLineageEdgeRecord(
                kind="split",
                tick=min(5, boundary),
                from_id=_ORG_ONE,
                to_id=_ORG_STUB,
            ),
            OrganizationLineageEdgeRecord(
                kind="merge",
                tick=min(6, boundary),
                from_id=_ORG_TWO,
                to_id=_ORG_ONE,
            ),
            OrganizationLineageEdgeRecord(
                kind="merge",
                tick=min(6, boundary),
                from_id=_ORG_FOUR,
                to_id=_ORG_ONE,
            ),
        ),
    )


def _dispute_rows() -> SimpleNamespace:
    case = SimpleNamespace(
        owner_id="agent-a",
        case_ref=_CASE_REF,
        status="open",
        first_tick=3,
        last_tick=6,
        party_ids=("agent-a", "agent-b"),
    )
    competing = SimpleNamespace(
        owner_id="agent-b",
        case_ref=_CASE_REF,
        status="apparently_resolved",
        first_tick=3,
        last_tick=6,
        party_ids=("agent-a", "agent-b"),
    )
    return SimpleNamespace(
        cases=(case, competing),
        authority_references=(
            SimpleNamespace(
                owner_id="agent-a",
                case_ref=_CASE_REF,
                reference_id="orgc-one",
            ),
            SimpleNamespace(
                owner_id="agent-b",
                case_ref=_CASE_REF,
                reference_id="orgc-one",
            ),
        ),
        claims=(
            SimpleNamespace(
                owner_id="agent-a",
                case_ref=_CASE_REF,
                first_tick=3,
                last_tick=4,
            ),
        ),
        rule_references=(
            SimpleNamespace(owner_id="agent-a", case_ref=_CASE_REF),
        ),
        resolutions=(
            SimpleNamespace(
                owner_id="agent-a", case_ref=_CASE_REF, status="proposed"
            ),
        ),
        responses=(
            SimpleNamespace(
                owner_id="agent-a", case_ref=_CASE_REF, kind="accept"
            ),
        ),
    )


def _owner_rows() -> tuple[Any, ...]:
    concept = SimpleNamespace(organization_id="orgc-one")
    role = SimpleNamespace(
        owner_id="agent-a",
        organization_id="orgc-one",
        office_id="office-keeper",
        occupant_ids=("agent-b", "agent-c"),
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
            ("agent-b", "orgc-one"): _ORG_ONE,
        },
        owner_party_map={
            ("agent-a", "orgc-one"): _ORG_ONE,
            ("agent-a", "office-keeper"): _ORG_ONE,
        },
        owner_default_org={"agent-a": _ORG_ONE, "agent-b": _ORG_ONE},
    )


def _event(tick: int) -> object:
    frame = DisputeFrame(
        act=DisputeAct.CLAIM,
        case_ref=_CASE_REF,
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
        event_id=SimpleNamespace(value="evt-v461-constructed"),
        tick=tick,
        sequence=1,
        details=SimpleNamespace(
            utterance=SimpleNamespace(
                content=SimpleNamespace(relations=(relation,))
            )
        ),
    )


def publish_seed(
    root: Path | str,
    *,
    run_id: str,
    boundary: int,
    predecessor_publication_hash: str | None = None,
) -> InstitutionsSeed:
    tick = max(0, boundary - 1)
    publication = build_observer_institutions_publication(
        run_id=run_id,
        boundary=boundary,
        predecessor_publication_hash=predecessor_publication_hash,
        organization_snapshot=_snapshot(run_id, boundary),
        owner_rows=_owner_rows(),
        contributor_maps=_maps(),
        source_digests={"organization": _DIGEST},
        dispute_rows=_dispute_rows(),
        formal_rule_rows=SimpleNamespace(
            rules=(
                SimpleNamespace(
                    owner_id="agent-a", rule_id="rule-one", status="recognized"
                ),
            ),
            responses=(),
        ),
        diplomacy_rows=SimpleNamespace(
            treaties=(
                SimpleNamespace(
                    owner_token="agent-a",
                    party_tokens=("orgc-one", "orgc-two"),
                    opened_tick=2,
                    last_tick=min(7, boundary),
                    current_version_id="version-one",
                ),
            ),
            instruments=(),
        ),
        committed_events=(_event(tick),),
    )
    create_institution_writer(root).publish(publication)
    case_row = next(
        row
        for row in publication.rows
        if row.kind == "dispute_rule"
        and getattr(row.data, "record_kind", None) == "case"
    )
    agreement_row = next(
        row for row in publication.rows if row.kind == "agreement"
    )
    lineage_row = next(
        row for row in publication.rows if row.kind == "lineage"
    )
    return InstitutionsSeed(
        run_id=run_id,
        boundary=boundary,
        organization_id=_ORG_ONE,
        related_organization_id=_ORG_TWO,
        case_row_id=case_row.row_id,
        agreement_row_id=agreement_row.row_id,
        transition_id=cast(
            InstitutionLineageData, lineage_row.data
        ).transition_id,
    )


async def _journal_commit_hash(
    database_url: str, run_id: str, boundary: int
) -> str:
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from persistence import create_tick_journal_repository
    from simulation.clock import Tick
    from simulation.models import RunId

    engine = create_async_engine(database_url)
    try:
        factory = async_sessionmaker(engine, expire_on_commit=False)
        journal = create_tick_journal_repository(factory)
        commit = await journal.get_tick_commit(
            RunId(run_id), Tick(boundary - 1)
        )
        if commit is None:
            raise SystemExit("institutions_seed_commit_missing")
        return commit.commit_hash.value
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--boundary", type=int, required=True)
    parser.add_argument("--database-url")
    args = parser.parse_args(argv)
    predecessor = None
    if args.database_url:
        predecessor = asyncio.run(
            _journal_commit_hash(
                args.database_url, args.run_id, args.boundary
            )
        )
    seed = publish_seed(
        args.root,
        run_id=args.run_id,
        boundary=args.boundary,
        predecessor_publication_hash=predecessor,
    )
    print(
        json.dumps(
            {
                "run_id": seed.run_id,
                "boundary": seed.boundary,
                "organization_id": seed.organization_id,
                "related_organization_id": seed.related_organization_id,
                "case_row_id": seed.case_row_id,
                "agreement_row_id": seed.agreement_row_id,
                "transition_id": seed.transition_id,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":  # pragma: no cover - helper entrypoint
    raise SystemExit(main())
