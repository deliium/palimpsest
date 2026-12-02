"""Closed vocabulary for the additive diplomacy/conflict read surface.

The module names the served capability, the thirteen independently selectable
families, their evidence authority and access gate. It imports no store, replay
engine, analysis module or HTTP schema. Producers and the API compose against
these identifiers only.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

__all__ = [
    "MAX_OBSERVER_DIPLOMACY_CONFLICT_BYTES",
    "MAX_OBSERVER_DIPLOMACY_CONFLICT_KEYS",
    "MAX_OBSERVER_DIPLOMACY_CONFLICT_LINKS",
    "MAX_OBSERVER_DIPLOMACY_CONFLICT_ROWS",
    "OBSERVER_DIPLOMACY_CONFLICT_CAPABILITY",
    "OBSERVER_DIPLOMACY_CONFLICT_ENVELOPE_SCHEMA",
    "OBSERVER_DIPLOMACY_CONFLICT_FAMILIES",
    "OBSERVER_DIPLOMACY_CONFLICT_LINK_KINDS",
    "OBSERVER_DIPLOMACY_CONFLICT_PROTOCOL",
    "ObserverDiplomacyConflictAuthority",
    "ObserverDiplomacyConflictFamily",
    "ObserverDiplomacyConflictFamilySpec",
    "ObserverDiplomacyConflictGate",
    "ObserverDiplomacyConflictLookupError",
    "observer_diplomacy_conflict_family",
    "observer_diplomacy_conflict_is_selectable",
]

OBSERVER_DIPLOMACY_CONFLICT_PROTOCOL: Final[str] = "observer-diplomacy-conflict-v1"
OBSERVER_DIPLOMACY_CONFLICT_ENVELOPE_SCHEMA: Final[str] = (
    "observer-diplomacy-conflict-envelope-v1"
)
OBSERVER_DIPLOMACY_CONFLICT_CAPABILITY: Final[str] = "diplomacy_conflict"

MAX_OBSERVER_DIPLOMACY_CONFLICT_ROWS: Final[int] = 25
MAX_OBSERVER_DIPLOMACY_CONFLICT_KEYS: Final[int] = 128
MAX_OBSERVER_DIPLOMACY_CONFLICT_BYTES: Final[int] = 256 * 1024
MAX_OBSERVER_DIPLOMACY_CONFLICT_LINKS: Final[int] = 100

OBSERVER_DIPLOMACY_CONFLICT_LINK_KINDS: Final[tuple[str, ...]] = (
    "predecessor_version",
    "declared",
    "responded",
    "reported",
    "committed_member",
)


class ObserverDiplomacyConflictFamily(StrEnum):
    """Closed family slugs. Each slug has exactly one authority and gate."""

    TERRITORIAL_CLAIMS = "territorial_claims"
    DISPUTED_CLAIMS = "disputed_claims"
    REPRESENTATIVES = "representatives"
    DIPLOMATIC_COMMUNICATION = "diplomatic_communication"
    BORDER_AGREEMENTS = "border_agreements"
    DIPLOMATIC_AGREEMENTS = "diplomatic_agreements"
    TREATIES = "treaties"
    CEASEFIRES = "ceasefires"
    ORGANIZED_CONFLICT = "organized_conflict"
    MOVEMENT_GROUPS = "movement_groups"
    ROUTE_BLOCKAGES = "route_blockages"
    PHYSICAL_CONTROL = "physical_control"
    ANALYTICAL_SOCIETY_BOUNDARY = "analytical_society_boundary"


class ObserverDiplomacyConflictAuthority(StrEnum):
    """Evidence authority. Never merged; a row keeps its own authority."""

    OBJECTIVE = "OBJECTIVE"
    SUBJECTIVE = "SUBJECTIVE"
    ANALYTICAL = "ANALYTICAL"


class ObserverDiplomacyConflictGate(StrEnum):
    """Authorization gate required before any reader lookup."""

    OBJECTIVE_INSPECTION = "objective_inspection"
    SUBJECTIVE_DEBUG = "subjective_debug"


@dataclass(frozen=True, slots=True)
class ObserverDiplomacyConflictFamilySpec:
    family: ObserverDiplomacyConflictFamily
    authority: ObserverDiplomacyConflictAuthority
    gate: ObserverDiplomacyConflictGate
    selectable: bool = False

    def __post_init__(self) -> None:
        if type(self.family) is not ObserverDiplomacyConflictFamily:
            raise TypeError("family must be the closed enum")
        if type(self.authority) is not ObserverDiplomacyConflictAuthority:
            raise TypeError("authority must be the closed enum")
        if type(self.gate) is not ObserverDiplomacyConflictGate:
            raise TypeError("gate must be the closed enum")
        if type(self.selectable) is not bool:
            raise TypeError("selectable must be bool")
        if self.gate is ObserverDiplomacyConflictGate.OBJECTIVE_INSPECTION and (
            self.authority is not ObserverDiplomacyConflictAuthority.OBJECTIVE
        ):
            raise ValueError("inspection_gate_requires_objective_authority")


_FAMILIES: Final[tuple[ObserverDiplomacyConflictFamilySpec, ...]] = (
    ObserverDiplomacyConflictFamilySpec(
        ObserverDiplomacyConflictFamily.TERRITORIAL_CLAIMS,
        ObserverDiplomacyConflictAuthority.SUBJECTIVE,
        ObserverDiplomacyConflictGate.SUBJECTIVE_DEBUG,
    ),
    ObserverDiplomacyConflictFamilySpec(
        ObserverDiplomacyConflictFamily.DISPUTED_CLAIMS,
        ObserverDiplomacyConflictAuthority.SUBJECTIVE,
        ObserverDiplomacyConflictGate.SUBJECTIVE_DEBUG,
    ),
    ObserverDiplomacyConflictFamilySpec(
        ObserverDiplomacyConflictFamily.REPRESENTATIVES,
        ObserverDiplomacyConflictAuthority.SUBJECTIVE,
        ObserverDiplomacyConflictGate.SUBJECTIVE_DEBUG,
    ),
    ObserverDiplomacyConflictFamilySpec(
        ObserverDiplomacyConflictFamily.DIPLOMATIC_COMMUNICATION,
        ObserverDiplomacyConflictAuthority.SUBJECTIVE,
        ObserverDiplomacyConflictGate.SUBJECTIVE_DEBUG,
    ),
    ObserverDiplomacyConflictFamilySpec(
        ObserverDiplomacyConflictFamily.BORDER_AGREEMENTS,
        ObserverDiplomacyConflictAuthority.SUBJECTIVE,
        ObserverDiplomacyConflictGate.SUBJECTIVE_DEBUG,
        selectable=True,
    ),
    ObserverDiplomacyConflictFamilySpec(
        ObserverDiplomacyConflictFamily.DIPLOMATIC_AGREEMENTS,
        ObserverDiplomacyConflictAuthority.SUBJECTIVE,
        ObserverDiplomacyConflictGate.SUBJECTIVE_DEBUG,
        selectable=True,
    ),
    ObserverDiplomacyConflictFamilySpec(
        ObserverDiplomacyConflictFamily.TREATIES,
        ObserverDiplomacyConflictAuthority.SUBJECTIVE,
        ObserverDiplomacyConflictGate.SUBJECTIVE_DEBUG,
        selectable=True,
    ),
    ObserverDiplomacyConflictFamilySpec(
        ObserverDiplomacyConflictFamily.CEASEFIRES,
        ObserverDiplomacyConflictAuthority.SUBJECTIVE,
        ObserverDiplomacyConflictGate.SUBJECTIVE_DEBUG,
        selectable=True,
    ),
    ObserverDiplomacyConflictFamilySpec(
        ObserverDiplomacyConflictFamily.ORGANIZED_CONFLICT,
        ObserverDiplomacyConflictAuthority.ANALYTICAL,
        ObserverDiplomacyConflictGate.SUBJECTIVE_DEBUG,
        selectable=True,
    ),
    ObserverDiplomacyConflictFamilySpec(
        ObserverDiplomacyConflictFamily.MOVEMENT_GROUPS,
        ObserverDiplomacyConflictAuthority.ANALYTICAL,
        ObserverDiplomacyConflictGate.SUBJECTIVE_DEBUG,
    ),
    ObserverDiplomacyConflictFamilySpec(
        ObserverDiplomacyConflictFamily.ROUTE_BLOCKAGES,
        ObserverDiplomacyConflictAuthority.OBJECTIVE,
        ObserverDiplomacyConflictGate.OBJECTIVE_INSPECTION,
    ),
    ObserverDiplomacyConflictFamilySpec(
        ObserverDiplomacyConflictFamily.PHYSICAL_CONTROL,
        ObserverDiplomacyConflictAuthority.OBJECTIVE,
        ObserverDiplomacyConflictGate.SUBJECTIVE_DEBUG,
    ),
    ObserverDiplomacyConflictFamilySpec(
        ObserverDiplomacyConflictFamily.ANALYTICAL_SOCIETY_BOUNDARY,
        ObserverDiplomacyConflictAuthority.ANALYTICAL,
        ObserverDiplomacyConflictGate.SUBJECTIVE_DEBUG,
    ),
)

OBSERVER_DIPLOMACY_CONFLICT_FAMILIES: Final[
    tuple[ObserverDiplomacyConflictFamilySpec, ...]
] = _FAMILIES
_BY_FAMILY: Final[dict[str, ObserverDiplomacyConflictFamilySpec]] = {
    spec.family.value: spec for spec in _FAMILIES
}


class ObserverDiplomacyConflictLookupError(ValueError):
    """Closed lookup failure; never echoes a caller-provided slug."""

    code: Final[str] = "observer_diplomacy_conflict_unknown"


def observer_diplomacy_conflict_family(
    family: str,
) -> ObserverDiplomacyConflictFamilySpec:
    if type(family) is not str:
        raise ObserverDiplomacyConflictLookupError(
            ObserverDiplomacyConflictLookupError.code
        )
    spec = _BY_FAMILY.get(family)
    if spec is None:
        raise ObserverDiplomacyConflictLookupError(
            ObserverDiplomacyConflictLookupError.code
        )
    return spec


def observer_diplomacy_conflict_is_selectable(
    family: ObserverDiplomacyConflictFamily,
) -> bool:
    if type(family) is not ObserverDiplomacyConflictFamily:
        raise TypeError("family must be the closed enum")
    return _BY_FAMILY[family.value].selectable
