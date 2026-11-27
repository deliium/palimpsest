# mypy: ignore-errors
"""Detached ideology belief evidence: codebook, projection, and redaction."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from agents.models import AgentId
from memory.beliefs import (
    BeliefActivationState,
    BeliefConfidenceState,
    BeliefPolicyRef,
    BeliefRevisionId,
    BeliefValueKind,
    ClaimSubject,
    ClaimSubjectKind,
    ClaimValue,
    SemanticBelief,
    SemanticClaim,
    canonical_claim_identity,
)
from memory.models import BeliefId
from simulation.ideology_belief_evidence import (
    BeliefAtom,
    BeliefThemeCodebook,
    BeliefThemeSelector,
    DeliveryProjection,
    DeliveryRow,
    IdeologyBeliefEvidenceError,
    project_owner_beliefs,
)
from world.identifiers import EntityId

pytestmark = pytest.mark.unit

_THEMES = (
    "legitimate_authority",
    "resource_distribution",
    "group_identity",
    "acceptable_behavior",
    "social_organization",
)


def _claim(
    *,
    concept: str = "council",
    predicate: str = "decides",
    value: str = "binding",
) -> SemanticClaim:
    return SemanticClaim(
        subject=ClaimSubject(kind=ClaimSubjectKind.CONCEPT, concept=concept),
        predicate=predicate,
        value=ClaimValue(kind=BeliefValueKind.TEXT, text_value=value),
    )


def _selector(theme: str, *, value: str = "yes") -> BeliefThemeSelector:
    return BeliefThemeSelector(
        theme=theme,
        issue_id=f"issue-{theme}",
        value_id=value,
        semantic_claim=_claim(
            concept=f"subject-{theme}",
            predicate=f"predicate-{theme}",
            value=f"value-{theme}",
        ),
    )


def _codebook() -> BeliefThemeCodebook:
    return BeliefThemeCodebook(
        entries=(
            *(_selector(theme) for theme in _THEMES),
            BeliefThemeSelector(
                theme="social_organization",
                issue_id="procedure",
                value_id="assembly",
                legacy_proposition="assembly decides together",
            ),
        )
    )


def _policy() -> BeliefPolicyRef:
    return BeliefPolicyRef(policy_id="test", version="1")


def _confidence(confidence: float = 0.9) -> BeliefConfidenceState:
    return BeliefConfidenceState(
        confidence=confidence,
        support_mass=confidence,
        contradiction_mass=0.0,
    )


def _head(
    *,
    owner: str = "agent-1",
    claim: SemanticClaim,
    state: BeliefActivationState = BeliefActivationState.ACTIVE,
    updated: int = 1,
    belief_id: str = "sb-1",
) -> SemanticBelief:
    return SemanticBelief(
        belief_id=BeliefId(belief_id),
        owner_id=AgentId(owner),
        claim=claim,
        confidence=_confidence(),
        activation_state=state,
        current_revision_id=BeliefRevisionId("rev-1"),
        revision_ordinal=0,
        created_tick=0,
        updated_tick=updated,
        policy=_policy(),
        evidence_support_count=1,
        evidence_contradiction_count=0,
    )


def _legacy(
    *, proposition: str, confidence: float = 0.9, belief_id: str = "lb-1"
) -> object:
    from memory.models import Belief, MemoryId

    return Belief(
        belief_id=BeliefId(belief_id),
        owner_id=AgentId("agent-1"),
        proposition=proposition,
        confidence=confidence,
        evidence_memory_ids=(MemoryId("m-1"),),
    )


def test_codebook_digest_is_order_independent_and_selector_sensitive() -> None:
    first = _codebook()
    reordered = BeliefThemeCodebook(entries=tuple(reversed(first.entries)))
    assert reordered.digest == first.digest
    changed = BeliefThemeCodebook(
        entries=(
            *(
                _selector(
                    theme,
                    value="no" if theme == "group_identity" else "yes",
                )
                for theme in _THEMES
            ),
            BeliefThemeSelector(
                theme="social_organization",
                issue_id="procedure",
                value_id="assembly",
                legacy_proposition="assembly decides together",
            ),
        )
    )
    assert changed.digest != first.digest


def test_codebook_rejects_opaque_and_forbidden_selectors() -> None:
    with pytest.raises(IdeologyBeliefEvidenceError):
        BeliefThemeSelector(
            theme="group_identity",
            issue_id="i",
            value_id="v",
            legacy_proposition="claim:belief-1",
        )
    with pytest.raises(IdeologyBeliefEvidenceError):
        BeliefThemeSelector(
            theme="group_identity",
            issue_id="i",
            value_id="v",
            legacy_proposition="v1|concept=x|predicate=y",
        )
    with pytest.raises(IdeologyBeliefEvidenceError):
        BeliefThemeSelector(
            theme="group_identity",
            issue_id="i",
            value_id="v",
            semantic_claim=_claim(predicate="observed"),
        )
    with pytest.raises(IdeologyBeliefEvidenceError):
        BeliefThemeSelector(
            theme="group_identity",
            issue_id="i",
            value_id="v",
            semantic_claim=_claim(concept="claim:belief-1"),
        )
    with pytest.raises(IdeologyBeliefEvidenceError):
        BeliefThemeSelector(
            theme="group_identity", issue_id="i", value_id="v"
        )


def test_codebook_rejects_duplicate_atoms_conflicts_and_empty() -> None:
    with pytest.raises(IdeologyBeliefEvidenceError):
        BeliefThemeCodebook(entries=())
    duplicate = _selector("group_identity")
    with pytest.raises(IdeologyBeliefEvidenceError):
        BeliefThemeCodebook(entries=(duplicate, duplicate))
    with pytest.raises(IdeologyBeliefEvidenceError):
        BeliefThemeCodebook(
            entries=(
                BeliefThemeSelector(
                    theme="group_identity",
                    issue_id="same",
                    value_id="a",
                    legacy_proposition="a",
                ),
                BeliefThemeSelector(
                    theme="acceptable_behavior",
                    issue_id="same",
                    value_id="b",
                    legacy_proposition="b",
                ),
            )
        )


def test_codebook_repr_redacts_content() -> None:
    codebook = _codebook()
    representation = repr(codebook)
    assert "assembly decides together" not in representation
    assert "subject-legitimate_authority" not in representation
    selector = next(
        entry
        for entry in codebook.entries
        if entry.legacy_proposition is not None
    )
    selector_repr = repr(selector)
    assert "assembly decides together" not in selector_repr


def test_project_owner_beliefs_keeps_exact_sources_and_counts() -> None:
    codebook = _codebook()
    claims = [
        entry.semantic_claim
        for entry in codebook.entries
        if entry.semantic_claim is not None
    ]
    heads = [
        _head(claim=claim, belief_id=f"sb-{index}")
        for index, claim in enumerate(claims)
    ]
    heads.append(
        _head(
            claim=_claim(concept="unmapped", predicate="p", value="v"),
            belief_id="sb-unmapped",
        )
    )
    heads.append(
        _head(
            claim=claims[0],
            state=BeliefActivationState.CANDIDATE,
            belief_id="sb-inactive",
        )
    )
    legacy = [
        _legacy(proposition="assembly decides together", belief_id="lb-1"),
        _legacy(proposition="unmapped text", belief_id="lb-2"),
        _legacy(proposition="v1|opaque", belief_id="lb-3"),
        _legacy(proposition="assembly decides together", confidence=0.2),
    ]
    portfolio = project_owner_beliefs("agent-1", legacy, heads, codebook)
    assert portfolio.observed is True
    assert len(portfolio.rows) == len(_THEMES) + 1
    themes = {row.atom.theme for row in portfolio.rows}
    assert themes == set(_THEMES)
    assert portfolio.counts.native_heads == len(heads) + len(legacy)
    assert portfolio.counts.inactive_heads == 1
    assert portfolio.counts.unmatched_rows == 2
    assert portfolio.counts.opaque_rows == 1
    assert portfolio.counts.below_threshold == 1


def test_project_owner_beliefs_counts_opaque_semantic_rows() -> None:
    codebook = _codebook()
    opaque = _head(
        claim=_claim(
            concept="claim:opaque-reference",
            predicate="opaque",
            value="v1|opaque",
        ),
        belief_id="sb-opaque",
    )
    portfolio = project_owner_beliefs("agent-1", (), (opaque,), codebook)
    assert portfolio.rows == ()
    assert portfolio.counts.opaque_rows == 1
    assert portfolio.counts.unmatched_rows == 0


def test_project_owner_beliefs_suppresses_semantic_projection_duplicates() -> None:
    codebook = _codebook()
    claim = next(
        entry.semantic_claim
        for entry in codebook.entries
        if entry.semantic_claim is not None
    )
    assert claim is not None
    head = _head(claim=claim, belief_id="sb-1")
    legacy = _legacy(
        proposition=canonical_claim_identity(claim), belief_id="sb-1"
    )
    portfolio = project_owner_beliefs("agent-1", [legacy], [head], codebook)
    assert len(portfolio.rows) == 1
    assert portfolio.rows[0].source_kind == "semantic"
    assert portfolio.counts.duplicate_projections == 1


def test_project_owner_beliefs_rejects_foreign_owner() -> None:
    codebook = _codebook()
    claim = next(
        entry.semantic_claim
        for entry in codebook.entries
        if entry.semantic_claim is not None
    )
    assert claim is not None
    foreign = _head(claim=claim, owner="agent-2")
    with pytest.raises(IdeologyBeliefEvidenceError):
        project_owner_beliefs("agent-1", (), (foreign,), codebook)


def test_atom_and_selector_are_immutable_and_ordered() -> None:
    atom = BeliefAtom(
        theme="group_identity", issue_id="i", value_id="v"
    )
    with pytest.raises(FrozenInstanceError):
        atom.theme = "acceptable_behavior"  # type: ignore[misc]
    selector = BeliefThemeSelector(
        theme="group_identity",
        issue_id="i",
        value_id="v",
        legacy_proposition="literal",
    )
    assert selector.atom == atom


def test_entity_identity_is_not_a_substitute_for_belief_evidence() -> None:
    codebook = _codebook()
    portfolio = project_owner_beliefs("agent-1", (), (), codebook)
    assert portfolio.rows == ()
    assert portfolio.observed is True
    assert EntityId("body-1").value == "body-1"


def _event(
    *,
    event_id: str,
    sequence: int,
    details: object,
    actor_id: EntityId | None = None,
    tick: int = 0,
    revision: int = 1,
) -> object:
    from world.effects import ActionCause, SystemCause, SystemEffectFamily
    from world.events import (
        EVENT_SCHEMA_REPLAY_V5,
        build_occurrence_context,
        make_physical_replayable_event,
    )
    from world.identifiers import EventId, RequestId, WorldId, WorldRevision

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
        run_id="run-1",
        world_id=WorldId("world-1"),
        tick=tick,
        sequence=sequence,
        cause=cause,
        resulting_revision=WorldRevision(revision),
        details=details,  # type: ignore[arg-type]
        occurrence=occurrence,
        schema_version=EVENT_SCHEMA_REPLAY_V5,
    )


def _tick_result(*events: object, tick: int = 0, revision: int = 1) -> object:
    from simulation.lifecycle import Tick, TickEventRecord, TickResult
    from world.identifiers import WorldRevision

    return TickResult(
        tick=Tick(tick),
        resulting_tick=Tick(tick + 1),
        base_revision=WorldRevision(revision - 1),
        resulting_revision=WorldRevision(revision),
        resolutions=(),
        events=tuple(
            TickEventRecord(sequence=event.sequence, event=event)  # type: ignore[attr-defined]
            for event in events
        ),
    )


def test_project_addressed_deliveries_uses_exact_structured_relations() -> None:
    from simulation.ideology_belief_evidence import project_addressed_deliveries
    from simulation.registrations import AgentRegistration
    from world.communications import CommunicationRelation, origin_utterance
    from world.events import Talked, Told, Waited

    codebook = _codebook()
    claim = next(
        entry.semantic_claim
        for entry in codebook.entries
        if entry.semantic_claim is not None
    )
    assert claim is not None
    relation = CommunicationRelation(
        subject=claim.subject.concept or "",
        predicate=claim.predicate,
        object=claim.value.text_value or "",
    )
    speaker = EntityId("body-a")
    recipient = EntityId("body-b")
    talked = _event(
        event_id="evt-1",
        sequence=0,
        actor_id=speaker,
        details=Talked(
            recipient_id=recipient,
            utterance=origin_utterance(
                text="claim",
                speaker_id=speaker,
                communication_id="comm-1",
                concepts=(relation.subject, relation.object),
                relations=(relation,),
            ),
        ),
    )
    told_empty = _event(
        event_id="evt-2",
        sequence=1,
        actor_id=speaker,
        details=Told(
            recipient_id=recipient,
            utterance=origin_utterance(
                text="unrelated",
                speaker_id=speaker,
                communication_id="comm-2",
            ),
        ),
    )
    unrelated = _event(
        event_id="evt-3",
        sequence=2,
        actor_id=EntityId("body-a"),
        details=Waited(),
    )
    projection = project_addressed_deliveries(
        _tick_result(talked, told_empty, unrelated),
        (
            AgentRegistration(AgentId("agent-a"), speaker),
            AgentRegistration(AgentId("agent-b"), recipient),
        ),
        run_id="run-1",
        codebook=codebook,
    )
    assert len(projection.deliveries) == 2
    first, second = projection.deliveries
    assert first.atoms == (codebook.match_semantic(claim),)
    assert first.declared_root == "comm-1"
    assert first.hop_count == 0
    assert second.atoms == ()


def test_project_addressed_deliveries_rejects_unknown_participants() -> None:
    from simulation.ideology_belief_evidence import project_addressed_deliveries
    from simulation.registrations import AgentRegistration
    from world.communications import origin_utterance
    from world.events import Talked

    speaker = EntityId("body-a")
    event = _event(
        event_id="evt-1",
        sequence=0,
        actor_id=speaker,
        details=Talked(
            recipient_id=EntityId("body-unknown"),
            utterance=origin_utterance(
                text="hello",
                speaker_id=speaker,
                communication_id="comm-1",
            ),
        ),
    )
    with pytest.raises(IdeologyBeliefEvidenceError):
        project_addressed_deliveries(
            _tick_result(event),
            (AgentRegistration(AgentId("agent-a"), speaker),),
            run_id="run-1",
            codebook=_codebook(),
        )


def test_delivery_projection_rejects_overflow() -> None:
    rows = tuple(
        DeliveryRow(
            event_id=f"evt-{index}",
            tick=0,
            sequence=index,
            sender_id="agent-a",
            recipient_id="agent-b",
            communication_id=f"comm-{index}",
            declared_root=f"comm-{index}",
            hop_count=0,
            atoms=(),
        )
        for index in range(1025)
    )
    with pytest.raises(IdeologyBeliefEvidenceError) as caught:
        DeliveryProjection(deliveries=rows)
    assert caught.value.reason_code == "ideology_belief_evidence_quota"

