"""Ecology, disruption, and continuity cases for the V4-67 benchmark."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Final

from experiments.open_ended_benchmark_case_facts import (
    CaseFactError,
    fact_bool,
    fact_sequence,
    receipt,
    unavailable,
)
from experiments.open_ended_benchmark_evidence import OpenEndedObservation
from experiments.open_ended_benchmark_models import (
    OpenEndedAssignment,
    OpenEndedCaseSpec,
    OpenEndedCheckReceipt,
    OpenEndedExecutionPolicy,
    OpenEndedSourceKind,
)
from experiments.open_ended_benchmark_suite import get_case
from simulation.runner_models import SimulationRunnerConfig

if TYPE_CHECKING:
    from experiments.open_ended_benchmark_execution import CaseDriver
    from simulation.disasters_config import DisastersSpec
    from simulation.ecological_resources_config import EcologicalResourcesSpec
    from simulation.runner_models import AgentRunnerSpec, WorldScenarioSpec
    from world.disasters import DisasterEffect, DisasterTarget
    from world.models import AgentBody, Location, Resource, Weather

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.open_ended_benchmark_environment"
)

Extractor = Callable[[OpenEndedObservation], OpenEndedCheckReceipt]


def _guard(check_id: str, extractor: Extractor) -> Extractor:
    def wrapped(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
        try:
            return extractor(observation)
        except CaseFactError:
            return unavailable(check_id, observation)

    return wrapped


def _renewal_trace(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    traces = fact_sequence(observation, "environment.stock_traces")
    stock_ids = fact_sequence(observation, "environment.stock_ids")
    passed = bool(traces) and bool(stock_ids)
    return receipt(
        "renewal-overdraw-stock-trace",
        observation,
        passed=passed,
        reason_code="exact_stock_trace" if passed else "stock_trace_missing",
        source_kind=OpenEndedSourceKind.REPLAY,
        reference_id="ecology-replay",
        count=len(traces),
        denominator=max(1, len(traces)),
    )


def _renewal_recovery(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    recovery = fact_sequence(observation, "environment.recovery_windows")
    degradation = fact_sequence(observation, "environment.degradation_windows")
    passed = bool(recovery) or bool(degradation)
    return receipt(
        "renewal-overdraw-recovery",
        observation,
        passed=passed,
        reason_code="recovery_or_degradation_measured" if passed else "window_missing",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="ecology-history",
    )


def _renewal_belief_no_effect(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    changed = fact_bool(observation, "environment.belief_changed_stock")
    return receipt(
        "renewal-overdraw-belief-no-effect",
        observation,
        passed=not changed,
        reason_code="belief_not_physics" if not changed else "belief_changed_stock",
    )


def _commons_pressure(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    pressure = fact_sequence(observation, "environment.pressure_windows")
    passed = bool(pressure)
    return receipt(
        "commons-response-pressure",
        observation,
        passed=passed,
        reason_code="native_pressure_verified" if passed else "pressure_missing",
        source_kind=OpenEndedSourceKind.REPLAY,
        reference_id="commons-stock",
    )


def _commons_declarations(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    declarations = fact_sequence(observation, "environment.governance_declarations")
    uptake = fact_sequence(observation, "environment.governance_uptake")
    passed = bool(declarations) and bool(uptake)
    return receipt(
        "commons-response-declarations",
        observation,
        passed=passed,
        reason_code="attempt_and_uptake_separate" if passed else "uptake_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="commons-governance",
    )


def _commons_no_forced_rest(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    forced = fact_bool(observation, "environment.rules_forced_rest")
    return receipt(
        "commons-response-no-forced-rest",
        observation,
        passed=not forced,
        reason_code="rules_do_not_force_rest" if not forced else "rules_forced_rest",
    )


def _disaster_loss(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    loss = fact_sequence(observation, "environment.physical_loss")
    passed = bool(loss)
    return receipt(
        "disaster-infrastructure-loss",
        observation,
        passed=passed,
        reason_code="physical_loss_replayed" if passed else "loss_missing",
        source_kind=OpenEndedSourceKind.REPLAY,
        reference_id="disaster-replay",
    )


def _disaster_route_change(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    change = fact_sequence(observation, "environment.route_service_change")
    passed = bool(change)
    return receipt(
        "disaster-infrastructure-route-change",
        observation,
        passed=passed,
        reason_code="route_change_observed" if passed else "route_change_missing",
    )


def _disaster_no_analytical(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    substituted = fact_bool(observation, "environment.analytical_flag_substituted")
    return receipt(
        "disaster-infrastructure-no-analytical-flag",
        observation,
        passed=not substituted,
        reason_code="physical_loss_only"
        if not substituted
        else "analytical_flag_substituted",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="resilience-report",
    )


def _knowledge_object_loss(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    objects = fact_sequence(observation, "environment.lost_objects")
    passed = bool(objects)
    return receipt(
        "shock-knowledge-loss-object",
        observation,
        passed=passed,
        reason_code="object_loss_replayed" if passed else "object_loss_missing",
        source_kind=OpenEndedSourceKind.REPLAY,
        reference_id="causal-boundary",
    )


def _knowledge_availability(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    availability = fact_sequence(observation, "environment.knowledge_availability")
    passed = bool(availability)
    return receipt(
        "shock-knowledge-loss-knowledge",
        observation,
        passed=passed,
        reason_code="knowledge_measured_separately" if passed else "knowledge_missing",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="knowledge-genealogy",
    )


def _knowledge_coverage(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    complete = fact_bool(observation, "environment.coverage_complete")
    passed = not complete
    return receipt(
        "shock-knowledge-loss-coverage",
        observation,
        passed=passed,
        reason_code="explicit_coverage_gap" if passed else "coverage_overclaimed",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="coverage",
    )


def _fragmentation_panels(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    panels = fact_sequence(observation, "environment.resilience_panels")
    passed = bool(panels)
    return receipt(
        "fragmentation-recovery-panels",
        observation,
        passed=passed,
        reason_code="panels_emitted" if passed else "panels_missing",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="societal-resilience",
    )


def _fragmentation_successor(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    successor = fact_sequence(observation, "environment.successor_evidence")
    continuity = fact_sequence(observation, "environment.continuity_evidence")
    passed = bool(successor) or bool(continuity)
    return receipt(
        "fragmentation-recovery-successor",
        observation,
        passed=passed,
        reason_code="successor_or_continuity_evidence"
        if passed
        else "no_compatible_history",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="collapse-recovery",
    )


def _fragmentation_no_magic(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    transition = fact_bool(observation, "environment.collapse_state_transition")
    return receipt(
        "fragmentation-recovery-no-magic-collapse",
        observation,
        passed=not transition,
        reason_code="collapse_is_analytical"
        if not transition
        else "collapse_state_transition",
    )


_EXTRACTORS: Final[dict[str, Extractor]] = {
    "renewal-overdraw-stock-trace": _guard(
        "renewal-overdraw-stock-trace", _renewal_trace
    ),
    "renewal-overdraw-recovery": _guard("renewal-overdraw-recovery", _renewal_recovery),
    "renewal-overdraw-belief-no-effect": _guard(
        "renewal-overdraw-belief-no-effect", _renewal_belief_no_effect
    ),
    "commons-response-pressure": _guard("commons-response-pressure", _commons_pressure),
    "commons-response-declarations": _guard(
        "commons-response-declarations", _commons_declarations
    ),
    "commons-response-no-forced-rest": _guard(
        "commons-response-no-forced-rest", _commons_no_forced_rest
    ),
    "disaster-infrastructure-loss": _guard(
        "disaster-infrastructure-loss", _disaster_loss
    ),
    "disaster-infrastructure-route-change": _guard(
        "disaster-infrastructure-route-change", _disaster_route_change
    ),
    "disaster-infrastructure-no-analytical-flag": _guard(
        "disaster-infrastructure-no-analytical-flag", _disaster_no_analytical
    ),
    "shock-knowledge-loss-object": _guard(
        "shock-knowledge-loss-object", _knowledge_object_loss
    ),
    "shock-knowledge-loss-knowledge": _guard(
        "shock-knowledge-loss-knowledge", _knowledge_availability
    ),
    "shock-knowledge-loss-coverage": _guard(
        "shock-knowledge-loss-coverage", _knowledge_coverage
    ),
    "fragmentation-recovery-panels": _guard(
        "fragmentation-recovery-panels", _fragmentation_panels
    ),
    "fragmentation-recovery-successor": _guard(
        "fragmentation-recovery-successor", _fragmentation_successor
    ),
    "fragmentation-recovery-no-magic-collapse": _guard(
        "fragmentation-recovery-no-magic-collapse", _fragmentation_no_magic
    ),
}


def cases() -> tuple[OpenEndedCaseSpec, ...]:
    return tuple(
        get_case(case_id)
        for case_id in (
            "renewal-overdraw",
            "commons-response",
            "disaster-infrastructure",
            "shock-knowledge-loss",
            "fragmentation-recovery",
        )
    )


def extractors() -> Mapping[str, Extractor]:
    return dict(_EXTRACTORS)


def fixture_builders() -> Mapping[str, str]:
    return {
        variant.fixture_id: variant.config_builder_id
        for case in cases()
        for variant in case.variants
    }


# ---------------------------------------------------------------------------
# Case-specific native fixtures
# ---------------------------------------------------------------------------

_OWNED_CASE_IDS: Final[tuple[str, ...]] = (
    "renewal-overdraw",
    "commons-response",
    "disaster-infrastructure",
    "shock-knowledge-loss",
    "fragmentation-recovery",
)

_RENEWAL_LOCATION: Final[str] = "loc-renew"
_RENEWAL_STOCK: Final[str] = "res-renew-water"
_RENEWAL_FOOD: Final[str] = "res-renew-food"
_RENEWAL_AGENTS: Final[tuple[str, ...]] = ("agent-renew-1", "agent-renew-2")

_COMMONS_STOCK: Final[str] = "res-water"
_COMMONS_AGENTS: Final[tuple[str, ...]] = (
    "agent-1",
    "agent-2",
    "agent-3",
    "agent-4",
)
_COMMONS_BODIES: Final[tuple[str, ...]] = ("body-a", "body-b", "body-c", "body-d")

_DISASTER_LOCATIONS: Final[tuple[str, str]] = ("loc-env-a", "loc-env-b")
_DISASTER_AGENT: Final[str] = "agent-disaster-1"
_DISASTER_BODY: Final[str] = "body-disaster-1"
_DISASTER_STOCK: Final[str] = "res-disaster-water"
_DISASTER_STONES: Final[tuple[str, ...]] = (
    "item-disaster-stone-1",
    "item-disaster-stone-2",
    "item-disaster-stone-3",
)

_FRAGMENTATION_LOCATIONS: Final[tuple[str, str]] = ("loc-frag-a", "loc-frag-b")
_FRAGMENTATION_STOCKS: Final[tuple[str, str]] = (
    "res-frag-water-a",
    "res-frag-water-b",
)
_FRAGMENTATION_BODIES: Final[tuple[tuple[str, str], ...]] = (
    ("body-frag-a1", _FRAGMENTATION_LOCATIONS[0]),
    ("body-frag-a2", _FRAGMENTATION_LOCATIONS[0]),
    ("body-frag-b1", _FRAGMENTATION_LOCATIONS[1]),
    ("body-frag-b2", _FRAGMENTATION_LOCATIONS[1]),
)


def _shock_tick(horizon: int, preferred: int) -> int:
    """Keep a scheduled shock strictly inside the configured horizon."""
    if horizon <= 1:
        return 0
    return max(0, min(preferred, horizon - 1))


def _location(
    entity_id: str, *, adjacent: Sequence[str] = (), capacity: int = 8
) -> Location:
    from world.identifiers import EntityId
    from world.models import Location
    from world.values import (
        BodyCapacity,
        ItemCapacity,
        TemperatureCelsius,
        UnitInterval,
    )

    return Location(
        entity_id=EntityId(entity_id),
        name=entity_id,
        adjacent=tuple(EntityId(item) for item in adjacent),
        body_capacity=BodyCapacity(capacity),
        item_capacity=ItemCapacity(capacity * 2),
        base_temperature=TemperatureCelsius(20.0),
        shelter_factor=UnitInterval(0.0),
        visibility_factor=UnitInterval(1.0),
    )


def _body(
    entity_id: str,
    *,
    location_id: str,
    inventory: Sequence[str] = (),
    thirst: float = 20.0,
) -> AgentBody:
    from world.identifiers import EntityId
    from world.models import AgentBody, LifeStatus
    from world.values import (
        CarryCapacity,
        Fatigue,
        Health,
        Hunger,
        TemperatureCelsius,
        Thirst,
    )

    return AgentBody(
        entity_id=EntityId(entity_id),
        location_id=EntityId(location_id),
        health=Health(100),
        hunger=Hunger(0),
        thirst=Thirst(thirst),
        fatigue=Fatigue(0),
        temperature=TemperatureCelsius(36.5),
        inventory=tuple(EntityId(item) for item in inventory),
        life_status=LifeStatus.ALIVE,
        carry_capacity=CarryCapacity(16),
    )


def _resource(
    entity_id: str,
    *,
    location_id: str,
    kind: str,
    quantity: float,
    maximum_quantity: float,
    regeneration_per_tick: float,
    unit: str,
) -> Resource:
    from world.identifiers import EntityId
    from world.models import Resource
    from world.values import ResourceKind

    return Resource(
        entity_id=EntityId(entity_id),
        name=entity_id,
        kind=ResourceKind(kind),
        location_id=EntityId(location_id),
        quantity=quantity,
        maximum_quantity=maximum_quantity,
        regeneration_per_tick=regeneration_per_tick,
        unit=unit,
    )


def _weather(location_id: str) -> Weather:
    from world.identifiers import EntityId
    from world.models import Weather
    from world.values import WeatherCondition

    return Weather(
        location_id=EntityId(location_id), condition=WeatherCondition.CLEAR
    )


def _agent_specs(
    bodies: Sequence[AgentBody],
    *,
    prefix: str,
    artifact_mode: bool = False,
) -> tuple[AgentRunnerSpec, ...]:
    from agents.models import AgentId
    from simulation.runner_models import (
        AgentCognitionSpec,
        AgentRunnerSpec,
        ArtifactInterpretationMode,
    )

    agents: list[AgentRunnerSpec] = []
    for index, body in enumerate(bodies, start=1):
        agent_id = AgentId(f"{prefix}-{index}")
        cognition = AgentCognitionSpec(
            agent_id=agent_id,
            artifact_interpretation_mode=(
                ArtifactInterpretationMode.DETERMINISTIC
                if artifact_mode
                else ArtifactInterpretationMode.DISABLED
            ),
        )
        agents.append(
            AgentRunnerSpec(
                agent_id=agent_id,
                entity_id=body.entity_id,
                cognition=cognition,
            )
        )
    return tuple(agents)


def _with_production_catalog(
    agents: Sequence[AgentRunnerSpec],
) -> tuple[AgentRunnerSpec, ...]:
    from dataclasses import replace as dc_replace

    from world.production import example_production_catalog
    from world.supply_chain import supply_chain_production_catalog

    catalog = supply_chain_production_catalog(example_production_catalog())
    return tuple(
        dc_replace(
            agent,
            cognition=dc_replace(
                agent.cognition,
                production_catalog=catalog,
            ),
        )
        for agent in agents
    )


def _base_runner_config(
    *,
    seed: int,
    identity: str,
    scenario: WorldScenarioSpec,
    agents: Sequence[AgentRunnerSpec],
    horizon: int,
) -> SimulationRunnerConfig:
    from simulation.models import StochasticIdentity
    from simulation.runner_models import MortalityMode, RunnerStopPolicy

    return SimulationRunnerConfig(
        seed=seed,
        stochastic_identity=StochasticIdentity(identity),
        scenario=scenario,
        agents=tuple(agents),
        stop_policy=RunnerStopPolicy(
            max_ticks=horizon, stop_on_all_agents_terminal=False
        ),
        mortality_mode=MortalityMode.DISABLED,
    )


def _ecology_spec(stock_ids: Sequence[str]) -> EcologicalResourcesSpec:
    from simulation.ecological_resources_config import (
        ECOLOGICAL_RESOURCES_POLICY_ID,
        EcologicalResourceNodeSpec,
        EcologicalResourcesSpec,
    )
    from world.identifiers import EntityId

    nodes = tuple(
        sorted(
            (
                EcologicalResourceNodeSpec(
                    resource_id=EntityId(stock_id),
                    minimum_capacity_tenths=5,
                    withdrawal_allowance_tenths=0,
                    recovery_tenths_per_idle_tick=1,
                )
                for stock_id in stock_ids
            ),
            key=lambda node: node.resource_id.value,
        )
    )
    return EcologicalResourcesSpec(
        policy_id=ECOLOGICAL_RESOURCES_POLICY_ID, nodes=nodes
    )


def _disasters_spec(
    *,
    rule_id: str,
    kind: str,
    target: DisasterTarget,
    effect: DisasterEffect,
    shock_tick: int,
) -> DisastersSpec:
    from simulation.disasters_config import DISASTERS_POLICY_ID, DisastersSpec
    from world.disasters import (
        DisasterKind,
        DisasterRule,
        DisasterScheduleEntry,
    )

    return DisastersSpec(
        policy_id=DISASTERS_POLICY_ID,
        rules=(
            DisasterRule(
                rule_id=rule_id,
                kind=DisasterKind(kind),
                chance_ppm=0,
                target=target,
                effect=effect,
            ),
        ),
        schedule=(DisasterScheduleEntry(tick=shock_tick, rule_id=rule_id),),
    )


def _renewal_config(*, seed: int, horizon_ticks: int) -> SimulationRunnerConfig:
    from simulation.overexploitation_config import (
        OVEREXPLOITATION_POLICY_ID,
        OverexploitationSpec,
    )
    from simulation.runner_models import (
        RUNNER_SCHEMA_VERSION_V61,
        V4CapabilityFlags,
        WorldScenarioSpec,
    )
    from world.environment import example_environmental_dynamics
    from world.identifiers import WorldId, WorldRevision
    from world.models import default_physical_rules

    bodies = tuple(
        _body(body_id, location_id=_RENEWAL_LOCATION)
        for body_id in ("body-renew-1", "body-renew-2")
    )
    scenario = WorldScenarioSpec(
        world_id=WorldId("world-open-ended-renewal"),
        revision=WorldRevision(0),
        physical_rules=default_physical_rules(),
        locations=(_location(_RENEWAL_LOCATION),),
        bodies=bodies,
        weather=(_weather(_RENEWAL_LOCATION),),
        resources=(
            _resource(
                _RENEWAL_STOCK,
                location_id=_RENEWAL_LOCATION,
                kind="water",
                quantity=4.0,
                maximum_quantity=4.0,
                regeneration_per_tick=1.0,
                unit="litres",
            ),
            _resource(
                _RENEWAL_FOOD,
                location_id=_RENEWAL_LOCATION,
                kind="food",
                quantity=16.0,
                maximum_quantity=16.0,
                regeneration_per_tick=1.0,
                unit="portions",
            ),
        ),
    )
    config = _base_runner_config(
        seed=seed,
        identity="open-ended-environment-renewal-v1",
        scenario=scenario,
        agents=_agent_specs(bodies, prefix="agent-renew"),
        horizon=horizon_ticks,
    )
    return replace(
        config,
        schema_version=RUNNER_SCHEMA_VERSION_V61,
        agents=_with_production_catalog(config.agents),
        environmental_dynamics=example_environmental_dynamics(),
        ecological_resources=_ecology_spec((_RENEWAL_STOCK,)),
        overexploitation=OverexploitationSpec(
            policy_id=OVEREXPLOITATION_POLICY_ID
        ),
        v4_capability_flags=V4CapabilityFlags(
            supply_chains=True, ecological_feedback=True
        ),
    )


def _commons_config(*, seed: int, horizon_ticks: int) -> SimulationRunnerConfig:
    from experiments.commons_governance_scenario import (
        commons_governance_scenario,
    )

    base = _renewal_config(seed=seed, horizon_ticks=horizon_ticks)
    definition = commons_governance_scenario(base, max_ticks=horizon_ticks)
    config = next(
        item.runner_config
        for item in definition.conditions
        if item.condition_id == "shared-pool-on"
    )
    return replace(
        config,
        stop_policy=replace(
            config.stop_policy,
            max_ticks=horizon_ticks,
            stop_on_all_agents_terminal=False,
        ),
    )


def _disaster_config(*, seed: int, horizon_ticks: int) -> SimulationRunnerConfig:
    from simulation.runner_models import (
        RUNNER_SCHEMA_VERSION_V63,
        V4CapabilityFlags,
        WorldScenarioSpec,
        example_collective_projects_spec,
    )
    from world.disasters import (
        DisasterInfrastructureEffect,
        DisasterInfrastructureTarget,
        DisasterKind,
    )
    from world.environment import example_environmental_dynamics
    from world.identifiers import EntityId, WorldId, WorldRevision
    from world.infrastructure import InfrastructureKind
    from world.models import Item, default_physical_rules
    from world.values import ItemKind, ItemLoad

    body = _body(
        _DISASTER_BODY,
        location_id=_DISASTER_LOCATIONS[0],
        inventory=_DISASTER_STONES,
    )
    stones = tuple(
        Item(
            EntityId(item_id),
            "stone",
            ItemKind.MATERIAL,
            ItemLoad(1),
            holder_id=EntityId(_DISASTER_BODY),
        )
        for item_id in _DISASTER_STONES
    )
    scenario = WorldScenarioSpec(
        world_id=WorldId("world-open-ended-disaster"),
        revision=WorldRevision(0),
        physical_rules=default_physical_rules(),
        locations=(
            _location(
                _DISASTER_LOCATIONS[0], adjacent=(_DISASTER_LOCATIONS[1],)
            ),
            _location(
                _DISASTER_LOCATIONS[1], adjacent=(_DISASTER_LOCATIONS[0],)
            ),
        ),
        bodies=(body,),
        weather=(
            _weather(_DISASTER_LOCATIONS[0]),
            _weather(_DISASTER_LOCATIONS[1]),
        ),
        items=stones,
        resources=(
            _resource(
                _DISASTER_STOCK,
                location_id=_DISASTER_LOCATIONS[0],
                kind="water",
                quantity=8.0,
                maximum_quantity=8.0,
                regeneration_per_tick=1.0,
                unit="litres",
            ),
        ),
    )
    config = _base_runner_config(
        seed=seed,
        identity="open-ended-environment-disaster-v1",
        scenario=scenario,
        agents=_agent_specs((body,), prefix="agent-disaster"),
        horizon=horizon_ticks,
    )
    shock_tick = _shock_tick(horizon_ticks, 30)
    return replace(
        config,
        schema_version=RUNNER_SCHEMA_VERSION_V63,
        agents=_with_production_catalog(config.agents),
        environmental_dynamics=example_environmental_dynamics(),
        ecological_resources=_ecology_spec((_DISASTER_STOCK,)),
        collective_projects=example_collective_projects_spec(),
        disasters=_disasters_spec(
            rule_id="env-infra-a",
            kind=DisasterKind.INFRASTRUCTURE_DESTRUCTION.value,
            target=DisasterInfrastructureTarget(
                location_id=EntityId(_DISASTER_LOCATIONS[0]),
                endpoint_location_id=EntityId(_DISASTER_LOCATIONS[1]),
                infrastructure_kind=InfrastructureKind.ROAD,
            ),
            effect=DisasterInfrastructureEffect(),
            shock_tick=shock_tick,
        ),
        v4_capability_flags=V4CapabilityFlags(
            supply_chains=True,
            ecological_feedback=True,
            infrastructure_networks=True,
            disasters=True,
        ),
    )


def _fragmentation_config(
    *, seed: int, horizon_ticks: int
) -> SimulationRunnerConfig:
    from simulation.runner_models import (
        RUNNER_SCHEMA_VERSION_V63,
        V4CapabilityFlags,
        WorldScenarioSpec,
    )
    from world.disasters import (
        DisasterKind,
        DisasterLossEffect,
        DisasterResourceTarget,
    )
    from world.environment import example_environmental_dynamics
    from world.identifiers import EntityId, WorldId, WorldRevision
    from world.models import default_physical_rules

    bodies = tuple(
        _body(body_id, location_id=location_id)
        for body_id, location_id in _FRAGMENTATION_BODIES
    )
    scenario = WorldScenarioSpec(
        world_id=WorldId("world-open-ended-fragmentation"),
        revision=WorldRevision(0),
        physical_rules=default_physical_rules(),
        locations=(
            _location(
                _FRAGMENTATION_LOCATIONS[0],
                adjacent=(_FRAGMENTATION_LOCATIONS[1],),
            ),
            _location(
                _FRAGMENTATION_LOCATIONS[1],
                adjacent=(_FRAGMENTATION_LOCATIONS[0],),
            ),
        ),
        bodies=bodies,
        weather=(
            _weather(_FRAGMENTATION_LOCATIONS[0]),
            _weather(_FRAGMENTATION_LOCATIONS[1]),
        ),
        resources=tuple(
            _resource(
                stock_id,
                location_id=location_id,
                kind="water",
                quantity=4.0,
                maximum_quantity=4.0,
                regeneration_per_tick=1.0,
                unit="litres",
            )
            for stock_id, location_id in zip(
                _FRAGMENTATION_STOCKS,
                _FRAGMENTATION_LOCATIONS,
                strict=True,
            )
        ),
    )
    config = _base_runner_config(
        seed=seed,
        identity="open-ended-environment-fragmentation-v1",
        scenario=scenario,
        agents=_agent_specs(bodies, prefix="agent-frag"),
        horizon=horizon_ticks,
    )
    shock_tick = _shock_tick(horizon_ticks, 8)
    return replace(
        config,
        schema_version=RUNNER_SCHEMA_VERSION_V63,
        agents=_with_production_catalog(config.agents),
        environmental_dynamics=example_environmental_dynamics(),
        ecological_resources=_ecology_spec(_FRAGMENTATION_STOCKS),
        disasters=_disasters_spec(
            rule_id="env-drought-a",
            kind=DisasterKind.DROUGHT.value,
            target=DisasterResourceTarget(
                resource_id=EntityId(_FRAGMENTATION_STOCKS[0])
            ),
            effect=DisasterLossEffect(loss_tenths=15),
            shock_tick=shock_tick,
        ),
        v4_capability_flags=V4CapabilityFlags(
            supply_chains=True,
            ecological_feedback=True,
            disasters=True,
        ),
    )


def _knowledge_config(*, seed: int, horizon_ticks: int) -> SimulationRunnerConfig:
    from dataclasses import replace as dc_replace

    from experiments.generational_comparison_base import (
        generational_comparison_base,
    )
    from simulation.runner_models import (
        ArtifactInterpretationMode,
        example_durable_records_spec,
        example_knowledge_genealogy_spec,
        example_knowledge_repositories_spec,
    )

    config = generational_comparison_base(
        seed=seed, max_ticks=max(8, horizon_ticks)
    )
    agents = tuple(
        dc_replace(
            agent,
            cognition=dc_replace(
                agent.cognition,
                artifact_interpretation_mode=(
                    ArtifactInterpretationMode.DETERMINISTIC
                ),
            ),
        )
        for agent in config.agents
    )
    genealogy = example_knowledge_genealogy_spec(independent_discovery=True)
    genealogy = replace(
        genealogy,
        uptake_compose=replace(genealogy.uptake_compose, written_record=True),
    )
    return replace(
        config,
        agents=agents,
        stop_policy=replace(
            config.stop_policy,
            max_ticks=horizon_ticks,
            stop_on_all_agents_terminal=False,
        ),
        durable_records=example_durable_records_spec(),
        knowledge_repositories=example_knowledge_repositories_spec(),
        knowledge_genealogy=genealogy,
    )


# ---------------------------------------------------------------------------
# Controlled opportunity drivers and read-only fact providers
# ---------------------------------------------------------------------------


def _new_events(runner: object, seen: set[str]) -> tuple[object, ...]:
    engine = getattr(runner, "engine", None)
    export = getattr(engine, "export_events", None)
    if not callable(export):
        return ()
    fresh: list[object] = []
    for event in export().events:
        event_id = getattr(getattr(event, "event_id", None), "value", None)
        if event_id is None:
            continue
        key = str(event_id)
        if key in seen:
            continue
        seen.add(key)
        fresh.append(event)
    return tuple(fresh)


def _event_tick(event: object) -> int:
    value = getattr(event, "tick", None)
    value = getattr(value, "value", value)
    return value if isinstance(value, int) else 0


@dataclass(slots=True)
class RenewalOverdrawDriver:
    """Author matched light/heavy withdrawals and report native stock traces."""

    pressure_ticks: int = 8
    _seen_events: set[str] = field(default_factory=set)
    _stock_ids: set[str] = field(default_factory=set)
    _stock_traces: list[str] = field(default_factory=list)
    _degradation_windows: list[str] = field(default_factory=list)
    _recovery_windows: list[str] = field(default_factory=list)
    _facts: dict[str, object] = field(default_factory=dict)

    def configure(self, runner: object) -> None:
        del runner

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> object | None:
        del proposed_command
        from world.actions import Drink, Wait
        from world.identifiers import EntityId

        name = str(getattr(agent_id, "value", agent_id))
        if name not in _RENEWAL_AGENTS:
            return None
        if tick < self.pressure_ticks:
            return Drink(source_id=EntityId(_RENEWAL_STOCK))
        return Wait()

    def _refresh(self, runner: object) -> None:
        from world.events import (
            EcologicalResourceChanged,
            ResourceNodeDepleted,
            ResourceNodeRecovered,
            ResourcePressureRecorded,
        )

        for event in _new_events(runner, self._seen_events):
            details = getattr(event, "details", None)
            tick = _event_tick(event)
            if type(details) is ResourcePressureRecorded:
                stock_id = details.resource_id.value
                self._stock_ids.add(stock_id)
                self._stock_traces.append(
                    f"{stock_id}:t{tick}:start={details.start_tenths}:"
                    f"post={details.post_action_tenths}:"
                    f"damage={details.before_damage_tenths}->"
                    f"{details.after_damage_tenths}:"
                    f"regen={details.regenerated_tenths}"
                )
                if details.after_damage_tenths > details.before_damage_tenths:
                    self._degradation_windows.append(
                        f"{stock_id}:degradation:t{tick}"
                    )
                elif details.after_damage_tenths < details.before_damage_tenths:
                    self._recovery_windows.append(
                        f"{stock_id}:recovery:t{tick}"
                    )
            elif type(details) is EcologicalResourceChanged:
                stock_id = details.resource_id.value
                self._stock_ids.add(stock_id)
                if details.after_damage_tenths < details.before_damage_tenths:
                    self._recovery_windows.append(
                        f"{stock_id}:damage_recovery:t{tick}"
                    )
                elif details.after_damage_tenths > details.before_damage_tenths:
                    self._degradation_windows.append(
                        f"{stock_id}:damage_gain:t{tick}"
                    )
            elif type(details) is ResourceNodeDepleted:
                stock_id = details.resource_id.value
                self._stock_ids.add(stock_id)
                self._degradation_windows.append(f"{stock_id}:depleted:t{tick}")
            elif type(details) is ResourceNodeRecovered:
                stock_id = details.resource_id.value
                self._stock_ids.add(stock_id)
                self._recovery_windows.append(f"{stock_id}:node_recovered:t{tick}")

        self._facts = {}
        if self._stock_ids and self._stock_traces:
            self._facts["environment.stock_ids"] = tuple(
                sorted(self._stock_ids)
            )
            self._facts["environment.stock_traces"] = tuple(self._stock_traces)
            # This driver authors only physical withdrawals, never a belief.
            self._facts["environment.belief_changed_stock"] = False
        if self._degradation_windows or self._recovery_windows:
            self._facts["environment.degradation_windows"] = tuple(
                self._degradation_windows
            )
            self._facts["environment.recovery_windows"] = tuple(
                self._recovery_windows
            )

    def facts(self, runner: object, receipt: object) -> Mapping[str, object]:
        del receipt
        self._refresh(runner)
        return dict(self._facts)

    def final_facts(self, result: object) -> Mapping[str, object]:
        del result
        return dict(self._facts)


@dataclass(slots=True)
class CommonsResponseDriver:
    """Deliver a voluntary commons proposal/support and keep pressure physical."""

    pressure_ticks: int = 4
    _seen_events: set[str] = field(default_factory=set)
    _pressure_windows: list[str] = field(default_factory=list)
    _declarations: set[str] = field(default_factory=set)
    _uptake: set[str] = field(default_factory=set)
    _facts: dict[str, object] = field(default_factory=dict)

    def configure(self, runner: object) -> None:
        del runner

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> object | None:
        del proposed_command
        from agents.cognition.commons_governance import commons_proposal_id
        from agents.cognition.commons_governance_communication import (
            CommonsAct,
            CommonsFrame,
            CommonsTopic,
        )
        from world.actions import Drink
        from world.identifiers import EntityId

        name = str(getattr(agent_id, "value", agent_id))
        if name not in _COMMONS_AGENTS:
            return None
        if name == _COMMONS_AGENTS[0] and tick < self.pressure_ticks:
            return Drink(source_id=EntityId(_COMMONS_STOCK))
        if name == _COMMONS_AGENTS[0]:
            return None
        if name == _COMMONS_AGENTS[1] and tick == 0:
            frame = CommonsFrame(
                act=CommonsAct.PROPOSE,
                topic=CommonsTopic.REST,
                stock_id=EntityId(_COMMONS_STOCK),
            )
            return self._talk(
                frame=frame, speaker=_COMMONS_BODIES[1], label="propose"
            )
        if name == _COMMONS_AGENTS[2] and tick == 1:
            proposal_id = commons_proposal_id(
                stock_id=EntityId(_COMMONS_STOCK),
                proposer_id=EntityId(_COMMONS_BODIES[1]),
                topic=CommonsTopic.REST.value,
                peer_id=None,
                origin_tick=0,
            )
            frame = CommonsFrame(
                act=CommonsAct.SUPPORT,
                topic=CommonsTopic.REST,
                stock_id=EntityId(_COMMONS_STOCK),
                proposal_id=proposal_id,
            )
            return self._talk(
                frame=frame, speaker=_COMMONS_BODIES[2], label="support"
            )
        return None

    def _talk(self, *, frame: object, speaker: str, label: str) -> object:
        from agents.cognition.commons_governance_communication import (
            attach_commons_frame,
        )
        from world.actions import Talk
        from world.communications import origin_utterance
        from world.identifiers import EntityId

        act = str(getattr(getattr(frame, "act", None), "value", "act"))
        utterance = origin_utterance(
            text="commons proposal",
            speaker_id=EntityId(speaker),
            communication_id=f"env-commons-{label}-{speaker}-{act}",
            relations=(),
        )
        return attach_commons_frame(
            Talk(recipient_id=EntityId(_COMMONS_BODIES[0]), utterance=utterance),
            frame,  # type: ignore[arg-type]
        )

    def _learn_ledgers(self, runner: object) -> None:
        from agents.cognition.commons_governance import (
            CommonsStance,
            CommonsTransition,
        )

        export = getattr(runner, "export_commons_governance_ledgers", None)
        if not callable(export):
            return
        exported = export()
        for ledger in getattr(exported, "ledgers", ()):
            for stock in getattr(ledger, "stocks", ()):
                for proposal in getattr(stock, "proposals", ()):
                    self._declarations.add(proposal.proposal_id)
                    supporters = sum(
                        1
                        for contributor in getattr(proposal, "contributors", ())
                        if getattr(contributor, "stance", None)
                        is CommonsStance.SUPPORT
                    )
                    if supporters:
                        self._uptake.add(
                            f"{proposal.proposal_id}:support={supporters}"
                        )
            for transition in getattr(ledger, "transitions", ()):
                if (
                    type(transition) is CommonsTransition
                    and transition.proposal_id is not None
                    and transition.stance is CommonsStance.SUPPORT
                ):
                    self._uptake.add(
                        f"{transition.proposal_id}:stance:t{transition.source_tick}"
                    )

    def _refresh(self, runner: object) -> None:
        from world.events import ResourcePressureRecorded

        for event in _new_events(runner, self._seen_events):
            details = getattr(event, "details", None)
            if type(details) is ResourcePressureRecorded:
                stock_id = details.resource_id.value
                self._pressure_windows.append(
                    f"{stock_id}:t{_event_tick(event)}:"
                    f"{details.start_tenths}->{details.post_action_tenths}:"
                    f"damage={details.before_damage_tenths}->"
                    f"{details.after_damage_tenths}"
                )
        self._learn_ledgers(runner)

        self._facts = {}
        if self._pressure_windows:
            self._facts["environment.pressure_windows"] = tuple(
                self._pressure_windows
            )
        if self._declarations or self._uptake:
            self._facts["environment.governance_declarations"] = tuple(
                sorted(self._declarations)
            )
            self._facts["environment.governance_uptake"] = tuple(
                sorted(self._uptake)
            )
        if self._declarations:
            # No configured rule physically enforces rest or access limits.
            self._facts["environment.rules_forced_rest"] = False

    def facts(self, runner: object, receipt: object) -> Mapping[str, object]:
        del receipt
        self._refresh(runner)
        return dict(self._facts)

    def final_facts(self, result: object) -> Mapping[str, object]:
        del result
        return dict(self._facts)


@dataclass(slots=True)
class DisasterInfrastructureDriver:
    """Build one road through ordinary commands, then observe a native shock."""

    _seen_events: set[str] = field(default_factory=set)
    _project_id: object | None = None
    _materials_done: int = 0
    _labor_done: int = 0
    _completed: bool = False
    _physical_loss: set[str] = field(default_factory=set)
    _route_change: set[str] = field(default_factory=set)
    _facts: dict[str, object] = field(default_factory=dict)

    def configure(self, runner: object) -> None:
        del runner

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> object | None:
        del proposed_command
        from world.actions import (
            ContributeCollectiveProject,
            StartCollectiveProject,
            Wait,
        )
        from world.identifiers import EntityId

        name = str(getattr(agent_id, "value", agent_id))
        if name != _DISASTER_AGENT:
            return None
        if self._completed:
            return Wait()
        if self._project_id is None:
            if tick == 0:
                return StartCollectiveProject(
                    project_kind="road",
                    target_location_id=EntityId(_DISASTER_LOCATIONS[1]),
                )
            return Wait()
        if self._materials_done < len(_DISASTER_STONES):
            index = min(self._materials_done, len(_DISASTER_STONES) - 1)
            return ContributeCollectiveProject(
                self._project_id,  # type: ignore[arg-type]
                item_id=EntityId(_DISASTER_STONES[index]),
            )
        if self._labor_done < 5:
            return ContributeCollectiveProject(self._project_id)  # type: ignore[arg-type]
        return Wait()

    def _refresh(self, runner: object) -> None:
        from world.disasters import DisasterKind
        from world.events import (
            DisasterOutcome,
            DisasterResolved,
            InfrastructureDestroyed,
            ProjectCompleted,
            ProjectContributed,
            ProjectCreated,
        )
        from world.infrastructure import InfrastructureKind

        for event in _new_events(runner, self._seen_events):
            details = getattr(event, "details", None)
            tick = _event_tick(event)
            if type(details) is ProjectCreated:
                self._project_id = details.project_id
            elif type(details) is ProjectContributed:
                if details.accepted:
                    self._materials_done = max(
                        self._materials_done, details.materials_done
                    )
                    self._labor_done = max(self._labor_done, details.labor_done)
            elif type(details) is ProjectCompleted:
                if self._project_id is not None:
                    self._completed = True
            elif type(details) is DisasterResolved:
                if details.outcome is not DisasterOutcome.APPLIED:
                    continue
                effect = details.effect
                target = details.target
                asset_id = getattr(effect, "asset_id", None)
                if asset_id is None:
                    continue
                self._physical_loss.add(f"{asset_id.value}:destroyed:t{tick}")
                if (
                    details.disaster_kind is DisasterKind.INFRASTRUCTURE_DESTRUCTION
                    and getattr(target, "infrastructure_kind", None)
                    is InfrastructureKind.ROAD
                ):
                    self._route_change.add(
                        f"{asset_id.value}:road_service_lost:t{tick}"
                    )
            elif type(details) is InfrastructureDestroyed:
                self._physical_loss.add(
                    f"{details.asset_id.value}:destroyed:t{tick}"
                )
                if details.asset_kind == InfrastructureKind.ROAD.value:
                    self._route_change.add(
                        f"{details.asset_id.value}:road_service_lost:t{tick}"
                    )

        self._facts = {}
        if self._physical_loss:
            self._facts["environment.physical_loss"] = tuple(
                sorted(self._physical_loss)
            )
            self._facts["environment.analytical_flag_substituted"] = False
        if self._physical_loss or self._route_change:
            self._facts["environment.route_service_change"] = tuple(
                sorted(self._route_change)
            )

    def facts(self, runner: object, receipt: object) -> Mapping[str, object]:
        del receipt
        self._refresh(runner)
        return dict(self._facts)

    def final_facts(self, result: object) -> Mapping[str, object]:
        del result
        return dict(self._facts)


@dataclass(slots=True)
class ShockKnowledgeLossDriver:
    """Inscribe, archive, deposit and destroy actual durable objects."""

    _seen_events: set[str] = field(default_factory=set)
    _actor: str | None = None
    _actor_body: str | None = None
    _body_location: str | None = None
    _owner_count: int = 0
    _artifact_ids: list[str] = field(default_factory=list)
    _repository_id: str | None = None
    _deposited: bool = False
    _lost_objects: set[str] = field(default_factory=set)
    _knowledge_available: set[str] = field(default_factory=set)
    _knowledge_owners: set[str] = field(default_factory=set)
    _ledgers_exported: int = 0
    _facts: dict[str, object] = field(default_factory=dict)

    def configure(self, runner: object) -> None:
        config = getattr(runner, "config", None)
        agents = tuple(getattr(config, "agents", ()) or ())
        if not agents:
            return
        owner = agents[0]
        self._actor = str(owner.agent_id.value)
        self._actor_body = str(owner.entity_id.value)
        self._owner_count = len(agents)
        for body in getattr(getattr(config, "scenario", None), "bodies", ()):
            if str(body.entity_id.value) == self._actor_body:
                self._body_location = str(body.location_id.value)
                break

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> object | None:
        del proposed_command
        from world.actions import (
            DamageRecord,
            DepositRecord,
            EstablishRepository,
            Inscribe,
            Wait,
        )
        from world.artifacts import (
            ArtifactContent,
            ArtifactKind,
            DurableRecordGenre,
        )
        from world.identifiers import EntityId

        name = str(getattr(agent_id, "value", agent_id))
        if self._actor is None or name != self._actor:
            return None
        if tick == 0:
            return Inscribe(
                kind=ArtifactKind.RECORD,
                content=ArtifactContent(
                    marks=("archive_alpha", "archive_beta", "archive_gamma")
                ),
                record_genre=DurableRecordGenre.CHRONICLE,
            )
        if tick == 1 and self._body_location is not None:
            return EstablishRepository(
                location_id=EntityId(self._body_location), access_mode="open"
            )
        if (
            tick == 2
            and len(self._artifact_ids) >= 1
            and self._repository_id is not None
        ):
            return DepositRecord(
                repository_id=EntityId(self._repository_id),
                artifact_id=EntityId(self._artifact_ids[0]),
            )
        if tick == 3:
            return Inscribe(
                kind=ArtifactKind.RECORD,
                content=ArtifactContent(
                    marks=("technology_source", "technology_note")
                ),
                record_genre=DurableRecordGenre.INSTRUCTION,
            )
        if tick == 5 and len(self._artifact_ids) >= 2:
            return DamageRecord(
                artifact_id=EntityId(self._artifact_ids[1]), mode="destroy"
            )
        return Wait()

    def _learn_knowledge(self, runner: object) -> None:
        export = getattr(runner, "export_practical_knowledge_ledgers", None)
        if not callable(export):
            return
        ledgers = tuple(export() or ())
        self._ledgers_exported = len(ledgers)
        for ledger in ledgers:
            owner = getattr(ledger, "owner_id", None)
            owner_value = str(getattr(owner, "value", owner or ""))
            for entry in getattr(ledger, "entries", ()):
                if getattr(entry, "active", False) is not True:
                    continue
                entry_id = str(getattr(entry, "entry_id", ""))
                content = str(getattr(entry, "content_key", ""))
                self._knowledge_available.add(
                    f"{owner_value}:{entry_id}:{content}"
                )
                if owner_value:
                    self._knowledge_owners.add(owner_value)

    def _refresh(self, runner: object) -> None:
        from world.events import (
            ArtifactCreated,
            ArtifactDestroyed,
            RepositoryEstablished,
            RepositoryMemberDeposited,
        )

        for event in _new_events(runner, self._seen_events):
            details = getattr(event, "details", None)
            tick = _event_tick(event)
            if type(details) is ArtifactCreated:
                artifact_id = details.artifact_id.value
                if artifact_id not in self._artifact_ids:
                    self._artifact_ids.append(artifact_id)
            elif type(details) is RepositoryEstablished:
                self._repository_id = details.repository_id.value
            elif type(details) is RepositoryMemberDeposited:
                self._deposited = True
            elif type(details) is ArtifactDestroyed:
                self._lost_objects.add(
                    f"{details.artifact_id.value}:destroyed:t{tick}"
                )
        self._learn_knowledge(runner)

        self._facts = {}
        if self._lost_objects:
            self._facts["environment.lost_objects"] = tuple(
                sorted(self._lost_objects)
            )
        if self._lost_objects or self._knowledge_available:
            self._facts["environment.knowledge_availability"] = tuple(
                sorted(self._knowledge_available)
            )
        if self._lost_objects:
            complete = bool(
                len(self._artifact_ids) >= 2
                and self._lost_objects
                and self._repository_id is not None
                and self._deposited
                and self._knowledge_available
                and self._owner_count > 0
                and self._ledgers_exported >= self._owner_count
                and len(self._knowledge_owners) >= self._owner_count
            )
            self._facts["environment.coverage_complete"] = complete

    def facts(self, runner: object, receipt: object) -> Mapping[str, object]:
        del receipt
        self._refresh(runner)
        return dict(self._facts)

    def final_facts(self, result: object) -> Mapping[str, object]:
        del result
        return dict(self._facts)


@dataclass(slots=True)
class FragmentationRecoveryDriver:
    """Observe two post-shock sites without authoring recovery or collapse."""

    _seen_events: set[str] = field(default_factory=set)
    _shock_tick: int | None = None
    _panel_windows: set[int] = field(default_factory=set)
    _panels: list[str] = field(default_factory=list)
    _continuity: list[str] = field(default_factory=list)
    _successor: list[str] = field(default_factory=list)
    _facts: dict[str, object] = field(default_factory=dict)

    def configure(self, runner: object) -> None:
        config = getattr(runner, "config", None)
        disasters = getattr(config, "disasters", None)
        schedule = tuple(getattr(disasters, "schedule", ()) or ())
        if schedule:
            self._shock_tick = int(schedule[0].tick)

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> object | None:
        del tick, agent_id, proposed_command
        return None

    def _refresh(self, runner: object) -> None:
        from world.events import AgentInitializationRecorded, JourneyArrived
        from world.models import LifeStatus

        for event in _new_events(runner, self._seen_events):
            if self._shock_tick is None or _event_tick(event) <= self._shock_tick:
                continue
            details = getattr(event, "details", None)
            if type(details) is AgentInitializationRecorded:
                body_id = getattr(details, "body_id", None)
                value = getattr(body_id, "value", body_id)
                if value is not None:
                    self._successor.append(
                        f"initialized:{value}:t{_event_tick(event)}"
                    )
            elif type(details) is JourneyArrived:
                self._successor.append(
                    f"arrival:{_event_tick(event)}:"
                    f"{details.destination_location_id.value}"
                )

        engine = getattr(runner, "engine", None)
        detached = getattr(engine, "detached_objective_facts", None)
        if not callable(detached):
            return
        facts = detached()
        boundary_tick = int(getattr(runner, "ticks_committed", 0))
        if self._shock_tick is None or boundary_tick <= self._shock_tick:
            return
        living_by_site = {site: 0 for site in _FRAGMENTATION_LOCATIONS}
        for body in getattr(facts, "bodies", ()):
            location = str(body.location_id.value)
            if (
                location in living_by_site
                and body.life_status is LifeStatus.ALIVE
            ):
                living_by_site[location] += 1
        available_by_site = {site: 0 for site in _FRAGMENTATION_LOCATIONS}
        for resource in getattr(facts, "resources", ()):
            location = str(resource.location_id.value)
            if location in available_by_site and resource.quantity > 0.0:
                available_by_site[location] += 1

        window = (boundary_tick - 1) // 8
        if window not in self._panel_windows:
            self._panel_windows.add(window)
            self._panels.append(
                f"window={window}:t{boundary_tick}:"
                f"alive={living_by_site[_FRAGMENTATION_LOCATIONS[0]]},"
                f"{living_by_site[_FRAGMENTATION_LOCATIONS[1]]}:"
                f"stocks={available_by_site[_FRAGMENTATION_LOCATIONS[0]]},"
                f"{available_by_site[_FRAGMENTATION_LOCATIONS[1]]}"
            )
        if all(
            living_by_site[site] > 0 and available_by_site[site] > 0
            for site in _FRAGMENTATION_LOCATIONS
        ):
            self._continuity.append(
                f"continued:{_FRAGMENTATION_LOCATIONS[0]},"
                f"{_FRAGMENTATION_LOCATIONS[1]}:t{boundary_tick}"
            )

        self._facts = {}
        if self._panels:
            self._facts["environment.resilience_panels"] = tuple(self._panels)
            self._facts["environment.collapse_state_transition"] = False
        if self._continuity or self._successor:
            self._facts["environment.continuity_evidence"] = tuple(
                self._continuity
            )
            self._facts["environment.successor_evidence"] = tuple(
                self._successor
            )

    def facts(self, runner: object, receipt: object) -> Mapping[str, object]:
        del receipt
        self._refresh(runner)
        return dict(self._facts)

    def final_facts(self, result: object) -> Mapping[str, object]:
        del result
        return dict(self._facts)


def resolve_case_fixture(
    assignment: OpenEndedAssignment,
) -> SimulationRunnerConfig | None:
    """Resolve a case-specific native fixture for this module's cases."""
    case_id = assignment.case_id
    if case_id not in _OWNED_CASE_IDS:
        return None
    horizon = assignment.horizon_ticks
    if case_id == "renewal-overdraw":
        return _renewal_config(seed=assignment.seed, horizon_ticks=horizon)
    if case_id == "commons-response":
        return _commons_config(seed=assignment.seed, horizon_ticks=horizon)
    if case_id == "disaster-infrastructure":
        return _disaster_config(seed=assignment.seed, horizon_ticks=horizon)
    if case_id == "shock-knowledge-loss":
        return _knowledge_config(seed=assignment.seed, horizon_ticks=horizon)
    return _fragmentation_config(seed=assignment.seed, horizon_ticks=horizon)


def case_driver(assignment: OpenEndedAssignment) -> CaseDriver | None:
    """Return a controlled driver only for the mechanism lane."""
    if assignment.case_id not in _OWNED_CASE_IDS:
        return None
    if assignment.execution_policy is not OpenEndedExecutionPolicy.MECHANISM:
        return None
    if assignment.case_id == "renewal-overdraw":
        pressure_ticks = max(1, min(8, assignment.horizon_ticks // 2))
        return RenewalOverdrawDriver(pressure_ticks=pressure_ticks)
    if assignment.case_id == "commons-response":
        return CommonsResponseDriver()
    if assignment.case_id == "disaster-infrastructure":
        return DisasterInfrastructureDriver()
    if assignment.case_id == "shock-knowledge-loss":
        return ShockKnowledgeLossDriver()
    return FragmentationRecoveryDriver()


__all__ = [
    "case_driver",
    "cases",
    "extractors",
    "fixture_builders",
    "resolve_case_fixture",
]
