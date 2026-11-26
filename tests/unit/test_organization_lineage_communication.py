"""Bounded ``org_ln_v1`` lifecycle declarations over Talk/Tell."""

from __future__ import annotations

from typing import Any, cast

import pytest

from agents.cognition.organization_lineage_communication import (
    ORGANIZATION_LIFECYCLE_COMMUNICATION_POLICY_VERSION,
    ORGANIZATION_LIFECYCLE_FRAME_SUBJECT,
    ORGANIZATION_LIFECYCLE_KINDS,
    OrganizationLifecycleDeclaration,
    OrganizationLifecycleKind,
    organization_lifecycle_relation,
    parse_organization_lifecycle_relation,
)
from world.actions import Talk, Tell
from world.communications import (
    CommunicationRelation,
    CommunicationSourceBasis,
    origin_utterance,
)
from world.identifiers import EntityId

pytestmark = pytest.mark.unit

_A = "orgc-0123456789abcdef"
_B = "orgc-1123456789abcdef"
_C = "orgc-2123456789abcdef"
_D = "orgc-3123456789abcdef"


def _declaration(
    kind: OrganizationLifecycleKind,
    *,
    predecessors: tuple[str, ...] = (_A,),
    successors: tuple[str, ...] = (),
    effective_tick: int | None = None,
) -> OrganizationLifecycleDeclaration:
    return OrganizationLifecycleDeclaration(
        kind=kind,
        predecessor_ids=predecessors,
        successor_ids=successors,
        effective_tick=effective_tick,
    )


def _talk(relations: tuple[CommunicationRelation, ...] = ()) -> Talk:
    return Talk(
        recipient_id=EntityId("body-ben"),
        utterance=origin_utterance(
            text="hello",
            speaker_id=EntityId("body-ada"),
            communication_id="talk-1",
            relations=relations,
            source_basis=CommunicationSourceBasis.UNREFERENCED,
        ),
    )


def _tell(relations: tuple[CommunicationRelation, ...] = ()) -> Tell:
    return Tell(
        recipient_id=EntityId("body-ben"),
        utterance=origin_utterance(
            text="testimony",
            speaker_id=EntityId("body-ada"),
            communication_id="tell-1",
            relations=relations,
            source_basis=CommunicationSourceBasis.UNREFERENCED,
        ),
    )


@pytest.mark.parametrize(
    ("kind", "predecessors", "successors"),
    [
        (OrganizationLifecycleKind.SPLIT, (_A,), (_B, _C)),
        (OrganizationLifecycleKind.SPLIT, (_A,), (_B, _C, _D)),
        (OrganizationLifecycleKind.MERGE, (_A, _B), (_C,)),
        (OrganizationLifecycleKind.MERGE, (_A, _B, _C), (_D,)),
        (OrganizationLifecycleKind.DISSOLVE, (_A,), ()),
        (OrganizationLifecycleKind.CREATE_SUCCESSOR, (_A,), (_B,)),
        (OrganizationLifecycleKind.ABSORB, (_A,), (_B,)),
        (OrganizationLifecycleKind.ABSORB, (_A, _B, _C), (_D,)),
    ],
)
def test_canonical_forms_round_trip(
    kind: OrganizationLifecycleKind,
    predecessors: tuple[str, ...],
    successors: tuple[str, ...],
) -> None:
    declaration = _declaration(
        kind, predecessors=predecessors, successors=successors, effective_tick=12
    )
    relation = organization_lifecycle_relation(declaration)
    assert relation.subject == ORGANIZATION_LIFECYCLE_FRAME_SUBJECT
    assert relation.predicate == kind.value
    parsed = parse_organization_lifecycle_relation(relation)
    assert parsed == declaration


def test_policy_constants_are_frozen() -> None:
    assert (
        ORGANIZATION_LIFECYCLE_COMMUNICATION_POLICY_VERSION
        == "organization-lifecycle-communication.v1"
    )
    assert ORGANIZATION_LIFECYCLE_FRAME_SUBJECT == "org_ln_v1"
    assert set(ORGANIZATION_LIFECYCLE_KINDS) == {
        member.value for member in OrganizationLifecycleKind
    }


def test_unspecified_effective_tick_encodes_as_dash() -> None:
    declaration = _declaration(
        OrganizationLifecycleKind.DISSOLVE, predecessors=(_A,), successors=()
    )
    relation = organization_lifecycle_relation(declaration)
    assert relation.object == f"{_A}|-|-"
    assert parse_organization_lifecycle_relation(relation) == declaration


def test_talk_and_tell_carry_retrospective_and_immediate_atoms() -> None:
    immediate = organization_lifecycle_relation(
        _declaration(
            OrganizationLifecycleKind.CREATE_SUCCESSOR,
            predecessors=(_A,),
            successors=(_B,),
        )
    )
    retrospective = organization_lifecycle_relation(
        _declaration(
            OrganizationLifecycleKind.ABSORB,
            predecessors=(_C,),
            successors=(_D,),
            effective_tick=3,
        )
    )
    talk = _talk((immediate,))
    tell = _tell((retrospective,))
    assert parse_organization_lifecycle_relation(talk.utterance.content.relations[0])
    assert parse_organization_lifecycle_relation(tell.utterance.content.relations[0])


@pytest.mark.parametrize(
    "factory",
    [
        lambda: _declaration(
            OrganizationLifecycleKind.CREATE_SUCCESSOR,
            predecessors=(_A,),
            successors=(_A,),
        ),
        lambda: _declaration(
            OrganizationLifecycleKind.MERGE,
            predecessors=(_A, _A),
            successors=(_B,),
        ),
        lambda: _declaration(
            OrganizationLifecycleKind.SPLIT,
            predecessors=(_A,),
            successors=(_B,),
        ),
        lambda: _declaration(
            OrganizationLifecycleKind.DISSOLVE,
            predecessors=(_A,),
            successors=(_B,),
        ),
        lambda: _declaration(
            OrganizationLifecycleKind.ABSORB,
            predecessors=(_A, _B, _C, _D),
            successors=(_A,),
        ),
        lambda: OrganizationLifecycleDeclaration(
            kind=OrganizationLifecycleKind.DISSOLVE,
            predecessor_ids=("org-0123456789abcdef",),
            successor_ids=(),
        ),
        lambda: OrganizationLifecycleDeclaration(
            kind=OrganizationLifecycleKind.DISSOLVE,
            predecessor_ids=(_A,),
            successor_ids=(),
            effective_tick=-1,
        ),
        lambda: OrganizationLifecycleDeclaration(
            kind=OrganizationLifecycleKind.DISSOLVE,
            predecessor_ids=(_A,),
            successor_ids=(),
            effective_tick=cast(Any, True),
        ),
        lambda: OrganizationLifecycleDeclaration(
            kind=OrganizationLifecycleKind.DISSOLVE,
            predecessor_ids=(_A,),
            successor_ids=(),
            effective_tick=2**63,
        ),
    ],
)
def test_invalid_declarations_raise(factory: object) -> None:
    with pytest.raises(ValueError, match="organization_lifecycle_invalid_declaration"):
        factory()  # type: ignore[operator]


@pytest.mark.parametrize(
    "relation",
    [
        CommunicationRelation(
            subject="org_v1",
            predicate="split",
            object=f"{_A}|{_B},{_C}|-",
        ),
        CommunicationRelation(
            subject=ORGANIZATION_LIFECYCLE_FRAME_SUBJECT,
            predicate="rename",
            object=f"{_A}|{_B}|-",
        ),
        CommunicationRelation(
            subject=ORGANIZATION_LIFECYCLE_FRAME_SUBJECT,
            predicate="split",
            object=f"{_C},{_B}|{_A}|-",
        ),
        CommunicationRelation(
            subject=ORGANIZATION_LIFECYCLE_FRAME_SUBJECT,
            predicate="split",
            object=f"{_A}|{_B},{_C}|01",
        ),
        CommunicationRelation(
            subject=ORGANIZATION_LIFECYCLE_FRAME_SUBJECT,
            predicate="split",
            object=f"{_A}|{_B},{_C}|+7",
        ),
        CommunicationRelation(
            subject=ORGANIZATION_LIFECYCLE_FRAME_SUBJECT,
            predicate="split",
            object=f"{_A}|{_B},{_C}",
        ),
        CommunicationRelation(
            subject=ORGANIZATION_LIFECYCLE_FRAME_SUBJECT,
            predicate="split",
            object=f"{_A}|{_B}|-|extra",
        ),
        CommunicationRelation(
            subject=ORGANIZATION_LIFECYCLE_FRAME_SUBJECT,
            predicate="dissolve",
            object=f"{_A}|{_B}|-",
        ),
        CommunicationRelation(
            subject=ORGANIZATION_LIFECYCLE_FRAME_SUBJECT,
            predicate="absorb",
            object=f"{_A},{_B}|{_A}|-",
        ),
    ],
)
def test_parser_returns_none_for_unrelated_or_malformed(
    relation: CommunicationRelation,
) -> None:
    assert parse_organization_lifecycle_relation(relation) is None


def test_parser_rejects_non_relation_type() -> None:
    with pytest.raises(TypeError, match="relation must be CommunicationRelation"):
        parse_organization_lifecycle_relation("not-a-relation")
