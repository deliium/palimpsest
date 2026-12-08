"""Detached organization-politics receipt projection."""

from __future__ import annotations

import pytest

from agents.cognition.organization_agency import (
    OrganizationAgencyEffect,
    OrganizationOperationDomain,
)
from agents.cognition.organization_agency_communication import (
    OrganizationAgencyAct,
    OrganizationAgencyClaim,
    organization_agency_claim_relation,
)
from agents.cognition.organization_operations import OrganizationOperationAct
from agents.cognition.organization_operations_communication import (
    OrganizationOperationClaim,
    organization_operation_claim_relation,
)
from agents.models import AgentId
from simulation.clock import Tick
from simulation.lifecycle import TickEventRecord, TickResult
from simulation.organization_politics_evidence import (
    OrganizationPoliticsEvidenceError,
    PoliticsAgencyDeclarationReceipt,
    PoliticsBenefitReceipt,
    PoliticsDeathReceipt,
    PoliticsOperationDeclarationReceipt,
    normalize_agency_claim_key,
    project_organization_politics_receipts,
    quarantine_conflicting_declaration_roots,
)
from simulation.registrations import AgentRegistration
from world.communications import (
    CommunicationContent,
    CommunicationId,
    CommunicationSourceBasis,
    DeclaredTransmission,
    StructuredUtterance,
    origin_utterance,
    retell_utterance,
)
from world.effects import ActionCause, DeathCause, SystemCause, SystemEffectFamily
from world.events import (
    EVENT_SCHEMA_REPLAY_V5,
    Died,
    Helped,
    Talked,
    Told,
    Waited,
    WorldEvent,
    build_occurrence_context,
    make_physical_replayable_event,
)
from world.identifiers import EntityId, EventId, RequestId, WorldId, WorldRevision
from world.models import LifeStatus

pytestmark = pytest.mark.unit

_RUN = "run-politics-1"
_WORLD = WorldId("world-1")
_REF = "a" * 16
_TERMS = "b" * 16


def _regs() -> tuple[AgentRegistration, ...]:
    return (
        AgentRegistration(AgentId("agent-a"), EntityId("body-a")),
        AgentRegistration(AgentId("agent-b"), EntityId("body-b")),
        AgentRegistration(AgentId("agent-c"), EntityId("body-c")),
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


def _tick_result(*events: WorldEvent, tick: int = 0, revision: int = 1) -> TickResult:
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


def _propose_claim() -> OrganizationAgencyClaim:
    return OrganizationAgencyClaim(
        act=OrganizationAgencyAct.PROPOSE,
        proposal_ref=_REF,
        revision=1,
        domain=OrganizationOperationDomain.PROCEDURE_ACTION,
        effect=OrganizationAgencyEffect.NONE,
        terms_ref=_TERMS,
    )


def _support_claim() -> OrganizationAgencyClaim:
    return OrganizationAgencyClaim(
        act=OrganizationAgencyAct.SUPPORT,
        proposal_ref=_REF,
        revision=1,
        stance="support",
    )


def _assign_claim() -> OrganizationOperationClaim:
    return OrganizationOperationClaim(
        act=OrganizationOperationAct.ASSIGN,
        stance="assigned",
        target_ref=_REF,
        authority_ref=_TERMS,
    )


def test_direct_rooted_agency_and_operation_receipts() -> None:
    speaker = EntityId("body-a")
    listener = EntityId("body-b")
    agency = organization_agency_claim_relation(_propose_claim())
    operation = organization_operation_claim_relation(_assign_claim())
    talked = Talked(
        recipient_id=listener,
        utterance=origin_utterance(
            text="claim",
            speaker_id=speaker,
            communication_id="comm-agency",
            relations=(agency,),
        ),
    )
    told = Told(
        recipient_id=listener,
        utterance=origin_utterance(
            text="op",
            speaker_id=speaker,
            communication_id="comm-op",
            relations=(operation,),
        ),
    )
    batch = project_organization_politics_receipts(
        _tick_result(
            _event(event_id="e1", sequence=0, details=talked, actor_id=speaker),
            _event(event_id="e2", sequence=1, details=told, actor_id=speaker),
        ),
        _regs(),
        run_id=_RUN,
    )
    assert len(batch.receipts) == 2
    agency_receipt = batch.receipts[0]
    operation_receipt = batch.receipts[1]
    assert type(agency_receipt) is PoliticsAgencyDeclarationReceipt
    assert agency_receipt.first_person is True
    assert agency_receipt.act == "propose"
    assert agency_receipt.proposal_ref == _REF
    assert agency_receipt.actor_id == "agent-a"
    assert agency_receipt.recipient_id == "agent-b"
    assert "claim" not in repr(agency_receipt)
    assert type(operation_receipt) is PoliticsOperationDeclarationReceipt
    assert operation_receipt.first_person is True
    assert operation_receipt.act == "assign"
    assert operation_receipt.label_token_digest is None


def test_forged_immediate_speaker_is_not_first_person() -> None:
    speaker = EntityId("body-a")
    listener = EntityId("body-b")
    relation = organization_agency_claim_relation(_support_claim())
    forged = StructuredUtterance(
        content=CommunicationContent(text="x", relations=(relation,)),
        declared=DeclaredTransmission(
            communication_id=CommunicationId("comm-forged"),
            immediate_source_id=EntityId("body-c"),
            parent_communication_id=None,
            root_communication_id=CommunicationId("comm-forged"),
            source_agent_chain=(EntityId("body-c"),),
            hop_count=0,
            sender_confidence=1.0,
            source_basis=CommunicationSourceBasis.UNREFERENCED,
        ),
    )
    batch = project_organization_politics_receipts(
        _tick_result(
            _event(
                event_id="e1",
                sequence=0,
                details=Talked(recipient_id=listener, utterance=forged),
                actor_id=speaker,
            )
        ),
        _regs(),
        run_id=_RUN,
    )
    assert len(batch.receipts) == 1
    receipt = batch.receipts[0]
    assert type(receipt) is PoliticsAgencyDeclarationReceipt
    assert receipt.first_person is False
    assert batch.relay_excluded_count == 1


def test_relay_keeps_ancestral_declaration_without_independent_support() -> None:
    origin_speaker = EntityId("body-a")
    relay_speaker = EntityId("body-b")
    listener = EntityId("body-c")
    prior = origin_utterance(
        text="prior",
        speaker_id=origin_speaker,
        communication_id="comm-root",
        relations=(organization_agency_claim_relation(_support_claim()),),
    )
    relayed = retell_utterance(
        prior=prior,
        speaker_id=relay_speaker,
        communication_id="comm-relay",
        relations=(organization_agency_claim_relation(_support_claim()),),
    )
    batch = project_organization_politics_receipts(
        _tick_result(
            _event(
                event_id="e1",
                sequence=0,
                details=Told(recipient_id=listener, utterance=relayed),
                actor_id=relay_speaker,
            )
        ),
        _regs(),
        run_id=_RUN,
    )
    assert len(batch.receipts) == 1
    receipt = batch.receipts[0]
    assert type(receipt) is PoliticsAgencyDeclarationReceipt
    assert receipt.first_person is False
    assert receipt.declared_root == "comm-root"
    assert batch.relay_excluded_count == 1


def test_duplicate_relation_family_is_excluded() -> None:
    speaker = EntityId("body-a")
    listener = EntityId("body-b")
    first = organization_agency_claim_relation(_support_claim())
    second = organization_agency_claim_relation(
        OrganizationAgencyClaim(
            act=OrganizationAgencyAct.OPPOSE,
            proposal_ref=_REF,
            revision=1,
            stance="oppose",
        )
    )
    batch = project_organization_politics_receipts(
        _tick_result(
            _event(
                event_id="e1",
                sequence=0,
                details=Talked(
                    recipient_id=listener,
                    utterance=origin_utterance(
                        text="dup",
                        speaker_id=speaker,
                        communication_id="comm-dup",
                        relations=(first, second),
                    ),
                ),
                actor_id=speaker,
            )
        ),
        _regs(),
        run_id=_RUN,
    )
    assert batch.receipts == ()
    assert batch.duplicate_frame_excluded_count == 1


def test_ambiguous_actor_mapping_skips_without_hard_fail() -> None:
    speaker = EntityId("body-z")
    listener = EntityId("body-b")
    batch = project_organization_politics_receipts(
        _tick_result(
            _event(
                event_id="e1",
                sequence=0,
                details=Talked(
                    recipient_id=listener,
                    utterance=origin_utterance(
                        text="x",
                        speaker_id=speaker,
                        communication_id="comm-amb",
                        relations=(
                            organization_agency_claim_relation(_support_claim()),
                        ),
                    ),
                ),
                actor_id=speaker,
            )
        ),
        _regs(),
        run_id=_RUN,
    )
    assert batch.receipts == ()
    assert batch.ambiguous_actor_count == 1


def test_positive_help_projects_and_zero_or_self_help_ignored() -> None:
    helper = EntityId("body-a")
    target = EntityId("body-b")
    positive = Helped(
        target_id=target,
        health_delta=1.0,
        resulting_target_health=11.0,
        helper_fatigue_delta=0.5,
        resulting_helper_fatigue=0.5,
    )
    zero = Helped(
        target_id=target,
        health_delta=0.0,
        resulting_target_health=10.0,
        helper_fatigue_delta=0.5,
        resulting_helper_fatigue=0.5,
    )
    self_help = Helped(
        target_id=helper,
        health_delta=1.0,
        resulting_target_health=11.0,
        helper_fatigue_delta=0.5,
        resulting_helper_fatigue=0.5,
    )
    batch = project_organization_politics_receipts(
        _tick_result(
            _event(event_id="e1", sequence=0, details=positive, actor_id=helper),
            _event(event_id="e2", sequence=1, details=zero, actor_id=helper),
            _event(event_id="e3", sequence=2, details=self_help, actor_id=helper),
        ),
        _regs(),
        run_id=_RUN,
    )
    assert len(batch.receipts) == 1
    receipt = batch.receipts[0]
    assert type(receipt) is PoliticsBenefitReceipt
    assert receipt.actor_id == "agent-a"
    assert receipt.recipient_id == "agent-b"
    assert batch.ignored_unrelated_count == 2


def test_death_uses_body_id_not_event_actor() -> None:
    details = Died(
        body_id=EntityId("body-c"),
        death_cause=DeathCause.LIFESPAN,
        resulting_life_status=LifeStatus.DEAD,
    )
    batch = project_organization_politics_receipts(
        _tick_result(_event(event_id="e1", sequence=0, details=details, actor_id=None)),
        _regs(),
        run_id=_RUN,
    )
    assert len(batch.receipts) == 1
    receipt = batch.receipts[0]
    assert type(receipt) is PoliticsDeathReceipt
    assert receipt.actor_id == "agent-c"


def test_unrelated_events_are_ignored() -> None:
    batch = project_organization_politics_receipts(
        _tick_result(
            _event(
                event_id="e1",
                sequence=0,
                details=Waited(),
                actor_id=EntityId("body-a"),
            )
        ),
        _regs(),
        run_id=_RUN,
    )
    assert batch.receipts == ()
    assert batch.ignored_unrelated_count == 1


def test_wrong_run_and_revision_fail_closed() -> None:
    helper = EntityId("body-a")
    details = Helped(
        target_id=EntityId("body-b"),
        health_delta=1.0,
        resulting_target_health=11.0,
        helper_fatigue_delta=0.5,
        resulting_helper_fatigue=0.5,
    )
    with pytest.raises(
        OrganizationPoliticsEvidenceError,
        match="organization_politics_evidence_run_mismatch",
    ):
        project_organization_politics_receipts(
            _tick_result(
                _event(event_id="e1", sequence=0, details=details, actor_id=helper)
            ),
            _regs(),
            run_id="other-run",
        )
    tick_result = _tick_result(
        _event(event_id="e1", sequence=0, details=details, actor_id=helper)
    )
    object.__setattr__(
        tick_result.events[0].event, "resulting_revision", WorldRevision(99)
    )
    with pytest.raises(
        OrganizationPoliticsEvidenceError,
        match="organization_politics_evidence_revision_mismatch",
    ):
        project_organization_politics_receipts(
            tick_result,
            _regs(),
            run_id=_RUN,
        )


def test_duplicate_event_ids_fail_closed() -> None:
    helper = EntityId("body-a")
    details = Helped(
        target_id=EntityId("body-b"),
        health_delta=1.0,
        resulting_target_health=11.0,
        helper_fatigue_delta=0.5,
        resulting_helper_fatigue=0.5,
    )
    tick_result = _tick_result(
        _event(event_id="e1", sequence=0, details=details, actor_id=helper),
        _event(event_id="e2", sequence=1, details=details, actor_id=helper),
    )
    object.__setattr__(
        tick_result.events[1].event, "event_id", tick_result.events[0].event.event_id
    )
    with pytest.raises(
        OrganizationPoliticsEvidenceError,
        match="organization_politics_evidence_duplicate_event",
    ):
        project_organization_politics_receipts(
            tick_result,
            _regs(),
            run_id=_RUN,
        )


def test_deterministic_family_order() -> None:
    speaker = EntityId("body-a")
    listener = EntityId("body-b")
    help_event = _event(
        event_id="e-help",
        sequence=0,
        details=Helped(
            target_id=listener,
            health_delta=1.0,
            resulting_target_health=11.0,
            helper_fatigue_delta=0.5,
            resulting_helper_fatigue=0.5,
        ),
        actor_id=speaker,
    )
    death_event = _event(
        event_id="e-death",
        sequence=1,
        details=Died(
            body_id=EntityId("body-c"),
            death_cause=DeathCause.LIFESPAN,
            resulting_life_status=LifeStatus.DEAD,
        ),
        actor_id=None,
    )
    agency_event = _event(
        event_id="e-agency",
        sequence=2,
        details=Talked(
            recipient_id=listener,
            utterance=origin_utterance(
                text="a",
                speaker_id=speaker,
                communication_id="comm-a",
                relations=(organization_agency_claim_relation(_support_claim()),),
            ),
        ),
        actor_id=speaker,
    )
    op_event = _event(
        event_id="e-op",
        sequence=3,
        details=Told(
            recipient_id=listener,
            utterance=origin_utterance(
                text="o",
                speaker_id=speaker,
                communication_id="comm-o",
                relations=(organization_operation_claim_relation(_assign_claim()),),
            ),
        ),
        actor_id=speaker,
    )
    batch = project_organization_politics_receipts(
        _tick_result(help_event, death_event, agency_event, op_event),
        _regs(),
        run_id=_RUN,
    )
    families = [receipt.family for receipt in batch.receipts]
    assert families == ["help", "death", "agency", "operation"]


def test_quarantine_conflicting_roots_keeps_identical_first() -> None:
    first = PoliticsAgencyDeclarationReceipt(
        run_id=_RUN,
        tick=0,
        revision=1,
        batch_ordinal=0,
        event_id="e1",
        actor_id="agent-a",
        recipient_id="agent-b",
        declared_root="root-1",
        first_person=True,
        act="support",
        stance="support",
        proposal_ref=_REF,
        procedure_ref=None,
        domain=None,
        effect=None,
        target_ref=None,
        proposal_revision=1,
        terms_ref=None,
        report_kind=None,
    )
    twin = PoliticsAgencyDeclarationReceipt(
        run_id=_RUN,
        tick=1,
        revision=2,
        batch_ordinal=0,
        event_id="e2",
        actor_id="agent-a",
        recipient_id="agent-b",
        declared_root="root-1",
        first_person=True,
        act="support",
        stance="support",
        proposal_ref=_REF,
        procedure_ref=None,
        domain=None,
        effect=None,
        target_ref=None,
        proposal_revision=1,
        terms_ref=None,
        report_kind=None,
    )
    conflict = PoliticsAgencyDeclarationReceipt(
        run_id=_RUN,
        tick=2,
        revision=3,
        batch_ordinal=0,
        event_id="e3",
        actor_id="agent-a",
        recipient_id="agent-b",
        declared_root="root-2",
        first_person=True,
        act="oppose",
        stance="oppose",
        proposal_ref=_REF,
        procedure_ref=None,
        domain=None,
        effect=None,
        target_ref=None,
        proposal_revision=1,
        terms_ref=None,
        report_kind=None,
    )
    conflict_twin = PoliticsAgencyDeclarationReceipt(
        run_id=_RUN,
        tick=3,
        revision=4,
        batch_ordinal=0,
        event_id="e4",
        actor_id="agent-a",
        recipient_id="agent-b",
        declared_root="root-2",
        first_person=True,
        act="support",
        stance="support",
        proposal_ref=_REF,
        procedure_ref=None,
        domain=None,
        effect=None,
        target_ref=None,
        proposal_revision=1,
        terms_ref=None,
        report_kind=None,
    )
    kept, quarantined = quarantine_conflicting_declaration_roots(
        (first, twin, conflict, conflict_twin)
    )
    assert quarantined == frozenset({("root-2", "agency")})
    assert [item.event_id for item in kept] == ["e1"]
    assert normalize_agency_claim_key(first) == normalize_agency_claim_key(twin)
