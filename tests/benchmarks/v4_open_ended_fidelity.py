"""Frozen fidelity-treatment matrix for the V4-67 population benchmark."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Final

from agents.cognition.fidelity import CognitiveFidelityLevel
from agents.models import AgentId
from experiments.regional_migration_scenario import regional_migration_scenario
from llm.routing import CognitiveModelTask, ModelRoutingSpec
from simulation.cognitive_lod import CognitiveLodSpec, CognitiveLodTransition
from simulation.event_driven_cognition import EventDrivenCognitionSpec
from simulation.hierarchical_scheduler import HierarchicalSchedulerSpec
from simulation.routine_policy_config import RoutinePolicySpec
from simulation.runner_models import (
    MortalityMode,
    SimulationRunnerConfig,
    V3CapabilityFlags,
    V4CapabilityFlags,
)
from simulation.runner_serialization import (
    decode_runner_config,
    encode_runner_config,
)
from tests.simulation_helpers import (
    alive_body,
    make_location,
    make_resource,
    make_weather,
)
from world.identifiers import EntityId
from world.models import Location
from world.values import ResourceKind

FIDELITY_FIXTURE_ID: Final[str] = "v4-open-ended-fidelity-v1"
FIDELITY_SEED: Final[int] = 23
FIDELITY_TICKS: Final[int] = 256
FIDELITY_FOUNDERS: Final[int] = 128
TREATMENT_IDS: Final[tuple[str, ...]] = (
    "lod-v64",
    "event-driven-v65",
    "routine-v66",
    "scheduler-v67",
    "routing-v68",
)

_LOCATIONS: Final[tuple[str, ...]] = (
    "loc-fid-origin",
    "loc-fid-spring",
    "loc-fid-grain",
    "loc-fid-remote",
)


@dataclass(frozen=True, slots=True)
class FidelityArm:
    """One frozen arm and the exact treatment fields it manipulates."""

    arm_id: str
    family: str
    config: SimulationRunnerConfig
    treatment_ids: tuple[str, ...]
    manipulated_fields: tuple[str, ...]

    def __post_init__(self) -> None:
        if type(self.config) is not SimulationRunnerConfig:
            raise TypeError("config must be SimulationRunnerConfig")
        if not self.arm_id:
            raise ValueError("arm_id must be non-empty")
        if self.family not in {"reviewed_v4", "provider_capable"}:
            raise ValueError("invalid_fidelity_family")


def _locations(founders: int) -> tuple[Location, ...]:
    capacity = founders + 8
    return tuple(
        make_location(
            location_id,
            name=location_id.removeprefix("loc-fid-"),
            adjacent=(() if index == 0 else (_LOCATIONS[index - 1],))
            + (() if index == len(_LOCATIONS) - 1 else (_LOCATIONS[index + 1],)),
            body_capacity=capacity,
            item_capacity=capacity * 2,
        )
        for index, location_id in enumerate(_LOCATIONS)
    )


def _reviewed_base(*, seed: int, founders: int, ticks: int) -> SimulationRunnerConfig:
    definition = regional_migration_scenario(seed=seed, max_ticks=ticks)
    template = next(
        item.runner_config
        for item in definition.conditions
        if item.condition_id == "ay-channel-off"
    )
    agents = []
    bodies = []
    template_agent = template.agents[0]
    for index in range(founders):
        body_id = f"body-fid-{index:04d}"
        location = _LOCATIONS[index % len(_LOCATIONS)]
        bodies.append(alive_body(body_id, location_id=location))
        agent_id = AgentId(f"agent-fid-{index:04d}")
        agents.append(
            replace(
                template_agent,
                agent_id=agent_id,
                entity_id=EntityId(body_id),
                cognition=replace(template_agent.cognition, agent_id=agent_id),
                name=None,
                initial_goals=(),
            )
        )
    resources = tuple(
        make_resource(
            f"res-fid-{kind.value}-{location}",
            name=kind.value,
            kind=kind,
            location_id=location,
            quantity=float(16 * max(1, founders // len(_LOCATIONS))),
            maximum_quantity=float(16 * max(1, founders // len(_LOCATIONS))),
            unit=unit,
        )
        for location in _LOCATIONS
        for kind, unit in (
            (ResourceKind.FOOD, "portions"),
            (ResourceKind.WATER, "litres"),
        )
    )
    config = replace(
        template,
        scenario=replace(
            template.scenario,
            locations=_locations(founders),
            bodies=tuple(bodies),
            resources=resources,
            weather=tuple(make_weather(location) for location in _LOCATIONS),
            items=(),
            artifacts=(),
        ),
        agents=tuple(agents),
        stop_policy=replace(template.stop_policy, max_ticks=ticks),
        mortality_mode=MortalityMode.DISABLED,
        v3_capability_flags=V3CapabilityFlags(),
        v4_capability_flags=V4CapabilityFlags(),
        population_lifecycle=None,
        new_agent_initialization=None,
        generational_run=None,
        regions_migration=None,
        cultural_feature_provenance=None,
    )
    return decode_runner_config(encode_runner_config(config))


def _provider_base(base: SimulationRunnerConfig) -> SimulationRunnerConfig:
    return replace(base, provider=replace(base.provider, model="model-base"))


def _lod(ticks: int) -> CognitiveLodSpec:
    second = min(128, ticks - 1)
    transitions = [CognitiveLodTransition(0, CognitiveFidelityLevel.MEDIUM)]
    if second > 0:
        transitions.append(CognitiveLodTransition(second, CognitiveFidelityLevel.LOW))
    return CognitiveLodSpec(default_schedule=tuple(transitions))


_EVENT: Final[EventDrivenCognitionSpec] = EventDrivenCognitionSpec(
    max_idle_ticks=8, urgent_need_threshold=70, critical_health_threshold=30
)
_ROUTINE: Final[RoutinePolicySpec] = RoutinePolicySpec()
_SCHEDULER: Final[HierarchicalSchedulerSpec] = HierarchicalSchedulerSpec(
    routine_interval_ticks=4,
    reflection_interval_ticks=8,
    analytics_interval_ticks=32,
)
_ROUTING: Final[ModelRoutingSpec] = ModelRoutingSpec(
    models=(
        (CognitiveModelTask.ROUTINE_SOCIAL, "model-fast"),
        (CognitiveModelTask.PLANNING, "model-base"),
    )
)


def build_fidelity_arms(
    *,
    seed: int = FIDELITY_SEED,
    founders: int = FIDELITY_FOUNDERS,
    ticks: int = FIDELITY_TICKS,
) -> tuple[FidelityArm, ...]:
    """Freeze the reviewed and provider-capable arm families."""
    if founders < 1 or ticks < 1:
        raise ValueError("founders and ticks must be positive")
    base = _reviewed_base(seed=seed, founders=founders, ticks=ticks)
    provider = _provider_base(base)
    arms = (
        FidelityArm("reviewed-high", "reviewed_v4", base, (), ()),
        FidelityArm(
            "reviewed-lod",
            "reviewed_v4",
            replace(base, cognitive_lod=_lod(ticks)),
            ("lod-v64",),
            ("cognitive_lod",),
        ),
        FidelityArm(
            "reviewed-event",
            "reviewed_v4",
            replace(base, event_driven_cognition=_EVENT),
            ("event-driven-v65",),
            ("event_driven_cognition",),
        ),
        FidelityArm(
            "reviewed-routine",
            "reviewed_v4",
            replace(base, routine_policy=_ROUTINE),
            ("routine-v66",),
            ("routine_policy",),
        ),
        FidelityArm(
            "reviewed-scheduler",
            "reviewed_v4",
            replace(
                base,
                event_driven_cognition=_EVENT,
                hierarchical_scheduler=_SCHEDULER,
            ),
            ("scheduler-v67",),
            ("event_driven_cognition", "hierarchical_scheduler"),
        ),
        FidelityArm(
            "reviewed-combined",
            "reviewed_v4",
            replace(
                base,
                cognitive_lod=_lod(ticks),
                event_driven_cognition=_EVENT,
                routine_policy=_ROUTINE,
                hierarchical_scheduler=_SCHEDULER,
            ),
            ("lod-v64", "event-driven-v65", "routine-v66", "scheduler-v67"),
            (
                "cognitive_lod",
                "event_driven_cognition",
                "routine_policy",
                "hierarchical_scheduler",
            ),
        ),
        FidelityArm("routing-single", "provider_capable", provider, (), ()),
        FidelityArm(
            "routing",
            "provider_capable",
            replace(provider, model_routing=_ROUTING),
            ("routing-v68",),
            ("model_routing",),
        ),
        FidelityArm(
            "routing-scheduler",
            "provider_capable",
            replace(
                provider,
                model_routing=_ROUTING,
                event_driven_cognition=_EVENT,
                hierarchical_scheduler=_SCHEDULER,
            ),
            ("routing-v68", "event-driven-v65", "scheduler-v67"),
            ("model_routing", "event_driven_cognition", "hierarchical_scheduler"),
        ),
    )
    validate_fidelity_arms(arms)
    return arms


def _base_identity(config: SimulationRunnerConfig) -> tuple[object, ...]:
    return (
        config.seed,
        config.stochastic_identity,
        config.scenario.world_id,
        config.scenario.revision,
        config.scenario.physical_rules,
        config.scenario.locations,
        config.scenario.bodies,
        config.scenario.resources,
        config.scenario.weather,
        config.agents,
        config.stop_policy,
        config.mortality_mode,
        config.capability_flags,
        config.v3_capability_flags,
        config.v4_capability_flags,
        config.provider,
    )


_EXPECTED_WIRE: Final[dict[str, str]] = {
    "reviewed-high": "runner-config-v4",
    "reviewed-lod": "runner-config-v64",
    "reviewed-event": "runner-config-v65",
    "reviewed-routine": "runner-config-v66",
    "reviewed-scheduler": "runner-config-v67",
    "reviewed-combined": "runner-config-v67",
    "routing-single": "runner-config-v4",
    "routing": "runner-config-v68",
    "routing-scheduler": "runner-config-v68",
}


def validate_fidelity_arms(arms: tuple[FidelityArm, ...]) -> None:
    """Fail closed unless every arm is an exact, meaningful treatment."""
    if not arms:
        raise ValueError("empty_fidelity_arms")
    for family in ("reviewed_v4", "provider_capable"):
        group = [arm for arm in arms if arm.family == family]
        if not group:
            raise ValueError(f"missing_fidelity_family:{family}")
        first = _base_identity(group[0].config)
        for arm in group[1:]:
            if _base_identity(arm.config) != first:
                raise ValueError(f"fidelity_families_not_comparable:{arm.arm_id}")
    for arm in arms:
        if arm.config.wire_schema_version != _EXPECTED_WIRE[arm.arm_id]:
            raise ValueError(f"unexpected_wire_schema:{arm.arm_id}")
        if arm.config.v4_capability_flags != V4CapabilityFlags():
            raise ValueError(f"fidelity_arm_enables_v4_flag:{arm.arm_id}")
        if arm.config.v3_capability_flags != V3CapabilityFlags():
            raise ValueError(f"fidelity_arm_enables_v3_flag:{arm.arm_id}")
        if arm.family == "reviewed_v4" and arm.config.provider.model is not None:
            raise ValueError(f"reviewed_arm_has_provider:{arm.arm_id}")
        if arm.family == "provider_capable" and arm.config.provider.model is None:
            raise ValueError(f"provider_arm_missing_model:{arm.arm_id}")
        if "event_driven_cognition" in arm.manipulated_fields:
            if arm.config.event_driven_cognition is None:
                raise ValueError(f"missing_event_driven:{arm.arm_id}")
        if "hierarchical_scheduler" in arm.manipulated_fields:
            if arm.config.hierarchical_scheduler is None:
                raise ValueError(f"missing_scheduler:{arm.arm_id}")
            if arm.config.event_driven_cognition is None:
                raise ValueError(f"scheduler_without_event_driven:{arm.arm_id}")
        if "cognitive_lod" in arm.manipulated_fields:
            if arm.config.cognitive_lod is None:
                raise ValueError(f"missing_lod:{arm.arm_id}")
        if "routine_policy" in arm.manipulated_fields:
            if arm.config.routine_policy is None:
                raise ValueError(f"missing_routine:{arm.arm_id}")
        if "model_routing" in arm.manipulated_fields:
            if arm.config.model_routing is None:
                raise ValueError(f"missing_routing:{arm.arm_id}")
        if decode_runner_config(encode_runner_config(arm.config)) != arm.config:
            raise ValueError(f"fidelity_round_trip_failed:{arm.arm_id}")


__all__ = [
    "FIDELITY_FIXTURE_ID",
    "FIDELITY_FOUNDERS",
    "FIDELITY_SEED",
    "FIDELITY_TICKS",
    "TREATMENT_IDS",
    "FidelityArm",
    "build_fidelity_arms",
    "validate_fidelity_arms",
]
