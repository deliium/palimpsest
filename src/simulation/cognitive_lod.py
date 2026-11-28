"""Immutable cognitive-fidelity schedules and pure owner/tick resolution.

Schedules are selected by absolute observation tick. Resolution never consults
wall time, load, previous calls, run ordinals, world state, or a cache, so the
same owner and tick always produce the same directive.
"""

from __future__ import annotations

import logging
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from agents.cognition.fidelity import (
    CognitiveFidelityDirective,
    CognitiveFidelityLevel,
    fidelity_cadence,
)
from agents.models import AgentId

__all__ = [
    "MAX_COGNITIVE_LOD_OVERRIDES",
    "MAX_COGNITIVE_LOD_SCHEDULE_SEGMENTS",
    "MAX_COGNITIVE_LOD_TOTAL_TRANSITIONS",
    "CognitiveLodOwnerSchedule",
    "CognitiveLodResolver",
    "CognitiveLodSpec",
    "CognitiveLodTransition",
]

_LOG: Final[logging.Logger] = logging.getLogger("simulation.cognitive_lod")

MAX_COGNITIVE_LOD_SCHEDULE_SEGMENTS: Final[int] = 256
MAX_COGNITIVE_LOD_OVERRIDES: Final[int] = 4096
MAX_COGNITIVE_LOD_TOTAL_TRANSITIONS: Final[int] = 16384


def _require_exact_tick(value: object, *, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field} must be an exact int")
    if value < 0:
        raise ValueError(f"{field} must be non-negative (code=invalid_tick)")
    return value


def _require_transition_sequence(
    value: object, *, field: str
) -> tuple[CognitiveLodTransition, ...]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise TypeError(f"{field} must be a sequence")
    transitions = tuple(value)
    if not transitions:
        raise ValueError(f"{field} must be non-empty (code=empty_schedule)")
    if len(transitions) > MAX_COGNITIVE_LOD_SCHEDULE_SEGMENTS:
        raise ValueError(
            f"{field} exceeds {MAX_COGNITIVE_LOD_SCHEDULE_SEGMENTS} segments "
            "(code=schedule_too_long)"
        )
    previous_start: int | None = None
    previous_level: CognitiveFidelityLevel | None = None
    for index, transition in enumerate(transitions):
        if type(transition) is not CognitiveLodTransition:
            raise TypeError(f"{field}[{index}] must be CognitiveLodTransition")
        if previous_start is None:
            if transition.start_tick != 0:
                raise ValueError(
                    f"{field} must begin at tick 0 (code=schedule_must_start_at_zero)"
                )
        else:
            if transition.start_tick <= previous_start:
                raise ValueError(
                    f"{field} start_tick values must strictly increase "
                    "(code=schedule_not_increasing)"
                )
            if transition.level is previous_level:
                raise ValueError(
                    f"{field} must not repeat adjacent levels "
                    "(code=schedule_adjacent_duplicate)"
                )
        previous_start = transition.start_tick
        previous_level = transition.level
    return transitions


@dataclass(frozen=True, slots=True)
class CognitiveLodTransition:
    """One absolute-tick fidelity transition."""

    start_tick: int
    level: CognitiveFidelityLevel

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "start_tick",
            _require_exact_tick(
                self.start_tick, field="CognitiveLodTransition.start_tick"
            ),
        )
        if type(self.level) is not CognitiveFidelityLevel:
            raise TypeError(
                "CognitiveLodTransition.level must be CognitiveFidelityLevel"
            )


@dataclass(frozen=True, slots=True)
class CognitiveLodOwnerSchedule:
    """One founder's complete replacement schedule."""

    agent_id: AgentId
    transitions: tuple[CognitiveLodTransition, ...]

    def __post_init__(self) -> None:
        if type(self.agent_id) is not AgentId:
            raise TypeError("CognitiveLodOwnerSchedule.agent_id must be AgentId")
        object.__setattr__(
            self,
            "transitions",
            _require_transition_sequence(
                self.transitions,
                field="CognitiveLodOwnerSchedule.transitions",
            ),
        )


@dataclass(frozen=True, slots=True)
class CognitiveLodSpec:
    """Closed opt-in cognitive-fidelity configuration.

    ``default_schedule`` applies to every owner without an override. An override
    replaces the entire default schedule for that founder; later admissions
    always use the default schedule.
    """

    default_schedule: tuple[CognitiveLodTransition, ...]
    founder_overrides: tuple[CognitiveLodOwnerSchedule, ...] = ()

    def __post_init__(self) -> None:
        default_schedule = _require_transition_sequence(
            self.default_schedule, field="CognitiveLodSpec.default_schedule"
        )
        overrides = self.founder_overrides
        if isinstance(overrides, (str, bytes)) or not isinstance(overrides, Sequence):
            raise TypeError("CognitiveLodSpec.founder_overrides must be a sequence")
        overrides = tuple(overrides)
        if len(overrides) > MAX_COGNITIVE_LOD_OVERRIDES:
            raise ValueError(
                f"founder_overrides exceeds {MAX_COGNITIVE_LOD_OVERRIDES} entries "
                "(code=too_many_overrides)"
            )
        previous_agent_value: str | None = None
        seen: set[AgentId] = set()
        for index, override in enumerate(overrides):
            if type(override) is not CognitiveLodOwnerSchedule:
                raise TypeError(
                    f"founder_overrides[{index}] must be CognitiveLodOwnerSchedule"
                )
            if override.agent_id in seen:
                raise ValueError(
                    "founder_overrides agent_id values must be unique "
                    "(code=duplicate_override_agent)"
                )
            if (
                previous_agent_value is not None
                and override.agent_id.value <= previous_agent_value
            ):
                raise ValueError(
                    "founder_overrides must be strictly sorted by agent_id "
                    "(code=overrides_not_sorted)"
                )
            seen.add(override.agent_id)
            previous_agent_value = override.agent_id.value
        total = len(default_schedule) + sum(
            len(override.transitions) for override in overrides
        )
        if total > MAX_COGNITIVE_LOD_TOTAL_TRANSITIONS:
            raise ValueError(
                "schedule transitions exceed the aggregate limit "
                f"{MAX_COGNITIVE_LOD_TOTAL_TRANSITIONS} "
                "(code=too_many_transitions)"
            )
        object.__setattr__(self, "default_schedule", default_schedule)
        object.__setattr__(self, "founder_overrides", overrides)
        _LOG.debug(
            "cognitive_lod_spec_built default_segments=%s override_count=%s",
            len(default_schedule),
            len(overrides),
        )

    @property
    def transition_count(self) -> int:
        return len(self.default_schedule) + sum(
            len(override.transitions) for override in self.founder_overrides
        )

    def resolver(self) -> CognitiveLodResolver:
        return CognitiveLodResolver(self)


class CognitiveLodResolver:
    """Precompiled owner/tick resolver; safe to share across one runner."""

    __slots__ = (
        "_default_starts",
        "_defaults",
        "_override_starts",
        "_overrides",
        "_spec",
    )

    def __init__(self, spec: CognitiveLodSpec) -> None:
        if type(spec) is not CognitiveLodSpec:
            raise TypeError("CognitiveLodResolver requires CognitiveLodSpec")
        self._spec = spec
        self._defaults = spec.default_schedule
        self._default_starts = tuple(item.start_tick for item in self._defaults)
        overrides: dict[AgentId, tuple[CognitiveLodTransition, ...]] = {
            override.agent_id: override.transitions
            for override in spec.founder_overrides
        }
        self._overrides = overrides
        self._override_starts = {
            agent_id: tuple(item.start_tick for item in transitions)
            for agent_id, transitions in overrides.items()
        }

    def directive_for(
        self, agent_id: AgentId, observation_tick: int
    ) -> CognitiveFidelityDirective:
        """Resolve the most recent applicable transition for one invocation."""
        if type(agent_id) is not AgentId:
            raise TypeError("agent_id must be AgentId")
        tick = _require_exact_tick(observation_tick, field="observation_tick")
        transitions = self._overrides.get(agent_id)
        if transitions is None:
            transitions = self._defaults
            starts = self._default_starts
        else:
            starts = self._override_starts[agent_id]
        index = bisect_right(starts, tick) - 1
        if index < 0:
            # Schedules are validated to begin at tick 0, so a negative index can
            # only arise from a caller bypassing validation; fail closed.
            raise ValueError(
                "observation_tick precedes the schedule "
                "(code=tick_before_schedule)"
            )
        transition = transitions[index]
        due = (tick - transition.start_tick) % fidelity_cadence(transition.level) == 0
        return CognitiveFidelityDirective(
            level=transition.level,
            expanded_pass_due=due,
        )

    @property
    def spec(self) -> CognitiveLodSpec:
        return self._spec
