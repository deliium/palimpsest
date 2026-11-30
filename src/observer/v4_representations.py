"""Closed vocabulary for the additive V4 observer representations.

The module is deliberately adapter-free: it names the served extension, the
three evidence channels, the twelve family/channel pairs and their access
gates. Producers and the API compose against these identifiers; no source
store, replay engine or HTTP schema is imported here.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

__all__ = [
    "MAX_OBSERVER_V4_KEY_CHARS",
    "MAX_OBSERVER_V4_PAGE_BYTES",
    "MAX_OBSERVER_V4_ROWS",
    "OBSERVER_V4_DEFAULT_PAGE_ROWS",
    "OBSERVER_V4_ENVELOPE_SCHEMA",
    "OBSERVER_V4_PAIRS",
    "OBSERVER_V4_REPRESENTATION_CAPABILITY",
    "OBSERVER_V4_REPRESENTATION_PROTOCOL",
    "ObserverV4EvidenceBasis",
    "ObserverV4Family",
    "ObserverV4Gate",
    "ObserverV4Pair",
    "ObserverV4RepresentationChannel",
    "RepresentationLookupError",
    "observer_v4_pair",
    "observer_v4_pairs_for_channel",
]

OBSERVER_V4_REPRESENTATION_PROTOCOL: Final[str] = "observer-v4-representations-v1"
OBSERVER_V4_ENVELOPE_SCHEMA: Final[str] = "observer-v4-representation-v1"
OBSERVER_V4_REPRESENTATION_CAPABILITY: Final[str] = "v4_representations"

MAX_OBSERVER_V4_ROWS: Final[int] = 100
MAX_OBSERVER_V4_KEY_CHARS: Final[int] = 256
MAX_OBSERVER_V4_PAGE_BYTES: Final[int] = 256 * 1024
OBSERVER_V4_DEFAULT_PAGE_ROWS: Final[int] = 50


class ObserverV4RepresentationChannel(StrEnum):
    """The three non-mergeable observer evidence channels."""

    OBJECTIVE = "OBJECTIVE"
    SUBJECTIVE = "SUBJECTIVE"
    ANALYTICAL = "ANALYTICAL"


class ObserverV4Family(StrEnum):
    """Closed family slugs. Each slug belongs to exactly one channel."""

    INFRASTRUCTURE = "infrastructure"
    ROUTES = "routes"
    ECOLOGICAL_STATE = "ecological-state"
    DISEASE_RESEARCHER_STATE = "disease-researcher-state"
    REPRESENTATIVES = "representatives"
    AGREEMENTS = "agreements"
    DISPUTES = "disputes"
    SCIENTIFIC_MODELS = "scientific-models"
    ORGANIZATIONS = "organizations"
    TRADE = "trade"
    SUPPLY_NETWORKS = "supply-networks"
    MACRO_SOCIETY_ANALYTICS = "macro-society-analytics"


class ObserverV4Gate(StrEnum):
    """Authorization gate required by one pair, independent of provenance."""

    OBJECTIVE_INSPECTION = "objective_inspection"
    SUBJECTIVE_DEBUG = "subjective_debug"


class ObserverV4EvidenceBasis(StrEnum):
    """How one available representation proved its historical position."""

    OBJECTIVE_FOLD = "objective_fold"
    RETAINED_PUBLICATION = "retained_publication"


@dataclass(frozen=True, slots=True)
class ObserverV4Pair:
    """One independently addressable representation family."""

    channel: ObserverV4RepresentationChannel
    family: ObserverV4Family
    gate: ObserverV4Gate
    basis: ObserverV4EvidenceBasis
    supports_publication: bool = False
    presentation_visible: bool = False

    def __post_init__(self) -> None:
        if type(self.channel) is not ObserverV4RepresentationChannel:
            raise TypeError("representation channel must be the closed enum")
        if type(self.family) is not ObserverV4Family:
            raise TypeError("representation family must be the closed enum")
        if type(self.gate) is not ObserverV4Gate:
            raise TypeError("representation gate must be the closed enum")
        if type(self.basis) is not ObserverV4EvidenceBasis:
            raise TypeError("representation basis must be the closed enum")
        if type(self.supports_publication) is not bool:
            raise TypeError("representation supports_publication must be bool")
        if type(self.presentation_visible) is not bool:
            raise TypeError("representation presentation_visible must be bool")
        if self.supports_publication and (
            self.basis is not ObserverV4EvidenceBasis.RETAINED_PUBLICATION
        ):
            raise ValueError("publication_requires_retained_basis")
        if self.presentation_visible and (
            self.channel is not ObserverV4RepresentationChannel.OBJECTIVE
            or self.basis is not ObserverV4EvidenceBasis.OBJECTIVE_FOLD
            or self.family
            in {
                ObserverV4Family.DISEASE_RESEARCHER_STATE,
            }
        ):
            raise ValueError("presentation_pair_must_be_ordinary_objective")


_PAIRS: Final[tuple[ObserverV4Pair, ...]] = (
    ObserverV4Pair(
        channel=ObserverV4RepresentationChannel.OBJECTIVE,
        family=ObserverV4Family.INFRASTRUCTURE,
        gate=ObserverV4Gate.OBJECTIVE_INSPECTION,
        basis=ObserverV4EvidenceBasis.OBJECTIVE_FOLD,
        presentation_visible=True,
    ),
    ObserverV4Pair(
        channel=ObserverV4RepresentationChannel.OBJECTIVE,
        family=ObserverV4Family.ROUTES,
        gate=ObserverV4Gate.OBJECTIVE_INSPECTION,
        basis=ObserverV4EvidenceBasis.OBJECTIVE_FOLD,
        presentation_visible=True,
    ),
    ObserverV4Pair(
        channel=ObserverV4RepresentationChannel.OBJECTIVE,
        family=ObserverV4Family.ECOLOGICAL_STATE,
        gate=ObserverV4Gate.OBJECTIVE_INSPECTION,
        basis=ObserverV4EvidenceBasis.OBJECTIVE_FOLD,
        presentation_visible=True,
    ),
    ObserverV4Pair(
        channel=ObserverV4RepresentationChannel.OBJECTIVE,
        family=ObserverV4Family.DISEASE_RESEARCHER_STATE,
        gate=ObserverV4Gate.SUBJECTIVE_DEBUG,
        basis=ObserverV4EvidenceBasis.OBJECTIVE_FOLD,
        presentation_visible=False,
    ),
    ObserverV4Pair(
        channel=ObserverV4RepresentationChannel.SUBJECTIVE,
        family=ObserverV4Family.REPRESENTATIVES,
        gate=ObserverV4Gate.SUBJECTIVE_DEBUG,
        basis=ObserverV4EvidenceBasis.RETAINED_PUBLICATION,
    ),
    ObserverV4Pair(
        channel=ObserverV4RepresentationChannel.SUBJECTIVE,
        family=ObserverV4Family.AGREEMENTS,
        gate=ObserverV4Gate.SUBJECTIVE_DEBUG,
        basis=ObserverV4EvidenceBasis.RETAINED_PUBLICATION,
    ),
    ObserverV4Pair(
        channel=ObserverV4RepresentationChannel.SUBJECTIVE,
        family=ObserverV4Family.DISPUTES,
        gate=ObserverV4Gate.SUBJECTIVE_DEBUG,
        basis=ObserverV4EvidenceBasis.RETAINED_PUBLICATION,
    ),
    ObserverV4Pair(
        channel=ObserverV4RepresentationChannel.SUBJECTIVE,
        family=ObserverV4Family.SCIENTIFIC_MODELS,
        gate=ObserverV4Gate.SUBJECTIVE_DEBUG,
        basis=ObserverV4EvidenceBasis.RETAINED_PUBLICATION,
        supports_publication=True,
    ),
    ObserverV4Pair(
        channel=ObserverV4RepresentationChannel.ANALYTICAL,
        family=ObserverV4Family.ORGANIZATIONS,
        gate=ObserverV4Gate.SUBJECTIVE_DEBUG,
        basis=ObserverV4EvidenceBasis.RETAINED_PUBLICATION,
    ),
    ObserverV4Pair(
        channel=ObserverV4RepresentationChannel.ANALYTICAL,
        family=ObserverV4Family.TRADE,
        gate=ObserverV4Gate.SUBJECTIVE_DEBUG,
        basis=ObserverV4EvidenceBasis.RETAINED_PUBLICATION,
        supports_publication=True,
    ),
    ObserverV4Pair(
        channel=ObserverV4RepresentationChannel.ANALYTICAL,
        family=ObserverV4Family.SUPPLY_NETWORKS,
        gate=ObserverV4Gate.SUBJECTIVE_DEBUG,
        basis=ObserverV4EvidenceBasis.RETAINED_PUBLICATION,
        supports_publication=True,
    ),
    ObserverV4Pair(
        channel=ObserverV4RepresentationChannel.ANALYTICAL,
        family=ObserverV4Family.MACRO_SOCIETY_ANALYTICS,
        gate=ObserverV4Gate.SUBJECTIVE_DEBUG,
        basis=ObserverV4EvidenceBasis.RETAINED_PUBLICATION,
        supports_publication=True,
    ),
)

OBSERVER_V4_PAIRS: Final[tuple[ObserverV4Pair, ...]] = _PAIRS
_PAIR_BY_KEY: Final[dict[tuple[str, str], ObserverV4Pair]] = {
    (pair.channel.value, pair.family.value): pair for pair in _PAIRS
}


class RepresentationLookupError(ValueError):
    """Closed lookup failure; never echoes a caller-provided slug."""

    code: Final[str] = "observer_v4_representation_unknown"


def observer_v4_pair(channel: str, family: str) -> ObserverV4Pair:
    """Resolve a pair exactly, or fail closed without echoing inputs."""

    if type(channel) is not str or type(family) is not str:
        raise RepresentationLookupError(RepresentationLookupError.code)
    pair = _PAIR_BY_KEY.get((channel, family))
    if pair is None:
        raise RepresentationLookupError(RepresentationLookupError.code)
    return pair


def observer_v4_pairs_for_channel(
    channel: ObserverV4RepresentationChannel,
) -> tuple[ObserverV4Pair, ...]:
    if type(channel) is not ObserverV4RepresentationChannel:
        raise TypeError("channel must be the closed enum")
    return tuple(pair for pair in _PAIRS if pair.channel is channel)
