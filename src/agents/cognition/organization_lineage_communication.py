"""Bounded organization lifecycle declarations inside existing speech.

Agents may attribute split, merge, dissolve, create-successor, and absorb acts
through ordinary ``Talk``/``Tell``. The declaration travels as one closed
``org_ln_v1`` relation atom. Building or hearing the atom never grants
permission, mutates world state, or copies legitimacy.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Final

from agents.cognition.organization_concepts import require_organization_concept_id
from world.communications import CommunicationRelation

__all__ = [
    "ORGANIZATION_LIFECYCLE_COMMUNICATION_POLICY_VERSION",
    "ORGANIZATION_LIFECYCLE_FRAME_SUBJECT",
    "ORGANIZATION_LIFECYCLE_KINDS",
    "OrganizationLifecycleDeclaration",
    "OrganizationLifecycleKind",
    "organization_lifecycle_relation",
    "parse_organization_lifecycle_relation",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "agents.cognition.organization_lineage_communication"
)

ORGANIZATION_LIFECYCLE_COMMUNICATION_POLICY_VERSION: Final[str] = (
    "organization-lifecycle-communication.v1"
)
ORGANIZATION_LIFECYCLE_FRAME_SUBJECT: Final[str] = "org_ln_v1"

_EMPTY_TOKEN: Final[str] = "-"
_MAX_REFS: Final[int] = 4
_MAX_TICK: Final[int] = (2**63) - 1
_INVALID: Final[str] = "organization_lifecycle_invalid_declaration"


class OrganizationLifecycleKind(StrEnum):
    """Closed attributed organization lifecycle act."""

    SPLIT = "split"
    MERGE = "merge"
    DISSOLVE = "dissolve"
    CREATE_SUCCESSOR = "create_successor"
    ABSORB = "absorb"


ORGANIZATION_LIFECYCLE_KINDS: Final[Mapping[str, OrganizationLifecycleKind]] = (
    MappingProxyType({kind.value: kind for kind in OrganizationLifecycleKind})
)

_CARDINALITY: Final[
    Mapping[OrganizationLifecycleKind, tuple[tuple[int, int], tuple[int, int]]]
] = MappingProxyType(
    {
        OrganizationLifecycleKind.SPLIT: ((1, 1), (2, 3)),
        OrganizationLifecycleKind.MERGE: ((2, 3), (1, 1)),
        OrganizationLifecycleKind.DISSOLVE: ((1, 1), (0, 0)),
        OrganizationLifecycleKind.CREATE_SUCCESSOR: ((1, 1), (1, 1)),
        OrganizationLifecycleKind.ABSORB: ((1, 3), (1, 1)),
    }
)


def _fail() -> None:
    raise ValueError(_INVALID)


def _require_kind(value: object) -> OrganizationLifecycleKind:
    if type(value) is OrganizationLifecycleKind:
        return value
    if type(value) is str and value in ORGANIZATION_LIFECYCLE_KINDS:
        return ORGANIZATION_LIFECYCLE_KINDS[value]
    _fail()
    raise AssertionError("unreachable")


def _require_concept_ids(values: object) -> tuple[str, ...]:
    if values is None:
        _fail()
        raise AssertionError("unreachable")
    if type(values) is str or not isinstance(values, Sequence):
        _fail()
        raise AssertionError("unreachable")
    items = tuple(values)
    if any(type(item) is not str for item in items):
        _fail()
        raise AssertionError("unreachable")
    if len(items) != len(set(items)):
        _fail()
        raise AssertionError("unreachable")
    normalized: list[str] = []
    for item in items:
        try:
            normalized.append(require_organization_concept_id(item))
        except Exception:
            _fail()
            raise AssertionError("unreachable") from None
    return tuple(sorted(normalized))


def _require_effective_tick(value: object) -> int | None:
    if value is None:
        return None
    if type(value) is not int or isinstance(value, bool):
        _fail()
        raise AssertionError("unreachable")
    if value < 0 or value > _MAX_TICK:
        _fail()
        raise AssertionError("unreachable")
    return value


def _encode_ids(ids: Sequence[str]) -> str:
    if not ids:
        return _EMPTY_TOKEN
    return ",".join(ids)


def _encode_tick(tick: int | None) -> str:
    if tick is None:
        return _EMPTY_TOKEN
    return str(tick)


def _encode_object(
    predecessors: Sequence[str],
    successors: Sequence[str],
    effective_tick: int | None,
) -> str:
    return (
        f"{_encode_ids(predecessors)}|{_encode_ids(successors)}|"
        f"{_encode_tick(effective_tick)}"
    )


def _parse_id_list(token: str) -> tuple[str, ...] | None:
    if token == _EMPTY_TOKEN:
        return ()
    if not token or ("," in token and any(
        part == "" for part in token.split(",")
    )):
        return None
    parts = token.split(",") if token else []
    if any("," in part for part in parts):
        return None
    try:
        return _require_concept_ids(parts)
    except ValueError:
        return None


def _parse_tick(token: str) -> int | object | None:
    if token == _EMPTY_TOKEN:
        return None
    if type(token) is not str or not token or (token[0] == "0" and token != "0"):
        return object()
    if any(character < "0" or character > "9" for character in token):
        return object()
    try:
        value = int(token)
    except ValueError:
        return object()
    if str(value) != token:
        return object()
    try:
        return _require_effective_tick(value)
    except ValueError:
        return object()


@dataclass(frozen=True, slots=True)
class OrganizationLifecycleDeclaration:
    """One attributed organization lifecycle declaration."""

    kind: OrganizationLifecycleKind
    predecessor_ids: tuple[str, ...]
    successor_ids: tuple[str, ...]
    effective_tick: int | None = None

    def __post_init__(self) -> None:
        kind = _require_kind(self.kind)
        predecessors = _require_concept_ids(self.predecessor_ids)
        successors = _require_concept_ids(self.successor_ids)
        tick = _require_effective_tick(self.effective_tick)
        pred_bounds, succ_bounds = _CARDINALITY[kind]
        if not (pred_bounds[0] <= len(predecessors) <= pred_bounds[1]):
            _fail()
        if not (succ_bounds[0] <= len(successors) <= succ_bounds[1]):
            _fail()
        if len(predecessors) + len(successors) > _MAX_REFS:
            _fail()
        if set(predecessors) & set(successors):
            _fail()
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "predecessor_ids", predecessors)
        object.__setattr__(self, "successor_ids", successors)
        object.__setattr__(self, "effective_tick", tick)


def organization_lifecycle_relation(
    declaration: OrganizationLifecycleDeclaration,
) -> CommunicationRelation:
    """Build one bounded relation atom for a lifecycle declaration."""

    if type(declaration) is not OrganizationLifecycleDeclaration:
        raise TypeError("declaration must be OrganizationLifecycleDeclaration")
    payload = _encode_object(
        declaration.predecessor_ids,
        declaration.successor_ids,
        declaration.effective_tick,
    )
    _LOG.debug(
        "organization_lifecycle_relation_built kind=%s predecessor_count=%s "
        "successor_count=%s effective_tick_set=%s",
        declaration.kind.value,
        len(declaration.predecessor_ids),
        len(declaration.successor_ids),
        declaration.effective_tick is not None,
    )
    return CommunicationRelation(
        subject=ORGANIZATION_LIFECYCLE_FRAME_SUBJECT,
        predicate=declaration.kind.value,
        object=payload,
    )


def parse_organization_lifecycle_relation(
    relation: object,
) -> OrganizationLifecycleDeclaration | None:
    """Parse one lifecycle relation; unrelated or malformed atoms are ``None``."""

    if type(relation) is not CommunicationRelation:
        raise TypeError("relation must be CommunicationRelation")
    if relation.subject != ORGANIZATION_LIFECYCLE_FRAME_SUBJECT:
        return None
    kind = ORGANIZATION_LIFECYCLE_KINDS.get(relation.predicate)
    if kind is None:
        return None
    parts = relation.object.split("|")
    if len(parts) != 3:
        return None
    predecessors = _parse_id_list(parts[0])
    successors = _parse_id_list(parts[1])
    tick = _parse_tick(parts[2])
    if predecessors is None or successors is None or type(tick) is object:
        return None
    canonical = _encode_object(predecessors, successors, tick)  # type: ignore[arg-type]
    if canonical != relation.object:
        return None
    try:
        declaration = OrganizationLifecycleDeclaration(
            kind=kind,
            predecessor_ids=predecessors,
            successor_ids=successors,
            effective_tick=tick,  # type: ignore[arg-type]
        )
    except ValueError:
        return None
    rebuilt = organization_lifecycle_relation(declaration)
    if (
        rebuilt.subject != relation.subject
        or rebuilt.predicate != relation.predicate
        or rebuilt.object != relation.object
    ):
        return None
    _LOG.debug(
        "organization_lifecycle_relation_parsed kind=%s predecessor_count=%s "
        "successor_count=%s",
        declaration.kind.value,
        len(declaration.predecessor_ids),
        len(declaration.successor_ids),
    )
    return declaration
