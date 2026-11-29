"""Bounded, owner-local routine recognition (V4-51).

The policy learns only from an owner's own earlier native actions and the
outcomes it could observe on the following tick. It never reads world
internals, hidden hazards, other owners' data, or analysis, and it never
admits or executes a command. A shortcut only produces one ordinary immutable
``AgentCommand`` that the engine still admits and resolves normally.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Final

from agents.cognition.production import (
    RecipeBeliefSet,
    RecipeGroundingReason,
    ground_supported_recipe,
)
from agents.models import (
    AgentId,
    Goal,
    GoalId,
    GoalRelationKind,
    GoalStatus,
)
from world.actions import (
    AgentCommand,
    Eat,
    Harvest,
    Move,
    Repair,
    Sleep,
)
from world.identifiers import EntityId, RecipeId
from world.models import LifeStatus
from world.observations import (
    Observation,
    ObservationAudienceRole,
    ObservedItemPlacement,
    ObservedOccurrence,
    ObservedStructure,
)
from world.values import ItemKind

__all__ = [
    "MAX_ROUTINE_EVIDENCE",
    "MAX_ROUTINE_KEYS",
    "MAX_ROUTINE_REFRESH_STREAK",
    "MAX_ROUTINE_SIGNATURE_ITEMS",
    "ROUTINE_ALT_NEED_THRESHOLD",
    "ROUTINE_FATIGUE_THRESHOLD",
    "ROUTINE_HUNGER_THRESHOLD",
    "ROUTINE_MIN_CONFIRMATIONS",
    "ROUTINE_URGENT_NEED_THRESHOLD",
    "ROUTINE_WINDOW_TICKS",
    "RoutineActionKind",
    "RoutineAttempt",
    "RoutineCandidate",
    "RoutineContext",
    "RoutineDecisionReason",
    "RoutineDirective",
    "RoutineEntry",
    "RoutineEscalation",
    "RoutineEscalationReason",
    "RoutineEvidence",
    "RoutineIntent",
    "RoutineKey",
    "RoutineOutcomeKind",
    "RoutineOwnerState",
    "RoutineWakeCue",
    "attempt_for_command",
    "build_routine_context",
    "classify_attempt_outcome",
    "empty_routine_state",
    "has_relevant_routine",
    "need_pressure_veto",
    "record_attempt_outcome",
    "resolve_routine_candidate",
    "routine_key_for_command",
    "screen_observation",
]

MAX_ROUTINE_KEYS: Final[int] = 8
MAX_ROUTINE_EVIDENCE: Final[int] = 3
MAX_ROUTINE_REFRESH_STREAK: Final[int] = 4
ROUTINE_MIN_CONFIRMATIONS: Final[int] = 3
ROUTINE_WINDOW_TICKS: Final[int] = 128
MAX_ROUTINE_SIGNATURE_ITEMS: Final[int] = 32
MAX_ROUTINE_OCCURRENCES: Final[int] = 64
ROUTINE_HUNGER_THRESHOLD: Final[float] = 35.0
ROUTINE_FATIGUE_THRESHOLD: Final[float] = 35.0
ROUTINE_URGENT_NEED_THRESHOLD: Final[float] = 75.0
ROUTINE_ALT_NEED_THRESHOLD: Final[float] = 35.0


class RoutineActionKind(StrEnum):
    MOVE = "move"
    HARVEST = "harvest"
    REPAIR = "repair"
    EAT = "eat"
    SLEEP = "sleep"


class RoutineDecisionReason(StrEnum):
    SELECTED = "selected"
    NO_CONTEXT = "no_context"
    NO_EVIDENCE = "no_evidence"
    STALE_EVIDENCE = "stale_evidence"
    CONTEXT_MISMATCH = "context_mismatch"
    FOCUS_MISMATCH = "focus_mismatch"
    UNSUPPORTED = "unsupported"
    NO_TARGET = "no_target"
    PRECONDITION = "precondition"
    AMBIGUOUS = "ambiguous"


class RoutineOutcomeKind(StrEnum):
    SUCCESS = "success"
    MISS = "miss"
    UNKNOWN = "unknown"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class RoutineIntent:
    """Prior native intention label/direction copied into evidence."""

    label: str
    direction: str | None = None

    def __post_init__(self) -> None:
        if type(self.label) is not str or not self.label:
            raise TypeError("RoutineIntent.label must be a non-empty str")
        if self.direction is not None and type(self.direction) is not str:
            raise TypeError("RoutineIntent.direction must be str or None")


@dataclass(frozen=True, slots=True)
class RoutineContext:
    """Bounded structural signature of one owner observation.

    Exact quantities, integrity values, revision/day-phase churn, own inventory
    identities, and cheap physiology changes are deliberately excluded so they
    cannot manufacture novelty.
    """

    location_id: str
    weather: str | None
    season: str | None
    temperature: str | None
    hazards: tuple[str, ...] | None
    resources: tuple[tuple[str, str], ...]
    exits: tuple[tuple[str, str], ...]
    structures: tuple[tuple[str, str], ...]
    bodies: tuple[str, ...]
    item_kinds: tuple[str, ...]
    goal_states: tuple[tuple[str, str], ...]
    goal_relations: tuple[tuple[str, str], ...]
    overflow: bool = False

    def __post_init__(self) -> None:
        if type(self.location_id) is not str or not self.location_id:
            raise TypeError("RoutineContext.location_id must be a non-empty str")
        for name in ("weather", "season", "temperature"):
            value = getattr(self, name)
            if value is not None and type(value) is not str:
                raise TypeError(f"RoutineContext.{name} must be str or None")
        if self.hazards is not None:
            if type(self.hazards) is not tuple or any(
                type(item) is not str for item in self.hazards
            ):
                raise TypeError("RoutineContext.hazards must be a str tuple or None")
        for name in (
            "resources",
            "exits",
            "structures",
            "goal_states",
            "goal_relations",
        ):
            rows = getattr(self, name)
            if type(rows) is not tuple:
                raise TypeError(f"RoutineContext.{name} must be a tuple")
            for row in rows:
                if (
                    type(row) is not tuple
                    or len(row) != 2
                    or type(row[0]) is not str
                    or type(row[1]) is not str
                ):
                    raise TypeError(
                        f"RoutineContext.{name} rows must be (str, str) tuples"
                    )
        for name in ("bodies", "item_kinds"):
            rows = getattr(self, name)
            if type(rows) is not tuple or any(type(item) is not str for item in rows):
                raise TypeError(f"RoutineContext.{name} must be a str tuple")
        if type(self.overflow) is not bool:
            raise TypeError("RoutineContext.overflow must be bool")

    def observation_matches(self, other: RoutineContext) -> bool:
        """Compare only observation-visible structure, never goal metadata."""
        if type(other) is not RoutineContext:
            raise TypeError("other must be RoutineContext")
        return (
            self.location_id == other.location_id
            and self.weather == other.weather
            and self.season == other.season
            and self.temperature == other.temperature
            and self.hazards == other.hazards
            and self.resources == other.resources
            and self.exits == other.exits
            and self.structures == other.structures
            and self.bodies == other.bodies
            and self.item_kinds == other.item_kinds
            and self.overflow == other.overflow
        )


@dataclass(frozen=True, slots=True)
class RoutineKey:
    """Action class + exact origin + action-specific selector."""

    kind: RoutineActionKind
    origin_id: EntityId
    selector: str

    def __post_init__(self) -> None:
        if type(self.kind) is not RoutineActionKind:
            raise TypeError("RoutineKey.kind must be RoutineActionKind")
        if type(self.origin_id) is not EntityId:
            raise TypeError("RoutineKey.origin_id must be EntityId")
        if type(self.selector) is not str or not self.selector:
            raise TypeError("RoutineKey.selector must be a non-empty str")

    @property
    def token(self) -> tuple[str, str, str]:
        return (self.kind.value, self.origin_id.value, self.selector)


@dataclass(frozen=True, slots=True)
class RoutineEvidence:
    """One witnessed native success for a key."""

    tick: int
    context: RoutineContext
    focus_id: str | None
    intent: RoutineIntent

    def __post_init__(self) -> None:
        if isinstance(self.tick, bool) or type(self.tick) is not int:
            raise TypeError("RoutineEvidence.tick must be an exact int")
        if self.tick < 0:
            raise ValueError("RoutineEvidence.tick must be non-negative")
        if type(self.context) is not RoutineContext:
            raise TypeError("RoutineEvidence.context must be RoutineContext")
        if self.focus_id is not None and type(self.focus_id) is not str:
            raise TypeError("RoutineEvidence.focus_id must be str or None")
        if type(self.intent) is not RoutineIntent:
            raise TypeError("RoutineEvidence.intent must be RoutineIntent")


@dataclass(frozen=True, slots=True)
class RoutineEntry:
    key: RoutineKey
    evidence: tuple[RoutineEvidence, ...] = ()

    def __post_init__(self) -> None:
        if type(self.key) is not RoutineKey:
            raise TypeError("RoutineEntry.key must be RoutineKey")
        if type(self.evidence) is not tuple:
            raise TypeError("RoutineEntry.evidence must be a tuple")
        if len(self.evidence) > MAX_ROUTINE_EVIDENCE:
            raise ValueError("RoutineEntry.evidence exceeds the evidence cap")
        previous_tick: int | None = None
        for evidence in self.evidence:
            if type(evidence) is not RoutineEvidence:
                raise TypeError("RoutineEntry.evidence entries must be RoutineEvidence")
            if previous_tick is not None and evidence.tick <= previous_tick:
                raise ValueError("RoutineEntry.evidence ticks must strictly increase")
            previous_tick = evidence.tick


@dataclass(frozen=True, slots=True)
class RoutineAttempt:
    """One outstanding owner attempt awaiting next-observation corroboration."""

    actor_id: EntityId
    tick: int
    key: RoutineKey
    command: AgentCommand
    context: RoutineContext
    focus_id: str | None
    intent: RoutineIntent
    routine: bool
    prior_fatigue: float
    prior_integrity: float | None = None
    prior_inventory: tuple[EntityId, ...] = ()
    applied: bool | None = None

    def __post_init__(self) -> None:
        if type(self.actor_id) is not EntityId:
            raise TypeError("RoutineAttempt.actor_id must be EntityId")
        if isinstance(self.tick, bool) or type(self.tick) is not int:
            raise TypeError("RoutineAttempt.tick must be an exact int")
        if self.tick < 0:
            raise ValueError("RoutineAttempt.tick must be non-negative")
        if type(self.key) is not RoutineKey:
            raise TypeError("RoutineAttempt.key must be RoutineKey")
        if type(self.context) is not RoutineContext:
            raise TypeError("RoutineAttempt.context must be RoutineContext")
        if self.focus_id is not None and type(self.focus_id) is not str:
            raise TypeError("RoutineAttempt.focus_id must be str or None")
        if type(self.intent) is not RoutineIntent:
            raise TypeError("RoutineAttempt.intent must be RoutineIntent")
        if type(self.routine) is not bool:
            raise TypeError("RoutineAttempt.routine must be bool")
        if isinstance(self.prior_fatigue, bool) or not isinstance(
            self.prior_fatigue, (int, float)
        ):
            raise TypeError("RoutineAttempt.prior_fatigue must be a number")
        if self.prior_integrity is not None and (
            isinstance(self.prior_integrity, bool)
            or not isinstance(self.prior_integrity, (int, float))
        ):
            raise TypeError("RoutineAttempt.prior_integrity must be a number or None")
        if type(self.prior_inventory) is not tuple or any(
            type(item) is not EntityId for item in self.prior_inventory
        ):
            raise TypeError("RoutineAttempt.prior_inventory must be EntityId tuple")
        if self.applied is not None and type(self.applied) is not bool:
            raise TypeError("RoutineAttempt.applied must be bool or None")


@dataclass(frozen=True, slots=True)
class RoutineOwnerState:
    """Bounded owner-local routine state suitable for checkpoint equality."""

    owner_id: AgentId
    entries: tuple[RoutineEntry, ...] = ()
    previous_tick: int | None = None
    previous_context: RoutineContext | None = None
    attempt: RoutineAttempt | None = None
    consecutive_routine_invocations: int = 0
    previous_health: float | None = None
    previous_unwell: bool = False

    def __post_init__(self) -> None:
        if type(self.owner_id) is not AgentId:
            raise TypeError("RoutineOwnerState.owner_id must be AgentId")
        if type(self.entries) is not tuple:
            raise TypeError("RoutineOwnerState.entries must be a tuple")
        if len(self.entries) > MAX_ROUTINE_KEYS:
            raise ValueError("RoutineOwnerState.entries exceeds the key cap")
        tokens: list[tuple[str, str, str]] = []
        for entry in self.entries:
            if type(entry) is not RoutineEntry:
                raise TypeError(
                    "RoutineOwnerState.entries entries must be RoutineEntry"
                )
            tokens.append(entry.key.token)
        if tokens != sorted(set(tokens)):
            raise ValueError("RoutineOwnerState.entries must be sorted and unique")
        if self.previous_tick is not None:
            if (
                isinstance(self.previous_tick, bool)
                or type(self.previous_tick) is not int
            ):
                raise TypeError("RoutineOwnerState.previous_tick must be an exact int")
            if self.previous_tick < 0:
                raise ValueError("RoutineOwnerState.previous_tick must be non-negative")
        if self.previous_context is not None and (
            type(self.previous_context) is not RoutineContext
        ):
            raise TypeError(
                "RoutineOwnerState.previous_context must be RoutineContext or None"
            )
        if self.attempt is not None and type(self.attempt) is not RoutineAttempt:
            raise TypeError("RoutineOwnerState.attempt must be RoutineAttempt or None")
        if (
            isinstance(self.consecutive_routine_invocations, bool)
            or type(self.consecutive_routine_invocations) is not int
            or self.consecutive_routine_invocations < 0
        ):
            raise TypeError(
                "RoutineOwnerState.consecutive_routine_invocations must be a "
                "non-negative int"
            )
        if self.previous_health is not None and (
            isinstance(self.previous_health, bool)
            or not isinstance(self.previous_health, (int, float))
        ):
            raise TypeError(
                "RoutineOwnerState.previous_health must be a number or None"
            )
        if type(self.previous_unwell) is not bool:
            raise TypeError("RoutineOwnerState.previous_unwell must be bool")


@dataclass(frozen=True, slots=True)
class RoutineCandidate:
    """Pure decision result: one command or a closed fallback reason."""

    reason: RoutineDecisionReason
    key: RoutineKey | None = None
    command: AgentCommand | None = None
    intent: RoutineIntent | None = None

    def __post_init__(self) -> None:
        if type(self.reason) is not RoutineDecisionReason:
            raise TypeError("RoutineCandidate.reason must be RoutineDecisionReason")
        if self.reason is RoutineDecisionReason.SELECTED:
            if self.key is None or self.command is None or self.intent is None:
                raise ValueError("selected routine requires key, command, and intent")
        elif self.command is not None:
            raise ValueError("non-selected routine must not carry a command")


def empty_routine_state(owner_id: AgentId) -> RoutineOwnerState:
    if type(owner_id) is not AgentId:
        raise TypeError("owner_id must be AgentId")
    return RoutineOwnerState(owner_id)


@dataclass(frozen=True, slots=True)
class RoutineDirective:
    """Opaque per-owner directive passed from the runner into cognition."""

    state: RoutineOwnerState
    previous_focus_id: str | None = None
    reflection_due: bool = False
    previous_result_signal: bool = False
    shortcut_allowed: bool = True

    def __post_init__(self) -> None:
        if type(self.state) is not RoutineOwnerState:
            raise TypeError("RoutineDirective.state must be RoutineOwnerState")
        if self.previous_focus_id is not None and (
            type(self.previous_focus_id) is not str
        ):
            raise TypeError("RoutineDirective.previous_focus_id must be str or None")
        if type(self.reflection_due) is not bool:
            raise TypeError("RoutineDirective.reflection_due must be bool")
        if type(self.previous_result_signal) is not bool:
            raise TypeError("RoutineDirective.previous_result_signal must be bool")
        if type(self.shortcut_allowed) is not bool:
            raise TypeError("RoutineDirective.shortcut_allowed must be bool")


def attempt_for_command(
    state: RoutineOwnerState,
    observation: Observation,
    command: AgentCommand,
    *,
    focus_id: GoalId | None = None,
    intent: RoutineIntent,
    routine: bool,
) -> RoutineAttempt | None:
    """Build bounded attempt metadata for one ordinary owner command."""
    if type(state) is not RoutineOwnerState:
        raise TypeError("state must be RoutineOwnerState")
    if type(observation) is not Observation:
        raise TypeError("observation must be Observation")
    if type(intent) is not RoutineIntent:
        raise TypeError("intent must be RoutineIntent")
    if type(routine) is not bool:
        raise TypeError("routine must be bool")
    body = observation.self_body
    if body is None or body.life_status is not LifeStatus.ALIVE:
        return None
    key = _key_for_command(command, body.location_id)
    if key is None:
        return None
    context = build_routine_context(observation)
    if context is None:
        return None
    prior_integrity: float | None = None
    if type(command) is Repair:
        structure = _visible_structure(observation, command.structure_id)
        if structure is None:
            return None
        prior_integrity = structure.integrity
    return RoutineAttempt(
        actor_id=body.entity_id,
        tick=observation.tick,
        key=key,
        command=command,
        context=context,
        focus_id=_focus_token(focus_id),
        intent=intent,
        routine=routine,
        prior_fatigue=body.fatigue.value,
        prior_integrity=prior_integrity,
        prior_inventory=tuple(body.inventory),
    )


def _clamp_rows(rows: list[tuple[str, str]]) -> tuple[tuple[str, str], ...]:
    return tuple(sorted(set(rows)))


def _bounded_observation_sets(
    observation: Observation,
) -> tuple[
    tuple[tuple[str, str], ...],
    tuple[tuple[str, str], ...],
    tuple[tuple[str, str], ...],
    tuple[str, ...],
    tuple[str, ...],
    tuple[str, ...] | None,
    bool,
]:
    overflow = False
    if (
        len(observation.items) > MAX_ROUTINE_SIGNATURE_ITEMS
        or len(observation.resources) > MAX_ROUTINE_SIGNATURE_ITEMS
        or len(observation.structures) > MAX_ROUTINE_SIGNATURE_ITEMS
        or len(observation.exits) > MAX_ROUTINE_SIGNATURE_ITEMS
        or len(observation.visible_bodies) > MAX_ROUTINE_SIGNATURE_ITEMS
        or (
            observation.hazard_kinds is not None
            and len(observation.hazard_kinds) > MAX_ROUTINE_SIGNATURE_ITEMS
        )
        or len(observation.occurrences) > MAX_ROUTINE_OCCURRENCES
        or len(observation.communications) > MAX_ROUTINE_OCCURRENCES
    ):
        overflow = True
    resources = _clamp_rows(
        [
            (row.entity_id.value, row.kind.value)
            for row in observation.resources
            if row.quantity > 0
        ]
    )
    exits = _clamp_rows(
        [
            (
                row.destination_id.value,
                "-" if row.route_status is None else row.route_status,
            )
            for row in observation.exits
        ]
    )
    structures = _clamp_rows(
        [(row.entity_id.value, row.kind.value) for row in observation.structures]
    )
    bodies = tuple(sorted({row.entity_id.value for row in observation.visible_bodies}))
    item_kinds = tuple(
        sorted(
            {
                row.kind.value
                for row in observation.items
                if row.placement is not ObservedItemPlacement.HELD_BY_SELF
            }
        )
    )
    hazards: tuple[str, ...] | None = None
    if observation.hazard_kinds is not None:
        hazards = tuple(sorted({kind.value for kind in observation.hazard_kinds}))
    return resources, exits, structures, bodies, item_kinds, hazards, overflow


def _bounded_goal_rows(
    goals: tuple[Goal, ...],
) -> tuple[tuple[tuple[str, str], ...], tuple[tuple[str, str], ...], bool]:
    overflow = len(goals) > MAX_ROUTINE_SIGNATURE_ITEMS
    states = _clamp_rows(
        [
            (goal.goal_id.value, goal.status.value)
            for goal in goals
            if goal.status in {GoalStatus.ACTIVE, GoalStatus.SUSPENDED}
        ]
    )
    active = {goal.goal_id.value for goal in goals if goal.status is GoalStatus.ACTIVE}
    relations = _clamp_rows(
        [
            (goal.goal_id.value, edge.target_goal_id.value)
            for goal in goals
            if goal.status is GoalStatus.ACTIVE
            for edge in goal.relations
            if edge.kind is GoalRelationKind.COMPETES_WITH
            and edge.target_goal_id.value in active
        ]
    )
    return states, relations, overflow


def build_routine_context(
    observation: Observation,
    goals: tuple[Goal, ...] = (),
) -> RoutineContext | None:
    """Build a bounded structural signature; ``None`` when no live self."""
    if type(observation) is not Observation:
        raise TypeError("observation must be Observation")
    body = observation.self_body
    if body is None or body.life_status is not LifeStatus.ALIVE:
        return None
    if type(goals) is not tuple:
        raise TypeError("goals must be a tuple")
    resources, exits, structures, bodies, item_kinds, hazards, overflow = (
        _bounded_observation_sets(observation)
    )
    goal_states, goal_relations, goal_overflow = _bounded_goal_rows(goals)
    return RoutineContext(
        location_id=body.location_id.value,
        weather=None
        if observation.weather_condition is None
        else observation.weather_condition.value,
        season=None if observation.season is None else observation.season.value,
        temperature=(
            None
            if observation.temperature_band is None
            else observation.temperature_band.value
        ),
        hazards=hazards,
        resources=resources,
        exits=exits,
        structures=structures,
        bodies=bodies,
        item_kinds=item_kinds,
        goal_states=goal_states,
        goal_relations=goal_relations,
        overflow=overflow or goal_overflow,
    )


def _key_for_command(command: AgentCommand, origin_id: EntityId) -> RoutineKey | None:
    if type(command) is Move:
        return RoutineKey(
            RoutineActionKind.MOVE, origin_id, command.destination_id.value
        )
    if type(command) is Harvest:
        return RoutineKey(
            RoutineActionKind.HARVEST,
            origin_id,
            f"{command.recipe_id.value}|{command.resource_id.value}",
        )
    if type(command) is Repair:
        return RoutineKey(
            RoutineActionKind.REPAIR,
            origin_id,
            f"{command.recipe_id.value}|{command.structure_id.value}",
        )
    if type(command) is Eat:
        return RoutineKey(RoutineActionKind.EAT, origin_id, "food")
    if type(command) is Sleep:
        return RoutineKey(RoutineActionKind.SLEEP, origin_id, "-")
    return None


def routine_key_for_command(
    command: AgentCommand, observation: Observation
) -> RoutineKey | None:
    """Return the bounded key for a supported command, else ``None``."""
    if type(observation) is not Observation:
        raise TypeError("observation must be Observation")
    body = observation.self_body
    if body is None or body.life_status is not LifeStatus.ALIVE:
        return None
    return _key_for_command(command, body.location_id)


def _held_food_ids(observation: Observation) -> tuple[EntityId, ...]:
    body = observation.self_body
    assert body is not None
    inventory = set(body.inventory)
    found = [
        row.entity_id
        for row in observation.items
        if row.kind is ItemKind.FOOD
        and row.placement is ObservedItemPlacement.HELD_BY_SELF
        and row.entity_id in inventory
    ]
    return tuple(sorted(set(found), key=lambda item: item.value))


def _visible_structure(
    observation: Observation, entity_id: EntityId
) -> ObservedStructure | None:
    for row in observation.structures:
        if row.entity_id == entity_id:
            return row
    return None


def _visible_resource_positive(observation: Observation, entity_id: EntityId) -> bool:
    return any(
        row.entity_id == entity_id and row.quantity > 0 for row in observation.resources
    )


def _compile_for_key(
    key: RoutineKey,
    observation: Observation,
    recipe_beliefs: RecipeBeliefSet | None,
) -> tuple[AgentCommand | None, RoutineDecisionReason]:
    body = observation.self_body
    if body is None or body.life_status is not LifeStatus.ALIVE:
        return None, RoutineDecisionReason.NO_CONTEXT
    if body.location_id != key.origin_id:
        return None, RoutineDecisionReason.CONTEXT_MISMATCH
    if key.kind is RoutineActionKind.MOVE:
        destination = None
        for exit_row in observation.exits:
            if exit_row.destination_id.value != key.selector:
                continue
            if exit_row.travel_duration_ticks is not None:
                return None, RoutineDecisionReason.PRECONDITION
            if exit_row.route_status not in {None, "open"}:
                return None, RoutineDecisionReason.PRECONDITION
            destination = exit_row.destination_id
            break
        if destination is None:
            return None, RoutineDecisionReason.NO_TARGET
        if body.journey is not None:
            return None, RoutineDecisionReason.PRECONDITION
        return Move(destination), RoutineDecisionReason.SELECTED
    if key.kind in {RoutineActionKind.HARVEST, RoutineActionKind.REPAIR}:
        recipe_token, _, entity_token = key.selector.partition("|")
        if not recipe_token or not entity_token:
            return None, RoutineDecisionReason.NO_TARGET
        if recipe_beliefs is None:
            return None, RoutineDecisionReason.UNSUPPORTED
        grounding = ground_supported_recipe(
            recipe_beliefs, RecipeId(recipe_token), observation
        )
        if grounding.reason is RecipeGroundingReason.UNSUPPORTED:
            return None, RoutineDecisionReason.UNSUPPORTED
        if grounding.reason is RecipeGroundingReason.NO_TARGET:
            return None, RoutineDecisionReason.NO_TARGET
        command = grounding.command
        expected_entity = EntityId(entity_token)
        if key.kind is RoutineActionKind.HARVEST:
            if type(command) is not Harvest or command.resource_id != expected_entity:
                return None, RoutineDecisionReason.NO_TARGET
            if not _visible_resource_positive(observation, expected_entity):
                return None, RoutineDecisionReason.NO_TARGET
            return command, RoutineDecisionReason.SELECTED
        if type(command) is not Repair or command.structure_id != expected_entity:
            return None, RoutineDecisionReason.NO_TARGET
        structure = _visible_structure(observation, expected_entity)
        integrity = getattr(structure, "integrity", None)
        if structure is None or not isinstance(integrity, (int, float)):
            return None, RoutineDecisionReason.NO_TARGET
        if float(integrity) >= 1.0:
            return None, RoutineDecisionReason.PRECONDITION
        return command, RoutineDecisionReason.SELECTED
    if key.kind is RoutineActionKind.EAT:
        if body.hunger.value < ROUTINE_HUNGER_THRESHOLD:
            return None, RoutineDecisionReason.PRECONDITION
        food_ids = _held_food_ids(observation)
        if not food_ids:
            return None, RoutineDecisionReason.NO_TARGET
        return Eat(food_ids[0]), RoutineDecisionReason.SELECTED
    if key.kind is RoutineActionKind.SLEEP:
        if body.fatigue.value < ROUTINE_FATIGUE_THRESHOLD:
            return None, RoutineDecisionReason.PRECONDITION
        if body.journey is not None:
            return None, RoutineDecisionReason.PRECONDITION
        return Sleep(), RoutineDecisionReason.SELECTED
    return None, RoutineDecisionReason.NO_TARGET


def _recent(entry: RoutineEntry, tick: int) -> tuple[RoutineEvidence, ...]:
    lower = tick - ROUTINE_WINDOW_TICKS
    return tuple(
        evidence for evidence in entry.evidence if lower <= evidence.tick < tick
    )


def _expire_entries(
    entries: tuple[RoutineEntry, ...], tick: int
) -> tuple[RoutineEntry, ...]:
    kept = [entry for entry in entries if _recent(entry, tick)]
    return _cap_entries(kept)


def _cap_entries(entries: list[RoutineEntry]) -> tuple[RoutineEntry, ...]:
    if len(entries) <= MAX_ROUTINE_KEYS:
        return tuple(sorted(entries, key=lambda entry: entry.key.token))

    def recency(entry: RoutineEntry) -> tuple[int, tuple[str, str, str]]:
        last = entry.evidence[-1].tick if entry.evidence else -1
        return (-last, entry.key.token)

    kept = sorted(entries, key=recency)[:MAX_ROUTINE_KEYS]
    return tuple(sorted(kept, key=lambda entry: entry.key.token))


def _focus_token(focus_id: GoalId | None) -> str | None:
    if focus_id is None:
        return None
    if type(focus_id) is not GoalId:
        raise TypeError("focus_id must be GoalId or None")
    return focus_id.value


def resolve_routine_candidate(
    state: RoutineOwnerState,
    observation: Observation,
    *,
    goals: tuple[Goal, ...] = (),
    focus_id: GoalId | None = None,
    recipe_beliefs: RecipeBeliefSet | None = None,
) -> RoutineCandidate:
    """Select at most one familiar command from owner-visible evidence."""
    if type(state) is not RoutineOwnerState:
        raise TypeError("state must be RoutineOwnerState")
    if type(observation) is not Observation:
        raise TypeError("observation must be Observation")
    body = observation.self_body
    if body is None or body.entity_id != observation.observer_id:
        return RoutineCandidate(RoutineDecisionReason.NO_CONTEXT)
    context = build_routine_context(observation, goals)
    if context is None or context.overflow:
        return RoutineCandidate(RoutineDecisionReason.NO_CONTEXT)
    focus = _focus_token(focus_id)
    tick = observation.tick
    entries = _expire_entries(state.entries, tick)
    eligible: list[tuple[RoutineEntry, RoutineIntent]] = []
    saw_recent = False
    saw_context = False
    saw_focus = False
    for entry in entries:
        recent = _recent(entry, tick)
        if not recent:
            continue
        saw_recent = True
        if len(recent) < ROUTINE_MIN_CONFIRMATIONS:
            continue
        context_matches = [
            evidence
            for evidence in recent
            if evidence.context.observation_matches(context)
        ]
        if not context_matches:
            saw_context = True
            continue
        matching = [
            evidence for evidence in context_matches if evidence.focus_id == focus
        ]
        if not matching:
            saw_focus = True
            continue
        eligible.append((entry, matching[-1].intent))
    if not eligible:
        if saw_context:
            return RoutineCandidate(RoutineDecisionReason.CONTEXT_MISMATCH)
        if saw_focus:
            return RoutineCandidate(RoutineDecisionReason.FOCUS_MISMATCH)
        if saw_recent:
            return RoutineCandidate(RoutineDecisionReason.STALE_EVIDENCE)
        return RoutineCandidate(RoutineDecisionReason.NO_EVIDENCE)
    selected: list[tuple[RoutineKey, AgentCommand, RoutineIntent]] = []
    reasons: list[RoutineDecisionReason] = []
    for entry, intent in eligible:
        command, reason = _compile_for_key(entry.key, observation, recipe_beliefs)
        if command is None:
            reasons.append(reason)
            continue
        selected.append((entry.key, command, intent))
    if not selected:
        for reason in (
            RoutineDecisionReason.NO_TARGET,
            RoutineDecisionReason.UNSUPPORTED,
            RoutineDecisionReason.PRECONDITION,
            RoutineDecisionReason.CONTEXT_MISMATCH,
        ):
            if reason in reasons:
                return RoutineCandidate(reason)
        return RoutineCandidate(RoutineDecisionReason.NO_TARGET)
    distinct = {key.token for key, _command, _intent in selected}
    if len(distinct) > 1:
        return RoutineCandidate(RoutineDecisionReason.AMBIGUOUS)
    key, command, intent = selected[0]
    return RoutineCandidate(
        RoutineDecisionReason.SELECTED,
        key=key,
        command=command,
        intent=intent,
    )


def has_relevant_routine(
    state: RoutineOwnerState,
    observation: Observation,
) -> bool:
    """Whether the owner retains a currently usable history at this origin."""
    body = observation.self_body
    if body is None or body.life_status is not LifeStatus.ALIVE:
        return False
    tick = observation.tick
    for entry in _expire_entries(state.entries, tick):
        if entry.key.origin_id != body.location_id:
            continue
        recent = _recent(entry, tick)
        if len(recent) >= ROUTINE_MIN_CONFIRMATIONS:
            return True
    return False


class RoutineEscalationReason(StrEnum):
    """Deterministic shortcut veto classes in fixed evaluation order."""

    UNEXPECTED_RESULT = "unexpected_result"
    DANGER = "danger"
    SOCIAL_INPUT = "social_input"
    NOVEL_OBSERVATION = "novel_observation"
    GOAL_CONFLICT = "goal_conflict"
    REFLECTION_DUE = "reflection_due"
    REFRESH_DUE = "refresh_due"
    NEED_PRESSURE = "need_pressure"


class RoutineWakeCue(StrEnum):
    """Owner-local cues that may add a V4-50 wake for a relevant routine."""

    UNEXPECTED_RESULT = "unexpected_result"
    THREAT = "threat"
    SOCIAL_INTERACTION = "social_interaction"
    IMPORTANT_OBSERVATION = "important_observation"
    GOAL_TRANSITION = "goal_transition"
    ENVIRONMENTAL_CHANGE = "environmental_change"


@dataclass(frozen=True, slots=True)
class RoutineEscalation:
    """Current-observation shortcut vetoes and additional wake cues."""

    reasons: tuple[RoutineEscalationReason, ...] = ()
    wake_cues: tuple[RoutineWakeCue, ...] = ()

    def __post_init__(self) -> None:
        if type(self.reasons) is not tuple or any(
            type(reason) is not RoutineEscalationReason for reason in self.reasons
        ):
            raise TypeError("RoutineEscalation.reasons must be a tuple of reasons")
        if type(self.wake_cues) is not tuple or any(
            type(cue) is not RoutineWakeCue for cue in self.wake_cues
        ):
            raise TypeError("RoutineEscalation.wake_cues must be a tuple of cues")
        if self.reasons != tuple(
            reason for reason in RoutineEscalationReason if reason in set(self.reasons)
        ):
            raise ValueError("RoutineEscalation.reasons must be in canonical order")
        if self.wake_cues != tuple(
            cue for cue in RoutineWakeCue if cue in set(self.wake_cues)
        ):
            raise ValueError("RoutineEscalation.wake_cues must be in canonical order")

    @property
    def vetoes(self) -> bool:
        return bool(self.reasons)


def _known_origins(state: RoutineOwnerState) -> frozenset[str]:
    return frozenset(entry.key.origin_id.value for entry in state.entries)


def _environment_signature(context: RoutineContext) -> tuple[object, ...]:
    return (
        context.weather,
        context.season,
        context.temperature,
        context.hazards,
        context.resources,
        context.exits,
    )


def _structure_signature(context: RoutineContext) -> tuple[object, ...]:
    return (context.structures, context.bodies, context.item_kinds)


def _is_novel_observation(
    previous: RoutineContext | None,
    current: RoutineContext,
    known_origins: frozenset[str],
) -> bool:
    if current.overflow:
        return True
    if previous is None:
        return False
    if previous.location_id != current.location_id:
        return not (
            previous.location_id in known_origins
            and current.location_id in known_origins
        )
    return _environment_signature(previous) != _environment_signature(
        current
    ) or _structure_signature(previous) != _structure_signature(current)


def need_pressure_veto(
    observation: Observation, key: RoutineKey | None
) -> RoutineEscalationReason | None:
    """Return a need-pressure veto for a candidate, or ``None``."""
    body = observation.self_body
    if body is None or body.life_status is not LifeStatus.ALIVE:
        return RoutineEscalationReason.NEED_PRESSURE
    needs = (body.hunger.value, body.thirst.value, body.fatigue.value)
    if max(needs) >= ROUTINE_URGENT_NEED_THRESHOLD:
        return RoutineEscalationReason.NEED_PRESSURE
    if key is None:
        return None
    if key.kind is RoutineActionKind.EAT:
        other = max(body.thirst.value, body.fatigue.value)
    elif key.kind is RoutineActionKind.SLEEP:
        other = max(body.hunger.value, body.thirst.value)
    else:
        other = max(needs)
    if other >= ROUTINE_ALT_NEED_THRESHOLD:
        return RoutineEscalationReason.NEED_PRESSURE
    return None


def screen_observation(
    state: RoutineOwnerState,
    observation: Observation,
    *,
    goals: tuple[Goal, ...] = (),
    focus_id: GoalId | None = None,
    previous_focus_id: GoalId | None = None,
    foci_ids: tuple[GoalId, ...] = (),
    reflection_due: bool = False,
    previous_result_signal: bool = False,
    key: RoutineKey | None = None,
) -> RoutineEscalation:
    """Classify current-observation shortcut vetoes and extra wake cues."""
    if type(state) is not RoutineOwnerState:
        raise TypeError("state must be RoutineOwnerState")
    if type(observation) is not Observation:
        raise TypeError("observation must be Observation")
    if type(reflection_due) is not bool:
        raise TypeError("reflection_due must be bool")
    if type(previous_result_signal) is not bool:
        raise TypeError("previous_result_signal must be bool")
    body = observation.self_body
    if body is None or body.life_status is not LifeStatus.ALIVE:
        return RoutineEscalation((RoutineEscalationReason.NEED_PRESSURE,))
    if type(goals) is not tuple:
        raise TypeError("goals must be a tuple")
    for focus in (focus_id, previous_focus_id):
        if focus is not None and type(focus) is not GoalId:
            raise TypeError("focus ids must be GoalId or None")
    if type(foci_ids) is not tuple or any(
        type(focus) is not GoalId for focus in foci_ids
    ):
        raise TypeError("foci_ids must be a tuple of GoalId")
    tick = observation.tick
    current = build_routine_context(observation, goals)
    if current is None:
        return RoutineEscalation((RoutineEscalationReason.NEED_PRESSURE,))
    previous = state.previous_context
    known = _known_origins(state)
    focus_token = None if focus_id is None else focus_id.value
    prior_focus = None if previous_focus_id is None else previous_focus_id.value

    reasons: set[RoutineEscalationReason] = set()
    cues: set[RoutineWakeCue] = set()

    if (state.attempt is not None and state.attempt.routine) or (
        previous_result_signal
    ):
        reasons.add(RoutineEscalationReason.UNEXPECTED_RESULT)
        cues.add(RoutineWakeCue.UNEXPECTED_RESULT)

    fresh = tuple(
        occurrence
        for occurrence in observation.occurrences
        if occurrence.provenance.source_tick == tick - 1
    )
    danger_roles = {
        ObservationAudienceRole.ACTOR,
        ObservationAudienceRole.TARGET,
        ObservationAudienceRole.WITNESS,
    }
    fresh_attack = any(
        occurrence.kind == "attack" and occurrence.audience_role in danger_roles
        for occurrence in fresh
    )
    fresh_death = any(
        occurrence.kind == "died" and occurrence.audience_role in danger_roles
        for occurrence in fresh
    )
    visible_hazards = current.hazards
    new_hazard = (
        visible_hazards is not None
        and bool(visible_hazards)
        and (previous is None or visible_hazards != previous.hazards)
    )
    critical = body.health.value <= 25
    health_drop = (
        state.previous_health is not None
        and state.previous_health - body.health.value >= 5
    )
    new_unwell = body.symptom_cue == "unwell" and not state.previous_unwell
    if (
        fresh_attack
        or fresh_death
        or (visible_hazards is not None and bool(visible_hazards))
        or new_unwell
        or critical
        or health_drop
    ):
        reasons.add(RoutineEscalationReason.DANGER)
        if (
            fresh_attack
            or fresh_death
            or new_hazard
            or new_unwell
            or health_drop
            or (
                critical
                and state.previous_health is not None
                and state.previous_health > 25
            )
        ):
            cues.add(RoutineWakeCue.THREAT)
    if new_hazard:
        cues.add(RoutineWakeCue.ENVIRONMENTAL_CHANGE)

    addressed = any(
        communication.provenance.source_tick == tick - 1
        and communication.listener_id == observation.observer_id
        and communication.speaker_id != observation.observer_id
        for communication in observation.communications
    )
    hostile = any(
        occurrence.kind in {"attack", "public_good_opposed"}
        and occurrence.audience_role in danger_roles
        for occurrence in fresh
    )
    if addressed or hostile:
        reasons.add(RoutineEscalationReason.SOCIAL_INPUT)
        cues.add(RoutineWakeCue.SOCIAL_INTERACTION)

    novelty = _is_novel_observation(previous, current, known)
    if novelty:
        reasons.add(RoutineEscalationReason.NOVEL_OBSERVATION)
        if previous is not None and (
            _environment_signature(previous) != _environment_signature(current)
        ):
            cues.add(RoutineWakeCue.ENVIRONMENTAL_CHANGE)
        else:
            cues.add(RoutineWakeCue.IMPORTANT_OBSERVATION)

    competition = bool(current.goal_relations)
    goal_change = previous is not None and current.goal_states != previous.goal_states
    focus_change = (
        prior_focus is not None
        and focus_token is not None
        and focus_token != prior_focus
    )
    if competition or goal_change or focus_change or len(foci_ids) > 1:
        reasons.add(RoutineEscalationReason.GOAL_CONFLICT)
        cues.add(RoutineWakeCue.GOAL_TRANSITION)

    if reflection_due:
        reasons.add(RoutineEscalationReason.REFLECTION_DUE)
    if state.consecutive_routine_invocations >= MAX_ROUTINE_REFRESH_STREAK:
        reasons.add(RoutineEscalationReason.REFRESH_DUE)
    veto = need_pressure_veto(observation, key)
    if veto is not None:
        reasons.add(veto)

    return RoutineEscalation(
        tuple(reason for reason in RoutineEscalationReason if reason in reasons),
        tuple(cue for cue in RoutineWakeCue if cue in cues),
    )


def _expected_occurrence_kind(kind: RoutineActionKind) -> str:
    if kind is RoutineActionKind.HARVEST:
        return "resource_harvested"
    if kind is RoutineActionKind.REPAIR:
        return "structure_repaired"
    return kind.value


def _matching_occurrences(
    attempt: RoutineAttempt, observation: Observation
) -> tuple[ObservedOccurrence, ...]:
    expected = _expected_occurrence_kind(attempt.key.kind)
    matches = []
    for occurrence in observation.occurrences:
        if occurrence.provenance.source_tick != attempt.tick:
            continue
        if occurrence.kind != expected:
            continue
        if occurrence.actor_id != attempt.actor_id:
            continue
        if occurrence.audience_role is not ObservationAudienceRole.ACTOR:
            continue
        matches.append(occurrence)
    return tuple(matches)


def classify_attempt_outcome(
    attempt: RoutineAttempt, observation: Observation
) -> RoutineOutcomeKind:
    """Classify the next consecutive observation for one staged attempt."""
    if type(attempt) is not RoutineAttempt:
        raise TypeError("attempt must be RoutineAttempt")
    if type(observation) is not Observation:
        raise TypeError("observation must be Observation")
    body = observation.self_body
    if body is None or body.entity_id != attempt.actor_id:
        return RoutineOutcomeKind.UNKNOWN
    if observation.tick != attempt.tick + 1:
        return RoutineOutcomeKind.UNKNOWN
    rows = _matching_occurrences(attempt, observation)
    if len(rows) != 1:
        return RoutineOutcomeKind.UNKNOWN
    occurrence = rows[0]
    command = attempt.command
    if type(command) is Move:
        if occurrence.destination_id != command.destination_id:
            return RoutineOutcomeKind.UNKNOWN
        if body.location_id != command.destination_id:
            return RoutineOutcomeKind.UNKNOWN
        return RoutineOutcomeKind.SUCCESS
    if type(command) is Harvest:
        if occurrence.other_entity_id != command.resource_id:
            return RoutineOutcomeKind.UNKNOWN
        if occurrence.public_facts.get("recipe_id") != command.recipe_id.value:
            return RoutineOutcomeKind.UNKNOWN
        if occurrence.success is False:
            return RoutineOutcomeKind.MISS
        if occurrence.success is not True:
            return RoutineOutcomeKind.UNKNOWN
        return RoutineOutcomeKind.SUCCESS
    if type(command) is Repair:
        if occurrence.other_entity_id != command.structure_id:
            return RoutineOutcomeKind.UNKNOWN
        if occurrence.public_facts.get("recipe_id") != command.recipe_id.value:
            return RoutineOutcomeKind.UNKNOWN
        if occurrence.success is False:
            return RoutineOutcomeKind.MISS
        if occurrence.success is not True:
            return RoutineOutcomeKind.UNKNOWN
        if attempt.prior_integrity is None:
            return RoutineOutcomeKind.UNKNOWN
        structure = _visible_structure(observation, command.structure_id)
        integrity = getattr(structure, "integrity", None)
        if not isinstance(integrity, (int, float)):
            return RoutineOutcomeKind.UNKNOWN
        if float(integrity) <= attempt.prior_integrity:
            return RoutineOutcomeKind.UNKNOWN
        return RoutineOutcomeKind.SUCCESS
    if type(command) is Eat:
        if occurrence.other_entity_id != command.item_id:
            return RoutineOutcomeKind.UNKNOWN
        if command.item_id in set(body.inventory):
            return RoutineOutcomeKind.UNKNOWN
        return RoutineOutcomeKind.SUCCESS
    if type(command) is Sleep:
        if body.fatigue.value >= attempt.prior_fatigue:
            return RoutineOutcomeKind.UNKNOWN
        return RoutineOutcomeKind.SUCCESS
    return RoutineOutcomeKind.UNKNOWN


def record_attempt_outcome(
    state: RoutineOwnerState,
    attempt: RoutineAttempt,
    outcome: RoutineOutcomeKind,
) -> RoutineOwnerState:
    """Fold one attempt outcome into bounded owner state.

    A routine hit never adds training evidence. Unknown native outcomes leave
    history untouched; unknown routine outcomes retire the key so the owner
    falls back without calling it a verified failure.
    """
    if type(state) is not RoutineOwnerState:
        raise TypeError("state must be RoutineOwnerState")
    if type(attempt) is not RoutineAttempt:
        raise TypeError("attempt must be RoutineAttempt")
    if type(outcome) is not RoutineOutcomeKind:
        raise TypeError("outcome must be RoutineOutcomeKind")
    entry = next((row for row in state.entries if row.key == attempt.key), None)
    if outcome is RoutineOutcomeKind.SUCCESS:
        if attempt.routine:
            updated = _cap_entries(
                [row for row in state.entries if row.key != attempt.key]
                + ([entry] if entry is not None else [])
            )
        else:
            evidence = list(entry.evidence if entry is not None else ())
            if all(row.tick != attempt.tick for row in evidence):
                evidence.append(
                    RoutineEvidence(
                        tick=attempt.tick,
                        context=attempt.context,
                        focus_id=attempt.focus_id,
                        intent=attempt.intent,
                    )
                )
            evidence = evidence[-MAX_ROUTINE_EVIDENCE:]
            updated = _cap_entries(
                [row for row in state.entries if row.key != attempt.key]
                + [RoutineEntry(attempt.key, tuple(evidence))]
            )
    elif outcome is RoutineOutcomeKind.UNKNOWN:
        if attempt.routine:
            updated = _cap_entries(
                [row for row in state.entries if row.key != attempt.key]
            )
        else:
            updated = state.entries
    else:
        updated = _cap_entries([row for row in state.entries if row.key != attempt.key])
    return replace(state, entries=updated, attempt=None)
