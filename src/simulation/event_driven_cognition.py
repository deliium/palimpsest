"""Deterministic screening of public, owner-visible observations."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from agents.models import AgentId, GoalId, GoalStatus
from world import EntityId, Observation
from world.environment import HazardKind, Season, TemperatureBand
from world.observations import ObservationAudienceRole
from world.values import ResourceKind, WeatherCondition

EVENT_DRIVEN_COGNITION_BOUNDS: Final = (
    ("max_idle_ticks", 1024),
    ("urgent_need_threshold", 99),
    ("critical_health_threshold", 99),
)


@dataclass(frozen=True, slots=True)
class EventDrivenCognitionSpec:
    max_idle_ticks: int = 16
    urgent_need_threshold: int = 75
    critical_health_threshold: int = 35

    def __post_init__(self) -> None:
        for name, maximum in EVENT_DRIVEN_COGNITION_BOUNDS:
            value = getattr(self, name)
            if type(value) is not int or not 1 <= value <= maximum:
                raise ValueError(f"{name} must be an integer in [1, {maximum}]")


class WakeReason(StrEnum):
    FIRST_OBSERVATION = "first_observation"
    THREAT = "threat"
    URGENT_DRIVE = "urgent_drive"
    SOCIAL_INTERACTION = "social_interaction"
    IMPORTANT_OBSERVATION = "important_observation"
    GOAL_TRANSITION = "goal_transition"
    ENVIRONMENTAL_CHANGE = "environmental_change"
    SCHEDULED_REFLECTION = "scheduled_reflection"
    MAX_IDLE = "max_idle"
    SELF_UNAVAILABLE = "self_unavailable"


@dataclass(frozen=True, slots=True)
class _BodySignature:
    location: EntityId
    health: float
    stage: str | None
    unwell: bool


@dataclass(frozen=True, slots=True)
class OwnerWakeState:
    last_screened_tick: int
    last_invocation_tick: int
    last_scheduled_reflection_probe_tick: int | None
    body: _BodySignature | None
    goals: tuple[tuple[GoalId, GoalStatus], ...]
    weather: WeatherCondition | None
    season: Season | None
    temperature: TemperatureBand | None
    hazards: frozenset[HazardKind] | None
    resources: frozenset[ResourceKind]

    def has_valid_signature(self) -> bool:
        """Validate retained metadata when accepting a runtime checkpoint."""
        if type(self.goals) is not tuple:
            return False
        goal_ids = []
        for row in self.goals:
            if (
                type(row) is not tuple
                or len(row) != 2
                or type(row[0]) is not GoalId
                or type(row[1]) is not GoalStatus
            ):
                return False
            goal_ids.append(row[0].value)
        if goal_ids != sorted(set(goal_ids)):
            return False
        body = self.body
        if body is not None and (
            type(body) is not _BodySignature
            or type(body.location) is not EntityId
            or type(body.health) not in {int, float}
            or not 0 <= body.health <= 100
            or (body.stage is not None and type(body.stage) is not str)
            or type(body.unwell) is not bool
        ):
            return False
        if any(
            value is not None and type(value) is not expected
            for value, expected in (
                (self.weather, WeatherCondition),
                (self.season, Season),
                (self.temperature, TemperatureBand),
                (self.hazards, frozenset),
            )
        ):
            return False
        return (
            (
                self.hazards is None
                or all(type(kind) is HazardKind for kind in self.hazards)
            )
            and type(self.resources) is frozenset
            and all(type(kind) is ResourceKind for kind in self.resources)
        )


@dataclass(frozen=True, slots=True)
class EventDrivenCognitionCheckpoint:
    """Process-local scheduler state at an exact finalized boundary."""

    boundary_tick: int
    spec: EventDrivenCognitionSpec
    rows: tuple[tuple[AgentId, OwnerWakeState], ...]
    newly_bound: tuple[AgentId, ...]
    schedule_sha256: str | None = None


def plan_owner_wake(
    spec: EventDrivenCognitionSpec,
    observation: Observation,
    goals: tuple[tuple[GoalId, GoalStatus], ...],
    scheduled_reflection_interval: int | None,
    previous: OwnerWakeState | None = None,
) -> tuple[tuple[WakeReason, ...], OwnerWakeState]:
    if scheduled_reflection_interval is not None and (
        type(scheduled_reflection_interval) is not int
        or scheduled_reflection_interval <= 0
    ):
        raise ValueError("scheduled reflection interval must be a positive integer")
    tick = observation.tick
    body = observation.self_body
    own = None
    reasons: set[WakeReason] = set()
    if body is None:
        reasons.add(WakeReason.SELF_UNAVAILABLE)
    else:
        own = _BodySignature(
            body.location_id,
            body.health.value,
            None if body.lifecycle is None else body.lifecycle.stage,
            body.symptom_cue == "unwell",
        )
        if (
            max(body.hunger.value, body.thirst.value, body.fatigue.value)
            >= spec.urgent_need_threshold
            or own.health <= spec.critical_health_threshold
        ):
            reasons.add(WakeReason.URGENT_DRIVE)
    hazards = (
        None
        if observation.hazard_kinds is None
        else frozenset(observation.hazard_kinds)
    )
    resources = frozenset(row.kind for row in observation.resources if row.quantity > 0)
    goals = tuple(sorted(goals, key=lambda row: row[0].value))
    probe = None
    last_invocation = tick
    if previous is None:
        reasons.add(WakeReason.FIRST_OBSERVATION)
    else:
        probe = previous.last_scheduled_reflection_probe_tick
        last_invocation = previous.last_invocation_tick
        if tick - last_invocation >= spec.max_idle_ticks:
            reasons.add(WakeReason.MAX_IDLE)
        if goals != previous.goals:
            reasons.add(WakeReason.GOAL_TRANSITION)
        if hazards is not None and previous.hazards is not None:
            if hazards - previous.hazards:
                reasons.add(WakeReason.THREAT)
        if resources != previous.resources or any(
            current is not None and prior is not None and current != prior
            for current, prior in (
                (observation.weather_condition, previous.weather),
                (observation.season, previous.season),
                (observation.temperature_band, previous.temperature),
                (hazards, previous.hazards),
            )
        ):
            reasons.add(WakeReason.ENVIRONMENTAL_CHANGE)
        prior_body = previous.body
        if own is not None and prior_body is not None:
            if prior_body.health - own.health >= 5:
                reasons.add(WakeReason.THREAT)
            if (
                own.location != prior_body.location
                or (
                    own.stage is not None
                    and prior_body.stage is not None
                    and own.stage != prior_body.stage
                )
                or (own.unwell and not prior_body.unwell)
            ):
                reasons.add(WakeReason.IMPORTANT_OBSERVATION)

    target = ObservationAudienceRole.TARGET
    witness = ObservationAudienceRole.WITNESS
    for occurrence in observation.occurrences:
        if occurrence.provenance.source_tick != tick - 1:
            continue
        kind = occurrence.kind
        role = occurrence.audience_role
        if kind == "attack" and role in (target, witness):
            reasons.add(WakeReason.THREAT)
        if (
            kind in ("give", "help", "feed", "transport")
            and role is target
            and occurrence.success is not False
        ):
            reasons.add(WakeReason.SOCIAL_INTERACTION)
        if (kind == "died" and role in (target, witness)) or (
            kind in ("journey_arrived", "journey_ended")
            and role in (ObservationAudienceRole.ACTOR, target)
        ):
            reasons.add(WakeReason.IMPORTANT_OBSERVATION)
    if any(
        row.provenance.source_tick == tick - 1
        and row.listener_id == observation.observer_id
        and row.speaker_id != observation.observer_id
        for row in observation.communications
    ):
        reasons.add(WakeReason.SOCIAL_INTERACTION)
    if scheduled_reflection_interval is not None and (
        probe is None or tick - probe >= scheduled_reflection_interval
    ):
        reasons.add(WakeReason.SCHEDULED_REFLECTION)
        probe = tick
    return tuple(reason for reason in WakeReason if reason in reasons), OwnerWakeState(
        tick,
        tick if reasons else last_invocation,
        probe,
        own,
        goals,
        observation.weather_condition,
        observation.season,
        observation.temperature_band,
        hazards,
        resources,
    )
