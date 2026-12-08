"""Frozen live-population workloads; tuning these changes the benchmark."""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from enum import StrEnum

from agents.models import AgentId
from experiments.generational_runner_scenario import generational_runner_scenario
from experiments.scientific_hypotheses_scenario import scientific_hypotheses_scenario
from simulation.models import RunId
from simulation.runner_models import (
    RUNNER_SCHEMA_VERSION_V56,
    ReflectionMode,
    RunnerCheckpointPolicy,
    RunnerPersistenceSpec,
    SimulationRunnerConfig,
    SkillLearningMode,
    TeachingInteractionMode,
    example_cultural_feature_provenance_spec,
    example_knowledge_genealogy_spec,
    example_resource_exchange_profile_spec,
    example_subjective_valuation_spec,
)
from simulation.runner_serialization import (
    decode_runner_config,
    encode_runner_config,
    runner_config_fingerprint,
    scenario_fingerprint,
)
from tests.simulation_helpers import (
    alive_body,
    make_item,
    make_location,
    make_resource,
    weather_for_locations,
)
from world.identifiers import EntityId, WorldId
from world.lifecycle import LifecycleStageId, LifecycleStageThreshold
from world.production import example_production_catalog
from world.regions import LocationRegion, RegionDefinition, RouteSpec
from world.values import ItemKind, ResourceKind

_LOG = logging.getLogger(__name__)
SHAPE = "four-location-population-v1"
TIERS = (128, 256, 512, 1024, 2048)
SEEDS = (23, 47, 89)
SMOKE_FOUNDERS = 32
SMOKE_TICKS = 64
BASELINE_TICKS = 128
WARMUP_TICKS = 32
_LOCATIONS = ("loc-e1", "loc-e2", "loc-w1", "loc-w2")
_ADJACENCY = (("loc-e2", "loc-w1"), ("loc-e1",), ("loc-e1", "loc-w2"), ("loc-w1",))
_GATEWAYS = ("loc-e1", "loc-w1")


class PopulationLane(StrEnum):
    CORE = "v3-core"
    DURABLE = "v3-durable"
    RESEARCH = "v4-research"
    LLM_FAKE = "llm-fake"
    LLM_REPLAY = "llm-replay"

    @property
    def durable(self) -> bool:
        return self in (self.DURABLE, self.RESEARCH)

    @property
    def provider_diagnostic(self) -> bool:
        return self in (self.LLM_FAKE, self.LLM_REPLAY)


CAPACITY_LANES = (PopulationLane.CORE, PopulationLane.DURABLE, PopulationLane.RESEARCH)


@dataclass(frozen=True, slots=True)
class PopulationCell:
    lane: PopulationLane
    founders: int
    seed: int
    ticks: int

    def __post_init__(self) -> None:
        if type(self.lane) is not PopulationLane:
            raise ValueError("invalid_population_lane")
        if any(
            type(value) is not int for value in (self.founders, self.seed, self.ticks)
        ):
            raise ValueError("invalid_population_cell_numbers")
        if self.seed not in SEEDS:
            raise ValueError("invalid_population_seed")
        sizes = (128, 512) if self.lane.provider_diagnostic else TIERS
        if (self.founders, self.ticks) != (SMOKE_FOUNDERS, SMOKE_TICKS) and (
            self.founders not in sizes or self.ticks != BASELINE_TICKS
        ):
            raise ValueError("invalid_population_size_or_horizon")

    @property
    def floor(self) -> int:
        return (9 * self.founders + 9) // 10

    @property
    def run_id(self) -> RunId:
        # Same scientific identity for the backend smoke and the provider twins.
        family = "research" if self.lane is PopulationLane.RESEARCH else "v3"
        if self.lane.provider_diagnostic:
            family = "reflection"
        return RunId(f"run-pop-v1-{family}-{self.founders}-{self.seed}")

    def identity(self) -> dict[str, object]:
        return {
            "shape": SHAPE,
            "lane": self.lane.value,
            "founders": self.founders,
            "seed": self.seed,
            "ticks": self.ticks,
        }

    def manifest(self, config: SimulationRunnerConfig) -> dict[str, object]:
        return {
            **self.identity(),
            "run_id": self.run_id.value,
            "config_fingerprint": runner_config_fingerprint(config),
            "scenario_fingerprint": scenario_fingerprint(config),
            "config_bytes": len(encode_runner_config(config)),
            "provider_composition": self.lane.value
            if self.lane.provider_diagnostic
            else "default",
            "checkpoint_cadence": config.persistence.checkpoint.cadence_ticks,
            "locations": len(config.scenario.locations),
            "regions": 2,
            "body_capacity_per_location": config.scenario.locations[
                0
            ].body_capacity.value,
            "stock_quantity_per_kind_per_location": config.scenario.resources[
                0
            ].quantity,
            "stock_regeneration_per_tick": 0,
            "route_duration_ticks": 1,
            "route_fatigue_cost": 1.0,
            "portable_trade_goods": len(config.scenario.items),
            "prepare_parallel": False,
            "owner_store": "memory",
            "reconstruction": "deterministic",
            "capture": "civilization-analytics"
            if self.lane is PopulationLane.RESEARCH
            else "off",
            "mechanics": (
                ["regional_migration", "generational_entry", "ordinary_cognition"]
                + (
                    [
                        "organizations",
                        "science",
                        "markets",
                        "teaching",
                        "valuation",
                        "cultural_provenance",
                    ]
                    if self.lane is PopulationLane.RESEARCH
                    else []
                )
                + (["reflection"] if self.lane.provider_diagnostic else [])
            ),
            "capacity_scope_excludes": [
                "live_external_provider",
                "sql_owner_memory",
                "browser_playback",
                "disasters",
                "infrastructure_networks",
                "supply_chains",
            ],
        }


def build_population_config(cell: PopulationCell) -> SimulationRunnerConfig:
    """Build the native workload, then verify its production codec round trip."""
    definition = generational_runner_scenario(seed=cell.seed, max_ticks=cell.ticks)
    base = next(
        condition.runner_config
        for condition in definition.conditions
        if condition.condition_id == "bl-generational-unassisted"
    )
    research = cell.lane is PopulationLane.RESEARCH
    template = base.agents[0]
    lifecycle = base.population_lifecycle
    regions = base.regions_migration
    assert lifecycle is not None and regions is not None and not template.initial_goals
    capacity = cell.founders + max(4, cell.founders // 32)
    locations = tuple(
        make_location(location, adjacent=adjacent, body_capacity=capacity)
        for location, adjacent in zip(_LOCATIONS, _ADJACENCY, strict=True)
    )
    production_catalog = example_production_catalog() if research else None
    items = []
    bodies = []
    agents = []
    for index in range(cell.founders):
        owner_id = AgentId(f"agent-pop-{index:04d}")
        body_id = f"body-pop-{index:04d}"
        inventory: tuple[EntityId, ...] = ()
        if research:
            item = make_item(
                f"item-pop-{index:04d}",
                kind=ItemKind.TOOL,
                location_id=None,
                holder_id=body_id,
            )
            items.append(item)
            inventory = (item.entity_id,)
        body = alive_body(
            body_id,
            location_id=_LOCATIONS[index % len(_LOCATIONS)],
            inventory=inventory,
        )
        bodies.append(body)
        cognition = replace(template.cognition, agent_id=owner_id)
        if research:
            assert production_catalog is not None
            cognition = replace(
                cognition,
                skill_learning_mode=SkillLearningMode.DETERMINISTIC,
                teaching_interaction_mode=TeachingInteractionMode.DETERMINISTIC,
                production_catalog=production_catalog,
            )
        if cell.lane.provider_diagnostic:
            cognition = replace(cognition, reflection_mode=ReflectionMode.LLM_ASSISTED)
        agents.append(
            replace(
                template,
                agent_id=owner_id,
                entity_id=body.entity_id,
                name=None,
                cognition=cognition,
            )
        )
    stocks = tuple(
        make_resource(
            f"stock-{kind.value}-{location}",
            name=kind.value,
            kind=kind,
            location_id=location,
            quantity=float(16 * (cell.founders // len(_LOCATIONS))),
            unit=unit,
        )
        for location in _LOCATIONS
        for kind, unit in (
            (ResourceKind.FOOD, "portions"),
            (ResourceKind.WATER, "litres"),
        )
    )
    lifespan = 4 * cell.ticks
    interval = cell.ticks // 4
    config = replace(
        base,
        scenario=replace(
            base.scenario,
            world_id=WorldId("world-population-v1"),
            locations=locations,
            bodies=tuple(bodies),
            items=tuple(items),
            resources=stocks,
            weather=weather_for_locations(locations),
        ),
        agents=tuple(agents),
        population_lifecycle=replace(
            lifecycle,
            lifespan_ticks=lifespan,
            stage_thresholds=tuple(
                LifecycleStageThreshold(LifecycleStageId(stage), end)
                for stage, end in (
                    ("infant", 2),
                    ("juvenile", 5),
                    ("adult", lifespan - 1),
                )
            ),
            demographic_policy_params={
                **lifecycle.demographic_policy_params,
                "interval_ticks": interval,
                "generation_length_ticks": interval,
                "spawn_location_ids": list(_GATEWAYS),
            },
            max_population=capacity,
        ),
        regions_migration=replace(
            regions,
            regions=(
                RegionDefinition("east", "East"),
                RegionDefinition("west", "West"),
            ),
            location_regions=tuple(
                LocationRegion(
                    EntityId(location),
                    "east" if location.startswith("loc-e") else "west",
                )
                for location in _LOCATIONS
            ),
            routes=(RouteSpec(EntityId("loc-w1"), EntityId("loc-e1"), 1, 1.0),),
        ),
        persistence=(
            RunnerPersistenceSpec(
                durable=True, checkpoint=RunnerCheckpointPolicy(True, 32)
            )
            if cell.lane.durable
            else base.persistence
        ),
    )
    if research:
        # Build the donor from BL's ordinary non-generational base so only the
        # known-valid experimentation spec is imported into this workload.
        from experiments.regional_migration_scenario import regional_migration_scenario

        donor = regional_migration_scenario(seed=cell.seed).conditions[0].runner_config
        science = scientific_hypotheses_scenario(donor).conditions[1].runner_config
        config = replace(
            config,
            schema_version=RUNNER_SCHEMA_VERSION_V56,
            capability_flags=replace(
                config.capability_flags, predictive_world_model=True
            ),
            v3_capability_flags=replace(
                config.v3_capability_flags, cultural_historical_memory=True
            ),
            v4_capability_flags=replace(
                config.v4_capability_flags,
                organizations=True,
                science=True,
                markets_credit=True,
            ),
            bounded_experimentation=science.bounded_experimentation,
            cultural_feature_provenance=example_cultural_feature_provenance_spec(),
            knowledge_genealogy=example_knowledge_genealogy_spec(
                teaching=True, independent_discovery=True
            ),
            subjective_valuation=example_subjective_valuation_spec(),
            resource_exchange_profile=example_resource_exchange_profile_spec(),
        )
    payload = encode_runner_config(config)
    if encode_runner_config(decode_runner_config(payload)) != payload:
        raise ValueError("population_config_roundtrip_mismatch")
    _LOG.debug(
        "population_fixture lane=%s founders=%s ticks=%s",
        cell.lane,
        cell.founders,
        cell.ticks,
    )
    return config
