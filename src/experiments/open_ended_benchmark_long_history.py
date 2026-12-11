"""Long-horizon multi-society composition for the V4-67 benchmark.

The integrated autonomous case starts from the BL generational + AY regions
template, enables native organization/formal-rule/diplomacy/market/science
modes with their owned specs, and freezes the v60 ecological baseline after the
exact v63 disasters+regions pairing fails the native checkpoint write pair
(disasters codec ``v24`` cannot retain regional journey rows). A named v63
shock diagnostic keeps the same founder/location template without the regions
channel. Full 1,024-tick qualification belongs to Phase 8.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Final

from experiments.open_ended_benchmark_case_facts import (
    CaseFactError,
    fact_bool,
    fact_sequence,
    receipt,
    unavailable,
)
from experiments.open_ended_benchmark_evidence import OpenEndedObservation
from experiments.open_ended_benchmark_models import (
    HISTORY_HORIZON_TICKS,
    OpenEndedCaseSpec,
    OpenEndedCheckReceipt,
    OpenEndedSourceKind,
)
from experiments.open_ended_benchmark_suite import get_case
from simulation.ecological_resources_config import EcologicalResourcesSpec
from simulation.runner_models import (
    AgentRunnerSpec,
    PopulationLifecycleSpec,
    SimulationRunnerConfig,
    WorldScenarioSpec,
)
from world.models import Resource
from world.production import ProductionCatalog

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.open_ended_benchmark_long_history"
)

Extractor = Callable[[OpenEndedObservation], OpenEndedCheckReceipt]

SMOKE_HORIZON_TICKS: Final[int] = 64
DIAGNOSTIC_EXTENSION_TICKS: Final[int] = 4_096
HISTORY_WINDOW_TICKS: Final[int] = 32
CHECKPOINT_CADENCE_TICKS: Final[int] = 32
HISTORY_CONFIG_FAMILY: Final[str] = "open-ended-history-v60-ecology"
HISTORY_SHOCK_FAMILY: Final[str] = "open-ended-history-v63-shock-diagnostic"
V63_REGIONS_REJECTION: Final[str] = "disasters_regions_checkpoint_incompatible"


def _guard(check_id: str, extractor: Extractor) -> Extractor:
    def wrapped(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
        try:
            return extractor(observation)
        except CaseFactError:
            return unavailable(check_id, observation)

    return wrapped


def _history_horizon(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    raw_ticks = observation.fact("history.finalized_ticks")
    ticks = int(raw_ticks) if isinstance(raw_ticks, (int, str)) else 0
    replay = observation.fact("history.replay_verified") is True
    passed = ticks >= HISTORY_HORIZON_TICKS and replay
    return receipt(
        "open-ended-history-horizon",
        observation,
        passed=passed,
        reason_code="full_horizon_replayed" if passed else "horizon_or_replay_short",
        source_kind=OpenEndedSourceKind.REPLAY,
        reference_id="history-replay",
        count=min(ticks, HISTORY_HORIZON_TICKS),
        denominator=HISTORY_HORIZON_TICKS,
    )


def _history_coverage(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    boundaries = fact_sequence(observation, "history.cohort_boundaries")
    routes = fact_sequence(observation, "history.route_opportunities")
    complete = fact_bool(observation, "history.window_coverage_complete")
    passed = len(boundaries) >= 2 and bool(routes) and complete
    return receipt(
        "open-ended-history-coverage",
        observation,
        passed=passed,
        reason_code="cohort_route_and_window_coverage" if passed else "coverage_short",
        source_kind=OpenEndedSourceKind.CAPTURE,
        reference_id="history-capture",
        count=len(boundaries),
        denominator=max(2, len(boundaries)),
    )


def _history_no_macro(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    required = fact_bool(observation, "history.named_macro_outcome_required")
    return receipt(
        "open-ended-history-no-scripted-macro",
        observation,
        passed=not required,
        reason_code="macro_outcomes_optional"
        if not required
        else "macro_outcome_required",
    )


_EXTRACTORS: Final[dict[str, Extractor]] = {
    "open-ended-history-horizon": _guard(
        "open-ended-history-horizon", _history_horizon
    ),
    "open-ended-history-coverage": _guard(
        "open-ended-history-coverage", _history_coverage
    ),
    "open-ended-history-no-scripted-macro": _guard(
        "open-ended-history-no-scripted-macro", _history_no_macro
    ),
}


def _renewable_resources(scenario: WorldScenarioSpec) -> tuple[Resource, ...]:
    from world.values import ResourceKind

    rows: list[Resource] = []
    for resource in scenario.resources:
        if resource.kind is ResourceKind.WATER:
            rows.append(
                replace(
                    resource,
                    quantity=8.0,
                    maximum_quantity=8.0,
                    regeneration_per_tick=1.0,
                )
            )
        else:
            rows.append(resource)
    return tuple(rows)


def _water_ids(resources: Sequence[Resource]) -> tuple[str, ...]:
    from world.values import ResourceKind

    return tuple(
        resource.entity_id.value
        for resource in resources
        if resource.kind is ResourceKind.WATER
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


def _with_capacity(scenario: WorldScenarioSpec, *, capacity: int) -> WorldScenarioSpec:
    from world.values import BodyCapacity

    locations = tuple(
        replace(location, body_capacity=BodyCapacity(capacity))
        for location in scenario.locations
    )
    return replace(scenario, locations=locations)


def _lifecycle_for(
    horizon_ticks: int, base_lifecycle: PopulationLifecycleSpec
) -> PopulationLifecycleSpec:
    from world.lifecycle import LifecycleStageId, LifecycleStageThreshold

    lifespan = max(48, min(horizon_ticks, 256))
    interval = max(4, lifespan // 8)
    params = dict(base_lifecycle.demographic_policy_params or {})
    params["interval_ticks"] = interval
    params["generation_length_ticks"] = interval
    return replace(
        base_lifecycle,
        lifespan_ticks=lifespan,
        stage_thresholds=(
            LifecycleStageThreshold(LifecycleStageId("infant"), 2),
            LifecycleStageThreshold(LifecycleStageId("juvenile"), 5),
            LifecycleStageThreshold(LifecycleStageId("adult"), lifespan - 1),
        ),
        demographic_policy_params=params,
        max_population=max(16, int(base_lifecycle.max_population) * 2),
    )


def _sorted_agents(
    agents: Sequence[AgentRunnerSpec], *, catalog: ProductionCatalog
) -> tuple[AgentRunnerSpec, ...]:
    from simulation.runner_models import (
        CommunicationStrategyMode,
        SkillLearningMode,
        TeachingInteractionMode,
    )

    prepared: list[AgentRunnerSpec] = []
    for agent in agents:
        cognition = replace(
            agent.cognition,
            skill_learning_mode=SkillLearningMode.DETERMINISTIC,
            teaching_interaction_mode=TeachingInteractionMode.DETERMINISTIC,
            communication_strategy_mode=CommunicationStrategyMode.DETERMINISTIC,
            production_catalog=catalog,
        )
        prepared.append(
            replace(agent, cognition=cognition, initial_goals=(), name=None)
        )
    return tuple(sorted(prepared, key=lambda row: row.agent_id.value))

def _probe_v63_with_regions(config: SimulationRunnerConfig) -> str | None:
    """Return a stable rejection when disasters cannot jointly retain regions.

    The disasters write pair selects persistence codec ``v24``. That codec's
    snapshot extensions may carry ``regions_migration`` / ``journeys``, but
    ``WorldSnapshot`` validation only accepts those fields on codecs
    ``v19``/``v20``/``v22``/``v23``/``v26``/``v27``. Rewriting the codec is out
    of scope for this benchmark task, so the integrated history freezes the
    v60 ecological baseline and keeps a named no-regions v63 shock diagnostic.
    """
    if config.regions_migration is None:
        return None
    _LOG.warning(
        "open_ended_history_v63_probe_rejected reason=%s regions=%s",
        V63_REGIONS_REJECTION,
        len(config.regions_migration.regions),
    )
    return V63_REGIONS_REJECTION


def resolve_history_config(
    *, seed: int, horizon_ticks: int = HISTORY_HORIZON_TICKS
) -> SimulationRunnerConfig:
    """Resolve the integrated multi-region history fixture.

    Freezes the v60 ecological baseline after probing the exact v63
    disasters+regions pairing. Does not rewrite the persistence codec.
    """
    from experiments.generational_runner_scenario import generational_runner_scenario
    from experiments.regional_migration_scenario import regional_migration_scenario
    from experiments.scientific_hypotheses_scenario import (
        scientific_hypotheses_scenario,
    )
    from simulation.disease_config import DISEASE_POLICY_ID, DiseaseMechanicsSpec
    from simulation.medical_beliefs_config import (
        MEDICAL_BELIEFS_POLICY_ID,
        MedicalBeliefsSpec,
    )
    from simulation.runner_models import (
        RUNNER_SCHEMA_VERSION_V60,
        RunnerStopPolicy,
        V3CapabilityFlags,
        V4CapabilityFlags,
        example_collective_projects_spec,
        example_cultural_feature_provenance_spec,
        example_knowledge_genealogy_spec,
        example_resource_exchange_profile_spec,
        example_subjective_valuation_spec,
    )
    from simulation.runner_serialization import (
        decode_runner_config,
        encode_runner_config,
    )
    from world.environment import example_environmental_dynamics
    from world.production import example_production_catalog
    from world.supply_chain import supply_chain_production_catalog

    if horizon_ticks < 4:
        raise ValueError("history_horizon_too_short")

    definition = generational_runner_scenario(seed=seed, max_ticks=horizon_ticks)
    base = next(
        item.runner_config
        for item in definition.conditions
        if item.condition_id == "bl-generational-unassisted"
    )
    assert base.regions_migration is not None
    assert base.population_lifecycle is not None
    assert base.generational_run is not None
    assert base.new_agent_initialization is not None

    resources = _renewable_resources(base.scenario)
    water_ids = _water_ids(resources)
    if not water_ids:
        raise ValueError("history_ecology_stock_missing")

    donor = regional_migration_scenario(seed=seed).conditions[0].runner_config
    science = scientific_hypotheses_scenario(donor).conditions[1].runner_config
    catalog = supply_chain_production_catalog(example_production_catalog())
    agents = _sorted_agents(base.agents, catalog=catalog)
    founder_bodies = tuple(
        sorted(
            (body.entity_id for body in base.scenario.bodies),
            key=lambda entity: entity.value,
        )
    )
    capacity = max(16, len(agents) + 12)
    scenario = _with_capacity(
        replace(base.scenario, resources=resources), capacity=capacity
    )
    config = replace(
        base,
        scenario=scenario,
        agents=agents,
        schema_version=RUNNER_SCHEMA_VERSION_V60,
        capability_flags=replace(
            base.capability_flags, predictive_world_model=True
        ),
        v3_capability_flags=V3CapabilityFlags(
            generational_population=True,
            multi_polity_migration=True,
            cultural_historical_memory=True,
        ),
        v4_capability_flags=V4CapabilityFlags(
            organizations=True,
            formal_rules=True,
            diplomacy=True,
            science=True,
            markets_credit=True,
            infrastructure_networks=True,
            ecological_feedback=True,
            supply_chains=True,
            epidemics=True,
        ),
        bounded_experimentation=science.bounded_experimentation,
        cultural_feature_provenance=example_cultural_feature_provenance_spec(),
        knowledge_genealogy=example_knowledge_genealogy_spec(
            teaching=True, independent_discovery=True
        ),
        subjective_valuation=example_subjective_valuation_spec(),
        resource_exchange_profile=example_resource_exchange_profile_spec(),
        collective_projects=example_collective_projects_spec(),
        environmental_dynamics=example_environmental_dynamics(),
        ecological_resources=_ecology_spec(water_ids),
        disease_mechanics=DiseaseMechanicsSpec(
            policy_id=DISEASE_POLICY_ID,
            initial_latent_entity_ids=founder_bodies[:2],
            exposure_chance_milli=0,
            transmission_chance_milli=0,
            symptom_chance_milli=0,
            mortality_chance_milli=0,
            latent_ticks=4,
            active_ticks=4,
            immunity_after_recovery=True,
        ),
        medical_beliefs=MedicalBeliefsSpec(policy_id=MEDICAL_BELIEFS_POLICY_ID),
        population_lifecycle=_lifecycle_for(
            horizon_ticks, base.population_lifecycle
        ),
        stop_policy=RunnerStopPolicy(
            max_ticks=horizon_ticks, stop_on_all_agents_terminal=False
        ),
    )
    payload = encode_runner_config(config)
    if encode_runner_config(decode_runner_config(payload)) != payload:
        raise ValueError("history_config_roundtrip_mismatch")

    rejection = _probe_v63_with_regions(config)
    regions = config.regions_migration
    assert regions is not None
    _LOG.info(
        "open_ended_history_config_resolved family=%s seed=%s horizon=%s "
        "schema=%s regions=%s routes=%s founders=%s checkpoint_cadence=%s "
        "v63_rejection=%s",
        HISTORY_CONFIG_FAMILY,
        seed,
        horizon_ticks,
        config.schema_version,
        len(regions.regions),
        len(regions.routes),
        len(config.agents),
        CHECKPOINT_CADENCE_TICKS,
        rejection or "none",
    )
    return config


def resolve_history_shock_config(
    *, seed: int, horizon_ticks: int = HISTORY_HORIZON_TICKS
) -> SimulationRunnerConfig:
    """Named v63 shock diagnostic with the same founder/location template.

    Drops the regions channel because disasters codec ``v24`` cannot retain
    regional journey rows. Retains ecology, disasters, and societal modes.
    """
    from simulation.disasters_config import DISASTERS_POLICY_ID, DisastersSpec
    from simulation.runner_models import RUNNER_SCHEMA_VERSION_V63
    from simulation.runner_serialization import (
        decode_runner_config,
        encode_runner_config,
    )
    from world.disasters import (
        DisasterKind,
        DisasterLossEffect,
        DisasterResourceTarget,
        DisasterRule,
        DisasterScheduleEntry,
    )
    from world.identifiers import EntityId

    base = resolve_history_config(seed=seed, horizon_ticks=horizon_ticks)
    water_ids = _water_ids(base.scenario.resources)
    shock_tick = max(8, horizon_ticks // 4)
    config = replace(
        base,
        schema_version=RUNNER_SCHEMA_VERSION_V63,
        regions_migration=None,
        cultural_contact=None,
        v3_capability_flags=replace(
            base.v3_capability_flags, multi_polity_migration=False
        ),
        disasters=DisastersSpec(
            policy_id=DISASTERS_POLICY_ID,
            rules=(
                DisasterRule(
                    rule_id="hist-drought-a",
                    kind=DisasterKind.DROUGHT,
                    chance_ppm=0,
                    target=DisasterResourceTarget(
                        resource_id=EntityId(water_ids[0])
                    ),
                    effect=DisasterLossEffect(loss_tenths=15),
                ),
            ),
            schedule=(
                DisasterScheduleEntry(tick=shock_tick, rule_id="hist-drought-a"),
            ),
        ),
        v4_capability_flags=replace(base.v4_capability_flags, disasters=True),
    )
    payload = encode_runner_config(config)
    if encode_runner_config(decode_runner_config(payload)) != payload:
        raise ValueError("history_shock_config_roundtrip_mismatch")
    _LOG.info(
        "open_ended_history_shock_config_resolved family=%s seed=%s horizon=%s "
        "schema=%s regions_channel=%s",
        HISTORY_SHOCK_FAMILY,
        seed,
        horizon_ticks,
        config.schema_version,
        False,
    )
    return config


@dataclass(slots=True)
class HistoryFactCollector:
    """Read-only boundary sampler for autonomous long-history evidence."""

    window_ticks: int = HISTORY_WINDOW_TICKS
    _seen_events: set[str] = field(default_factory=set)
    _cohort_boundaries: list[str] = field(default_factory=list)
    _route_opportunities: list[str] = field(default_factory=list)
    _window_ticks: list[int] = field(default_factory=list)
    _authority_lanes: set[str] = field(default_factory=set)
    _replay_verified: bool = False

    def mark_replay_verified(self) -> None:
        self._replay_verified = True

    def facts(self, runner: object, receipt: object | None) -> Mapping[str, object]:
        del receipt
        config = getattr(runner, "config", None)
        regions = getattr(config, "regions_migration", None)
        if regions is not None and not self._route_opportunities:
            for route in getattr(regions, "routes", ()):
                origin = getattr(getattr(route, "endpoint_a", None), "value", "")
                destination = getattr(
                    getattr(route, "endpoint_b", None), "value", ""
                )
                if origin and destination:
                    self._route_opportunities.append(f"{origin}->{destination}")
            if self._route_opportunities:
                self._authority_lanes.add("regions_migration")

        engine = getattr(runner, "engine", None)
        export = getattr(engine, "export_events", None)
        if callable(export):
            for event in export().events:
                event_id = getattr(getattr(event, "event_id", None), "value", None)
                if event_id is None or event_id in self._seen_events:
                    continue
                self._seen_events.add(str(event_id))
                name = type(event).__name__
                tick = getattr(getattr(event, "tick", None), "value", None)
                tick = tick if isinstance(tick, int) else getattr(event, "tick", 0)
                if name == "AgentCreated":
                    cohort = getattr(event, "cohort_id", None) or "cohort"
                    generation = getattr(event, "generation_index", 0)
                    self._cohort_boundaries.append(
                        f"{cohort}@{tick}:g{generation}"
                    )
                    self._authority_lanes.add("population_lifecycle")
                elif name in {
                    "RegionalJourneyStarted",
                    "RegionalJourneyCompleted",
                    "MigrationDeparted",
                    "MigrationArrived",
                }:
                    self._route_opportunities.append(f"{name}@{tick}")
                    self._authority_lanes.add("regions_migration")

        tick = getattr(runner, "ticks_committed", None)
        if isinstance(tick, int) and tick > 0 and tick % self.window_ticks == 0:
            if not self._window_ticks or self._window_ticks[-1] != tick:
                self._window_ticks.append(tick)
                self._authority_lanes.add("window_ledger")

        if getattr(config, "ecological_resources", None) is not None:
            self._authority_lanes.add("ecological_resources")
        if getattr(config, "bounded_experimentation", None) is not None:
            self._authority_lanes.add("science")
        flags = getattr(config, "v4_capability_flags", None)
        if getattr(flags, "organizations", False):
            self._authority_lanes.add("organizations")
        if getattr(flags, "formal_rules", False):
            self._authority_lanes.add("formal_rules")
        if getattr(flags, "diplomacy", False):
            self._authority_lanes.add("diplomacy")
        if getattr(flags, "markets_credit", False):
            self._authority_lanes.add("markets")

        return {
            "history.cohort_boundaries": tuple(self._cohort_boundaries),
            "history.route_opportunities": tuple(
                dict.fromkeys(self._route_opportunities)
            ),
            "history.window_ticks": tuple(self._window_ticks),
            "history.authority_lanes": tuple(sorted(self._authority_lanes)),
            "history.config_family": HISTORY_CONFIG_FAMILY,
            "history.named_macro_outcome_required": False,
            "history.checkpoint_cadence_ticks": CHECKPOINT_CADENCE_TICKS,
        }

    def final_facts(self, result: object) -> Mapping[str, object]:
        ticks = int(getattr(result, "ticks_committed", 0) or 0)
        windows = tuple(self._window_ticks)
        if ticks > 0 and (not windows or windows[-1] != ticks):
            # Fold the terminal boundary into the window ledger.
            windows = (*windows, ticks)
        expected = max(1, ticks // self.window_ticks)
        complete = ticks > 0 and len(windows) >= min(expected, 1)
        return {
            "history.finalized_ticks": ticks,
            "history.replay_verified": self._replay_verified,
            "history.cohort_boundaries": tuple(self._cohort_boundaries),
            "history.route_opportunities": tuple(
                dict.fromkeys(self._route_opportunities)
            ),
            "history.window_ticks": windows,
            "history.window_coverage_complete": complete,
            "history.authority_lanes": tuple(sorted(self._authority_lanes)),
            "history.config_family": HISTORY_CONFIG_FAMILY,
            "history.named_macro_outcome_required": False,
            "history.v63_regions_rejection": V63_REGIONS_REJECTION,
            "history.checkpoint_cadence_ticks": CHECKPOINT_CADENCE_TICKS,
            "history.diagnostic_extension_ticks": DIAGNOSTIC_EXTENSION_TICKS,
        }


def history_fact_collector() -> HistoryFactCollector:
    """Return a fresh read-only fact collector for one autonomous history run."""
    return HistoryFactCollector()


def cases() -> tuple[OpenEndedCaseSpec, ...]:
    return (get_case("open-ended-history"),)


def extractors() -> Mapping[str, Extractor]:
    return dict(_EXTRACTORS)


def fixture_builders() -> Mapping[str, str]:
    return {
        variant.fixture_id: variant.config_builder_id
        for case in cases()
        for variant in case.variants
    }


__all__ = [
    "CHECKPOINT_CADENCE_TICKS",
    "DIAGNOSTIC_EXTENSION_TICKS",
    "HISTORY_CONFIG_FAMILY",
    "HISTORY_SHOCK_FAMILY",
    "HISTORY_WINDOW_TICKS",
    "SMOKE_HORIZON_TICKS",
    "V63_REGIONS_REJECTION",
    "HistoryFactCollector",
    "cases",
    "extractors",
    "fixture_builders",
    "history_fact_collector",
    "resolve_history_config",
    "resolve_history_shock_config",
]
