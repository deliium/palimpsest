"""Detached organization-lineage boundary projection."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Literal

import pytest

from agents.cognition.organization_lineage_communication import (
    OrganizationLifecycleDeclaration,
    OrganizationLifecycleKind,
    organization_lifecycle_relation,
)
from agents.models import AgentId
from simulation.clock import Tick
from simulation.lifecycle import TickEventRecord, TickResult
from simulation.organization_lineage_evidence import (
    MAX_ORGANIZATION_LINEAGE_BOUNDARY_ROWS,
    OrganizationLineageBoundary,
    OrganizationLineageCoverageRow,
    OrganizationLineageEvidenceError,
    OrganizationLineagePhysicalFact,
    canonical_organization_lineage_boundary_bytes,
    finalize_organization_lineage_boundary,
    organization_lineage_concept_key,
    project_organization_lineage_declarations,
    project_organization_lineage_owner,
    project_organization_lineage_physical_facts,
)
from simulation.registrations import AgentRegistration
from tests.unit.organization_agency_helpers import OWNER, concept_ledger
from world.communications import (
    CommunicationRelation,
    CommunicationSourceBasis,
    origin_utterance,
    retell_utterance,
)
from world.effects import ActionCause, SystemCause, SystemEffectFamily
from world.events import (
    EVENT_SCHEMA_REPLAY_V5,
    Talked,
    Waited,
    WorldEvent,
    build_occurrence_context,
    make_physical_replayable_event,
)
from world.identifiers import EntityId, EventId, RequestId, WorldId, WorldRevision

pytestmark = pytest.mark.unit

_RUN = "run-lineage-1"
_WORLD = WorldId("world-1")


def _regs() -> tuple[AgentRegistration, ...]:
    return (
        AgentRegistration(AgentId("ada"), EntityId("body-ada")),
        AgentRegistration(AgentId("ben"), EntityId("body-ben")),
    )


def _event(
    *,
    event_id: str,
    sequence: int,
    details: object,
    actor_id: EntityId | None = None,
    tick: int = 0,
    revision: int = 1,
) -> WorldEvent:
    request_id = RequestId(f"req-{event_id}")
    if actor_id is None:
        cause: ActionCause | SystemCause = SystemCause(
            request_id,
            SystemEffectFamily.LIFECYCLE,
            EntityId("system-1"),
            sequence,
        )
    else:
        cause = ActionCause(request_id, actor_id)
    occurrence = build_occurrence_context(
        details,  # type: ignore[arg-type]
        origin_location_id=EntityId("loc-a"),
    )
    return make_physical_replayable_event(
        event_id=EventId(event_id),
        run_id=_RUN,
        world_id=_WORLD,
        tick=tick,
        sequence=sequence,
        cause=cause,
        resulting_revision=WorldRevision(revision),
        details=details,  # type: ignore[arg-type]
        occurrence=occurrence,
        schema_version=EVENT_SCHEMA_REPLAY_V5,
    )


def _declaration_relation(
    *,
    kind: OrganizationLifecycleKind = OrganizationLifecycleKind.DISSOLVE,
    predecessors: tuple[str, ...] = ("orgc-0123456789abcdef",),
    successors: tuple[str, ...] = (),
    effective_tick: int | None = None,
) -> CommunicationRelation:
    return organization_lifecycle_relation(
        OrganizationLifecycleDeclaration(
            kind=kind,
            predecessor_ids=predecessors,
            successor_ids=successors,
            effective_tick=effective_tick,
        )
    )


def _talked(
    *,
    communication_id: str = "talk-1",
    relations: tuple[CommunicationRelation, ...] = (),
    forward: bool = False,
) -> Talked:
    if forward:
        prior = origin_utterance(
            text="root",
            speaker_id=EntityId("body-ada"),
            communication_id="root-1",
            relations=relations,
            source_basis=CommunicationSourceBasis.UNREFERENCED,
        )
        utterance = retell_utterance(
            prior=prior,
            speaker_id=EntityId("body-ben"),
            communication_id=communication_id,
            text="forward",
            source_basis=CommunicationSourceBasis.UNREFERENCED,
        )
        return Talked(
            recipient_id=EntityId("body-ada"),
            utterance=utterance,
        )
    return Talked(
        recipient_id=EntityId("body-ben"),
        utterance=origin_utterance(
            text="hello",
            speaker_id=EntityId("body-ada"),
            communication_id=communication_id,
            relations=relations,
            source_basis=CommunicationSourceBasis.UNREFERENCED,
        ),
    )


def _tick_result(
    *events: WorldEvent, tick: int = 0, revision: int = 1
) -> TickResult:
    return TickResult(
        tick=Tick(tick),
        resulting_tick=Tick(tick + 1),
        base_revision=WorldRevision(revision - 1 if revision > 0 else 0),
        resulting_revision=WorldRevision(revision),
        resolutions=(),
        events=tuple(
            TickEventRecord(sequence=event.sequence, event=event) for event in events
        ),
    )


def test_empty_ledger_is_captured_without_rows() -> None:
    from agents.cognition import OrganizationConceptLedger

    ledger = OrganizationConceptLedger(owner_id=OWNER, concepts=())
    coverage, concepts, edges, claims = project_organization_lineage_owner(
        run_id=_RUN,
        owner_agent_id=OWNER.value,
        organization_concepts=ledger,
        observed_boundary=0,
        coverage_status="captured",
    )
    assert coverage.status == "captured"
    assert concepts == ()
    assert edges == ()
    assert claims == ()


def test_missing_and_terminal_coverage_emit_no_rows() -> None:
    statuses: tuple[
        Literal[
            "owner_missing",
            "owner_terminal",
            "owner_ledger_unavailable",
        ],
        ...,
    ] = (
        "owner_missing",
        "owner_terminal",
        "owner_ledger_unavailable",
    )
    for status in statuses:
        coverage, concepts, edges, claims = project_organization_lineage_owner(
            run_id=_RUN,
            owner_agent_id=OWNER.value,
            organization_concepts=None,
            observed_boundary=3,
            coverage_status=status,
        )
        assert coverage == OrganizationLineageCoverageRow(
            owner_agent_id=OWNER.value, status=status
        )
        assert concepts == ()
        assert edges == ()
        assert claims == ()


def test_owner_projection_exports_opaque_claims_and_native_edges() -> None:
    from dataclasses import replace

    from agents.cognition import OrganizationConceptLedger

    base = concept_ledger(
        resource_anchor="repo-1",
        record_anchor="artifact-1",
        tick=4,
    )
    concept = base.concepts[0]
    ledger = OrganizationConceptLedger(
        owner_id=base.owner_id,
        concepts=(replace(concept, lineage=()),),
        lineage=concept.lineage,
    )
    coverage, concepts, edges, claims = project_organization_lineage_owner(
        run_id=_RUN,
        owner_agent_id=OWNER.value,
        organization_concepts=ledger,
        observed_boundary=4,
        coverage_status="captured",
    )
    assert coverage.status == "captured"
    assert len(concepts) == 1
    assert concepts[0].lifecycle_marker == "other"
    assert concepts[0].concept_key == organization_lineage_concept_key(
        run_id=_RUN,
        owner_agent_id=OWNER.value,
        organization_id=concepts[0].organization_id,
    )
    assert any(edge.kind == "emerged" for edge in edges)
    lanes = {claim.lane for claim in claims}
    assert {"record", "resource", "membership"} <= lanes
    assert all(len(claim.reference) == 64 for claim in claims)
    assert all(
        all(len(digest) == 64 for digest in claim.evidence_ref_digests)
        for claim in claims
    )


def test_foreign_owner_ledger_fails_closed() -> None:
    ledger = concept_ledger(owner=AgentId("other"))
    with pytest.raises(
        OrganizationLineageEvidenceError,
        match="organization_lineage_evidence_owner_invalid",
    ):
        project_organization_lineage_owner(
            run_id=_RUN,
            owner_agent_id=OWNER.value,
            organization_concepts=ledger,
            observed_boundary=1,
            coverage_status="captured",
        )


def test_direct_delivery_projects_declaration() -> None:
    relation = _declaration_relation()
    talked = _talked(relations=(relation,))
    event = _event(
        event_id="evt-1",
        sequence=0,
        details=talked,
        actor_id=EntityId("body-ada"),
        tick=2,
        revision=3,
    )
    batch = project_organization_lineage_declarations(
        _tick_result(event, tick=2, revision=3),
        _regs(),
        run_id=_RUN,
        observed_boundary=3,
    )
    assert len(batch.receipts) == 1
    receipt = batch.receipts[0]
    assert receipt.carrier == "direct_delivery"
    assert receipt.kind == "dissolve"
    assert receipt.speaker_agent_id == "ada"
    assert receipt.observed_boundary == 3
    assert receipt.effective_tick is None


def test_forwarded_testimony_is_distinct_from_direct() -> None:
    relation = _declaration_relation(
        kind=OrganizationLifecycleKind.CREATE_SUCCESSOR,
        predecessors=("orgc-0123456789abcdef",),
        successors=("orgc-1123456789abcdef",),
    )
    event = _event(
        event_id="evt-2",
        sequence=0,
        details=_talked(relations=(relation,), forward=True, communication_id="fwd-1"),
        actor_id=EntityId("body-ben"),
        tick=4,
        revision=5,
    )
    batch = project_organization_lineage_declarations(
        _tick_result(event, tick=4, revision=5),
        _regs(),
        run_id=_RUN,
        observed_boundary=5,
    )
    assert len(batch.receipts) == 1
    assert batch.receipts[0].carrier == "forwarded_testimony"
    direct = project_organization_lineage_declarations(
        _tick_result(
            _event(
                event_id="evt-3",
                sequence=0,
                details=_talked(relations=(relation,), communication_id="dir-1"),
                actor_id=EntityId("body-ada"),
                tick=4,
                revision=5,
            ),
            tick=4,
            revision=5,
        ),
        _regs(),
        run_id=_RUN,
        observed_boundary=5,
    )
    assert direct.receipts[0].predecessor_tokens != batch.receipts[0].predecessor_tokens


def test_undelivered_wait_is_ignored_while_talk_projects() -> None:
    relation = _declaration_relation()
    talk = _event(
        event_id="evt-talk",
        sequence=0,
        details=_talked(relations=(relation,)),
        actor_id=EntityId("body-ada"),
        tick=1,
        revision=2,
    )
    wait = _event(
        event_id="evt-wait",
        sequence=1,
        details=Waited(),
        actor_id=EntityId("body-ada"),
        tick=1,
        revision=2,
    )
    batch = project_organization_lineage_declarations(
        _tick_result(talk, wait, tick=1, revision=2),
        _regs(),
        run_id=_RUN,
        observed_boundary=2,
    )
    assert len(batch.receipts) == 1
    assert batch.ignored_unrelated_count >= 1


def test_multiple_lineage_atoms_reject_utterance() -> None:
    first = _declaration_relation()
    second = _declaration_relation(
        kind=OrganizationLifecycleKind.CREATE_SUCCESSOR,
        predecessors=("orgc-0123456789abcdef",),
        successors=("orgc-1123456789abcdef",),
    )
    event = _event(
        event_id="evt-multi",
        sequence=0,
        details=_talked(relations=(first, second)),
        actor_id=EntityId("body-ada"),
    )
    batch = project_organization_lineage_declarations(
        _tick_result(event),
        _regs(),
        run_id=_RUN,
        observed_boundary=1,
    )
    assert batch.receipts == ()
    assert batch.multi_atom_rejected_count == 1


def test_malformed_lineage_atom_is_counted() -> None:
    bad = CommunicationRelation(
        subject="org_ln_v1",
        predicate="split",
        object="not-canonical",
    )
    event = _event(
        event_id="evt-bad",
        sequence=0,
        details=_talked(relations=(bad,)),
        actor_id=EntityId("body-ada"),
    )
    batch = project_organization_lineage_declarations(
        _tick_result(event),
        _regs(),
        run_id=_RUN,
        observed_boundary=1,
    )
    assert batch.receipts == ()
    assert batch.malformed_atom_count == 1


def test_future_effective_tick_rejected_for_direct_delivery() -> None:
    relation = _declaration_relation(effective_tick=9)
    event = _event(
        event_id="evt-future",
        sequence=0,
        details=_talked(relations=(relation,)),
        actor_id=EntityId("body-ada"),
        tick=2,
        revision=3,
    )
    batch = project_organization_lineage_declarations(
        _tick_result(event, tick=2, revision=3),
        _regs(),
        run_id=_RUN,
        observed_boundary=3,
    )
    assert batch.receipts == ()
    assert batch.future_effective_rejected_count == 1


def test_run_mismatch_fails_closed() -> None:
    relation = _declaration_relation()
    event = _event(
        event_id="evt-run",
        sequence=0,
        details=_talked(relations=(relation,)),
        actor_id=EntityId("body-ada"),
    )
    with pytest.raises(
        OrganizationLineageEvidenceError,
        match="organization_lineage_evidence_run_mismatch",
    ):
        project_organization_lineage_declarations(
            _tick_result(event),
            _regs(),
            run_id="other-run",
            observed_boundary=1,
        )


def test_physical_facts_match_exact_kind_and_id() -> None:
    artifact = SimpleNamespace(
        artifact_id=SimpleNamespace(value="artifact-1"),
        holder_id=SimpleNamespace(value="body-ada"),
        custodian_repository_id=SimpleNamespace(value="repo-1"),
    )
    repository = SimpleNamespace(
        repository_id=SimpleNamespace(value="repo-1"),
        member_artifact_ids=(SimpleNamespace(value="artifact-1"),),
    )
    facts = SimpleNamespace(artifacts=(artifact,), repositories=(repository,))
    rows = project_organization_lineage_physical_facts(
        run_id=_RUN,
        observed_boundary=2,
        objective_facts=facts,
        claim_anchor_kinds={
            "artifact": frozenset({"artifact-1"}),
            "repository": frozenset({"repo-1"}),
        },
    )
    kinds = {row.fact_kind for row in rows}
    assert kinds == {
        "artifact_holder",
        "artifact_repository",
        "repository_member",
    }
    negative = project_organization_lineage_physical_facts(
        run_id=_RUN,
        observed_boundary=2,
        objective_facts=facts,
        claim_anchor_kinds={
            "artifact": frozenset({"repo-1"}),
            "repository": frozenset({"artifact-1"}),
        },
    )
    assert negative == ()


def test_boundary_budget_overflow_rejects_whole_boundary() -> None:
    coverage = tuple(
        OrganizationLineageCoverageRow(
            owner_agent_id=f"agent-{index:04d}", status="owner_missing"
        )
        for index in range(MAX_ORGANIZATION_LINEAGE_BOUNDARY_ROWS + 1)
    )
    boundary = OrganizationLineageBoundary(
        run_id=_RUN,
        config_fingerprint="config-digest",
        boundary_tick=0,
        revision=0,
        coverage=coverage,
        concepts=(),
        native_edges=(),
        claims=(),
        declarations=(),
        physical_facts=(),
        batch=None,
    )
    with pytest.raises(
        OrganizationLineageEvidenceError,
        match="organization_lineage_evidence_budget_overflow",
    ):
        finalize_organization_lineage_boundary(boundary)


def test_canonical_bytes_are_stable() -> None:
    boundary = OrganizationLineageBoundary(
        run_id=_RUN,
        config_fingerprint="config-digest",
        boundary_tick=0,
        revision=0,
        coverage=(
            OrganizationLineageCoverageRow(
                owner_agent_id="ada", status="owner_ledger_unavailable"
            ),
        ),
        concepts=(),
        native_edges=(),
        claims=(),
        declarations=(),
        physical_facts=(
            OrganizationLineagePhysicalFact(
                run_id=_RUN,
                observed_boundary=0,
                fact_kind="artifact_holder",
                anchor_id="artifact-1",
                physical_ref="a" * 64,
            ),
        ),
        batch=None,
    )
    first = canonical_organization_lineage_boundary_bytes(boundary)
    second = canonical_organization_lineage_boundary_bytes(boundary)
    assert first == second
    assert first.startswith(b"{")
