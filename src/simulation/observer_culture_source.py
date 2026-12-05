"""Bounded, neutral source rows for one observer-culture boundary.

The projector reads only narrow runtime ledgers and the detached physical
roster. It never exports fork state, memories, prompts, commands, or raw
events. The private rows exist only for the trusted experiment composer.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from simulation.cultural_evidence import CulturalBoundaryExport

__all__ = [
    "ObserverCultureCoverageState",
    "ObserverCulturePlacement",
    "ObserverCultureSourceCoverage",
    "ObserverCultureSourceError",
    "ObserverCultureSourceSet",
    "build_observer_culture_source",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "simulation.observer_culture_source"
)


class ObserverCultureSourceError(ValueError):
    """Closed source-projection failure without private payloads."""

    def __init__(self, code: str = "observer_culture_source_invalid") -> None:
        self.code = code
        _LOG.debug("observer_culture_source_rejected reason=%s", code)
        super().__init__(code)


class ObserverCultureCoverageState(StrEnum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    DISABLED = "disabled"


@dataclass(frozen=True, slots=True)
class ObserverCultureSourceCoverage:
    source: str
    state: ObserverCultureCoverageState

    def __post_init__(self) -> None:
        if type(self.source) is not str or not self.source:
            raise ObserverCultureSourceError()
        if type(self.state) is not ObserverCultureCoverageState:
            raise ObserverCultureSourceError()


@dataclass(frozen=True, slots=True)
class ObserverCulturePlacement:
    """Researcher-only physical placement joined by explicit identity binding."""

    owner_id: str
    location_id: str | None
    living: bool

    def __post_init__(self) -> None:
        if type(self.owner_id) is not str or not self.owner_id:
            raise ObserverCultureSourceError()
        if self.location_id is not None and (
            type(self.location_id) is not str or not self.location_id
        ):
            raise ObserverCultureSourceError()
        if type(self.living) is not bool:
            raise ObserverCultureSourceError()


@dataclass(frozen=True, slots=True)
class ObserverCultureSourceSet:
    """One boundary of private, bounded native sources for later compilation."""

    run_id: str
    boundary_tick: int
    state_revision: int
    cultural: CulturalBoundaryExport | None
    scientific_models: tuple[object, ...]
    social_norms: tuple[object, ...]
    social_conventions: tuple[object, ...]
    formal_rules: tuple[object, ...]
    placements: tuple[ObserverCulturePlacement, ...]
    coverage: tuple[ObserverCultureSourceCoverage, ...]

    def __post_init__(self) -> None:
        if type(self.run_id) is not str or not self.run_id:
            raise ObserverCultureSourceError()
        if type(self.boundary_tick) is not int or self.boundary_tick < 0:
            raise ObserverCultureSourceError()
        if type(self.state_revision) is not int or self.state_revision < 0:
            raise ObserverCultureSourceError()
        if self.cultural is not None and (
            type(self.cultural) is not CulturalBoundaryExport
        ):
            raise ObserverCultureSourceError()
        if self.cultural is not None and (
            self.cultural.run_id != self.run_id
            or self.cultural.boundary_tick != self.boundary_tick
        ):
            raise ObserverCultureSourceError()
        for name in (
            "scientific_models",
            "social_norms",
            "social_conventions",
            "formal_rules",
            "placements",
            "coverage",
        ):
            value = getattr(self, name)
            if not isinstance(value, tuple):
                raise ObserverCultureSourceError()
            object.__setattr__(self, name, tuple(value))
        owners = [row.owner_id for row in self.placements]
        if owners != sorted(owners) or len(owners) != len(set(owners)):
            raise ObserverCultureSourceError()
        sources = [row.source for row in self.coverage]
        if sources != sorted(sources) or len(sources) != len(set(sources)):
            raise ObserverCultureSourceError()
        _LOG.debug(
            "observer_culture_source_validated run_id=%s boundary=%s "
            "placements=%s available_sources=%s",
            self.run_id,
            self.boundary_tick,
            len(self.placements),
            sum(
                1
                for row in self.coverage
                if row.state is ObserverCultureCoverageState.AVAILABLE
            ),
        )


def build_observer_culture_source(
    *,
    run_id: str,
    boundary_tick: int,
    state_revision: int,
    cultural: CulturalBoundaryExport | None,
    scientific_models: tuple[object, ...] = (),
    social_norms: tuple[object, ...] = (),
    social_conventions: tuple[object, ...] = (),
    formal_rules: tuple[object, ...] = (),
    registrations: tuple[object, ...] = (),
    bodies: tuple[object, ...] = (),
    unavailable: tuple[str, ...] = (),
    disabled: tuple[str, ...] = (),
) -> ObserverCultureSourceSet:
    """Join only explicit ``entity_id`` to ``agent_id`` placements."""

    body_by_entity: dict[str, object] = {}
    for body in bodies:
        entity_id = getattr(getattr(body, "entity_id", None), "value", None)
        if type(entity_id) is not str:
            raise ObserverCultureSourceError()
        if entity_id in body_by_entity:
            raise ObserverCultureSourceError()
        body_by_entity[entity_id] = body
    placements: list[ObserverCulturePlacement] = []
    seen_agents: set[str] = set()
    for registration in registrations:
        agent = getattr(getattr(registration, "agent_id", None), "value", None)
        entity = getattr(getattr(registration, "entity_id", None), "value", None)
        if type(agent) is not str or type(entity) is not str:
            raise ObserverCultureSourceError()
        if agent in seen_agents:
            raise ObserverCultureSourceError()
        seen_agents.add(agent)
        body = body_by_entity.get(entity)
        if body is None:
            placements.append(
                ObserverCulturePlacement(
                    owner_id=agent, location_id=None, living=False
                )
            )
            continue
        location = getattr(getattr(body, "location_id", None), "value", None)
        living = str(getattr(getattr(body, "life_status", None), "value", "")) == (
            "alive"
        )
        placements.append(
            ObserverCulturePlacement(
                owner_id=agent,
                location_id=location if type(location) is str else None,
                living=living,
            )
        )
    placements.sort(key=lambda row: row.owner_id)
    coverage = _coverage(
        unavailable=unavailable,
        disabled=disabled,
    )
    return ObserverCultureSourceSet(
        run_id=run_id,
        boundary_tick=boundary_tick,
        state_revision=state_revision,
        cultural=cultural,
        scientific_models=tuple(scientific_models),
        social_norms=tuple(social_norms),
        social_conventions=tuple(social_conventions),
        formal_rules=tuple(formal_rules),
        placements=tuple(placements),
        coverage=coverage,
    )


_SOURCES: Final[tuple[str, ...]] = (
    "cultural_narratives",
    "formal_rules",
    "scientific_models",
    "social_conventions",
    "social_norms",
    "technology_diffusion",
    "vocabulary",
)


def _coverage(
    *,
    unavailable: tuple[str, ...],
    disabled: tuple[str, ...],
) -> tuple[ObserverCultureSourceCoverage, ...]:
    disabled_set = set(disabled)
    unavailable_set = set(unavailable)
    if not disabled_set.issubset(_SOURCES) or not unavailable_set.issubset(_SOURCES):
        raise ObserverCultureSourceError()
    if disabled_set & unavailable_set:
        raise ObserverCultureSourceError()
    rows: list[ObserverCultureSourceCoverage] = []
    for source in _SOURCES:
        if source in disabled_set:
            state = ObserverCultureCoverageState.DISABLED
        elif source in unavailable_set:
            state = ObserverCultureCoverageState.UNAVAILABLE
        else:
            state = ObserverCultureCoverageState.AVAILABLE
        rows.append(ObserverCultureSourceCoverage(source=source, state=state))
    return tuple(rows)
