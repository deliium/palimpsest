"""Economic cases and residual controls for the V4-67 benchmark."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from itertools import pairwise
from typing import TYPE_CHECKING, Final

from experiments.open_ended_benchmark_case_facts import (
    CaseFactError,
    distinct,
    fact_bool,
    fact_int,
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
    from world.accounting_ledgers import AccountingFrameAssessment
    from world.credit_relationships import CreditClaimFrame, CreditFrameAct
    from world.events import WorldEvent
    from world.identifiers import EntityId
    from world.models import AgentBody, Item
    from world.regions import RegionsMigrationSpec
    from world.values import ItemKind

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.open_ended_benchmark_economy"
)

Extractor = Callable[[OpenEndedObservation], OpenEndedCheckReceipt]


def _guard(check_id: str, extractor: Extractor) -> Extractor:
    def wrapped(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
        try:
            return extractor(observation)
        except CaseFactError:
            return unavailable(check_id, observation)

    return wrapped


def _trade_legs(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    legs = fact_sequence(observation, "economy.transfer_legs")
    passed = len(legs) >= 2
    return receipt(
        "trade-supply-legs",
        observation,
        passed=passed,
        reason_code="both_legs_present" if passed else "transfer_leg_missing",
        count=len(legs),
        denominator=max(2, len(legs)),
    )


def _trade_persistence(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    windows = fact_sequence(observation, "economy.persistence_windows")
    adjacent = fact_bool(observation, "economy.windows_adjacent")
    passed = len(windows) >= 2 and adjacent
    return receipt(
        "trade-supply-persistence",
        observation,
        passed=passed,
        reason_code="two_adjacent_windows" if passed else "persistence_short",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="trade-networks",
        count=len(windows),
        denominator=max(2, len(windows)),
    )


def _trade_no_single(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    single = fact_bool(observation, "economy.single_exchange_treated_as_route")
    stock_only = fact_bool(observation, "economy.stock_treated_as_supply")
    passed = not single and not stock_only
    return receipt(
        "trade-supply-no-single-exchange",
        observation,
        passed=passed,
        reason_code="route_requires_repetition"
        if passed
        else "single_exchange_misclassified",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="supply-chains",
    )


def _market_gatherings(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    gatherings = fact_sequence(observation, "economy.market_gatherings")
    passed = bool(gatherings)
    return receipt(
        "market-price-gatherings",
        observation,
        passed=passed,
        reason_code="gathering_observed" if passed else "gathering_missing",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="market-institutions",
    )


def _market_prices(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    prices = fact_sequence(observation, "economy.owner_price_expectations")
    distinct_owners = distinct(
        tuple(
            str(item.get("owner_id", "")) if isinstance(item, Mapping) else str(item)
            for item in prices
        )
    )
    passed = len(distinct_owners) >= 2
    return receipt(
        "market-price-prices",
        observation,
        passed=passed,
        reason_code="subjective_prices_attributed"
        if passed
        else "price_attribution_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="emergent-prices",
        count=len(distinct_owners),
        denominator=max(2, len(distinct_owners)),
    )


def _market_no_universal(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    universal = fact_bool(observation, "economy.universal_price_assumed")
    money_required = fact_bool(observation, "economy.money_required")
    passed = not universal and not money_required
    return receipt(
        "market-price-no-universal-price",
        observation,
        passed=passed,
        reason_code="barter_is_legal" if passed else "universal_price_or_money",
    )


def _credit_promises(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    promises = fact_sequence(observation, "economy.credit_promises")
    transfers = fact_sequence(observation, "economy.executed_transfers")
    passed = bool(promises) and bool(transfers)
    return receipt(
        "credit-accounting-promises",
        observation,
        passed=passed,
        reason_code="promise_and_transfer_separate"
        if passed
        else "promise_or_transfer_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="credit-relationships",
    )


def _credit_default(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    missed = fact_sequence(observation, "economy.missed_due_windows")
    reported = fact_bool(observation, "economy.default_reported")
    passed = bool(missed) and reported
    return receipt(
        "credit-accounting-default",
        observation,
        passed=passed,
        reason_code="default_reported" if passed else "default_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="credit-relationships-default",
    )


def _credit_record_not_truth(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    inaccurate = fact_bool(observation, "economy.accounting_record_inaccurate")
    balance_created = fact_bool(observation, "economy.minted_balance")
    passed = inaccurate and not balance_created
    return receipt(
        "credit-accounting-record-not-truth",
        observation,
        passed=passed,
        reason_code="record_not_truth" if passed else "record_created_truth",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="accounting-ledgers",
    )


def _distribution_channels(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    channels = fact_sequence(observation, "economy.distribution_channels")
    passed = len(channels) >= 2
    return receipt(
        "distribution-mobility-channels",
        observation,
        passed=passed,
        reason_code="channels_separated" if passed else "channel_missing",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="economic-inequality",
        count=len(channels),
        denominator=max(2, len(channels)),
    )


def _distribution_mobility(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    links = fact_sequence(observation, "economy.eligible_cohort_links")
    ties = fact_int(observation, "economy.tie_count")
    passed = bool(links) and ties >= 0
    return receipt(
        "distribution-mobility-mobility",
        observation,
        passed=passed,
        reason_code="eligible_cohort_links" if passed else "cohort_link_missing",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="social-mobility",
        count=len(links),
        denominator=max(1, len(links)),
    )


def _distribution_no_spurious(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    spurious = fact_bool(observation, "economy.spurious_rank_change")
    return receipt(
        "distribution-mobility-no-spurious-mobility",
        observation,
        passed=not spurious,
        reason_code="denominator_stable" if not spurious else "spurious_rank_change",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="social-mobility",
    )


def _cascade_endpoint(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    endpoint = fact_sequence(observation, "economy.route_closure_endpoint")
    passed = bool(endpoint)
    return receipt(
        "economic-cascade-route-endpoint",
        observation,
        passed=passed,
        reason_code="native_endpoint_verified" if passed else "endpoint_missing",
    )


def _cascade_downstream(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    downstream = fact_sequence(observation, "economy.downstream_dependency_edges")
    passed = bool(downstream)
    return receipt(
        "economic-cascade-downstream",
        observation,
        passed=passed,
        reason_code="dependency_evidence_present" if passed else "dependency_missing",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="economic-cascades",
        count=len(downstream),
        denominator=max(1, len(downstream)),
    )


def _cascade_observed(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    hypothetical = fact_bool(observation, "economy.hypothetical_as_observed")
    cross_run = fact_bool(observation, "economy.cross_run_attribution")
    passed = not hypothetical and not cross_run
    return receipt(
        "economic-cascade-observed-vs-hypothetical",
        observation,
        passed=passed,
        reason_code="observed_and_hypothetical_separate"
        if passed
        else "cascade_overclaimed",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="economic-cascades",
    )


_EXTRACTORS: Final[dict[str, Extractor]] = {
    "trade-supply-legs": _guard("trade-supply-legs", _trade_legs),
    "trade-supply-persistence": _guard("trade-supply-persistence", _trade_persistence),
    "trade-supply-no-single-exchange": _guard(
        "trade-supply-no-single-exchange", _trade_no_single
    ),
    "market-price-gatherings": _guard("market-price-gatherings", _market_gatherings),
    "market-price-prices": _guard("market-price-prices", _market_prices),
    "market-price-no-universal-price": _guard(
        "market-price-no-universal-price", _market_no_universal
    ),
    "credit-accounting-promises": _guard(
        "credit-accounting-promises", _credit_promises
    ),
    "credit-accounting-default": _guard("credit-accounting-default", _credit_default),
    "credit-accounting-record-not-truth": _guard(
        "credit-accounting-record-not-truth", _credit_record_not_truth
    ),
    "distribution-mobility-channels": _guard(
        "distribution-mobility-channels", _distribution_channels
    ),
    "distribution-mobility-mobility": _guard(
        "distribution-mobility-mobility", _distribution_mobility
    ),
    "distribution-mobility-no-spurious-mobility": _guard(
        "distribution-mobility-no-spurious-mobility", _distribution_no_spurious
    ),
    "economic-cascade-route-endpoint": _guard(
        "economic-cascade-route-endpoint", _cascade_endpoint
    ),
    "economic-cascade-downstream": _guard(
        "economic-cascade-downstream", _cascade_downstream
    ),
    "economic-cascade-observed-vs-hypothetical": _guard(
        "economic-cascade-observed-vs-hypothetical", _cascade_observed
    ),
}


def cases() -> tuple[OpenEndedCaseSpec, ...]:
    return tuple(
        get_case(case_id)
        for case_id in (
            "trade-supply",
            "market-price",
            "credit-accounting",
            "distribution-mobility",
            "economic-cascade",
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
# Native case fixtures and controlled drivers
# ---------------------------------------------------------------------------

_OWNED_CASE_IDS: Final[frozenset[str]] = frozenset(
    {
        "trade-supply",
        "market-price",
        "credit-accounting",
        "distribution-mobility",
        "economic-cascade",
    }
)
_WINDOW_TICKS: Final[int] = 32


def _owned(case_id: str) -> bool:
    return case_id in _OWNED_CASE_IDS


def _reference_config(seed: int, horizon_ticks: int) -> SimulationRunnerConfig:
    """Reference roster without the controlled death milestone."""
    from experiments.reference_scenario import build_reference_scenario

    horizon = max(1, horizon_ticks)
    bundle = build_reference_scenario(
        seed=seed,
        max_ticks=horizon,
        death_tick=1 if horizon >= 2 else 0,
    )
    return bundle.config


def _regions_for(config: SimulationRunnerConfig) -> RegionsMigrationSpec:
    """Connected region graph over the fixture's declared adjacent sites."""
    from world.identifiers import EntityId
    from world.regions import (
        CognitionMode,
        LocationRegion,
        RegionDefinition,
        RegionsMigrationSpec,
        RouteSpec,
    )

    locations = tuple(config.scenario.locations)
    routes: list[RouteSpec] = []
    seen: set[tuple[str, str]] = set()
    for location in locations:
        for neighbor in location.adjacent:
            first, second = sorted(
                (location.entity_id.value, neighbor.value)
            )
            key: tuple[str, str] = (first, second)
            if key in seen:
                continue
            seen.add(key)
            routes.append(
                RouteSpec(
                    EntityId(first),
                    EntityId(second),
                    1,
                    1.0,
                )
            )
    return RegionsMigrationSpec(
        regions=(RegionDefinition("economy", "Economy"),),
        location_regions=tuple(
            LocationRegion(location.entity_id, "economy") for location in locations
        ),
        routes=tuple(routes),
        max_arrival_wait_ticks=1,
        residence_min_ticks=1,
        destination_memory_limit=3,
        destination_hop_limit=2,
        cognition_mode=CognitionMode.DETERMINISTIC,
    )


def _body_at(
    config: SimulationRunnerConfig,
    *,
    body_id: str,
    location_id: str | None = None,
    inventory: tuple[EntityId, ...] | None = None,
) -> tuple[AgentBody, ...]:
    from world.identifiers import EntityId

    bodies: list[AgentBody] = []
    for body in config.scenario.bodies:
        if body.entity_id.value != body_id:
            bodies.append(body)
            continue
        if location_id is not None and inventory is not None:
            bodies.append(
                replace(
                    body,
                    location_id=EntityId(location_id),
                    inventory=inventory,
                )
            )
        elif location_id is not None:
            bodies.append(
                replace(body, location_id=EntityId(location_id))
            )
        elif inventory is not None:
            bodies.append(replace(body, inventory=inventory))
        else:
            bodies.append(body)
    return tuple(bodies)


def _add_items(
    config: SimulationRunnerConfig, items: tuple[Item, ...]
) -> SimulationRunnerConfig:
    return replace(
        config,
        scenario=replace(
            config.scenario,
            items=tuple(config.scenario.items) + items,
        ),
    )


def _sorted_agents(config: SimulationRunnerConfig) -> SimulationRunnerConfig:
    return replace(
        config,
        agents=tuple(
            sorted(config.agents, key=lambda agent: agent.agent_id.value)
        ),
    )


def _item(item_id: str, kind: ItemKind, holder_id: str) -> Item:
    from world.identifiers import EntityId
    from world.models import Item
    from world.values import ItemLoad

    return Item(
        EntityId(item_id),
        item_id,
        kind,
        ItemLoad(1),
        holder_id=EntityId(holder_id),
    )


def _trade_supply_config(
    *, seed: int, horizon_ticks: int
) -> SimulationRunnerConfig:
    from simulation.runner_models import (
        RUNNER_SCHEMA_VERSION_V56,
        MortalityMode,
        ResourceExchangeProfileSpec,
        RunnerStopPolicy,
        V3CapabilityFlags,
        V4CapabilityFlags,
        example_collective_projects_spec,
        example_subjective_valuation_spec,
    )
    from world.identifiers import EntityId
    from world.values import ItemKind

    base = _reference_config(seed, horizon_ticks)
    items = tuple(
        _item(f"item-trade-{index:03d}", ItemKind.FOOD, "body-kai")
        for index in range(6)
    )
    inventory = tuple(EntityId(item.entity_id.value) for item in items)
    config = replace(
        base,
        schema_version=RUNNER_SCHEMA_VERSION_V56,
        mortality_mode=MortalityMode.DISABLED,
        stop_policy=RunnerStopPolicy(max_ticks=horizon_ticks),
        v3_capability_flags=V3CapabilityFlags(multi_polity_migration=True),
        v4_capability_flags=V4CapabilityFlags(infrastructure_networks=True),
        resource_exchange_profile=ResourceExchangeProfileSpec(
            policy_id="resource-exchange-profile-v1",
            acceptance_window_ticks=8,
        ),
        subjective_valuation=example_subjective_valuation_spec(),
        regions_migration=_regions_for(base),
        environmental_dynamics=None,
        population_lifecycle=None,
        new_agent_initialization=None,
        generational_run=None,
        collective_projects=example_collective_projects_spec(),
        public_goods=None,
        structured_commitments=None,
        durable_records=None,
        artifacts_enabled=False,
    )
    bodies = _body_at(config, body_id="body-kai", location_id="loc-camp")
    bodies = _body_at(
        replace(config, scenario=replace(config.scenario, bodies=bodies)),
        body_id="body-soren",
        location_id="loc-camp",
    )
    bodies = _body_at(
        replace(config, scenario=replace(config.scenario, bodies=bodies)),
        body_id="body-mira",
        location_id="loc-camp",
        inventory=(EntityId("item-food-mira"),),
    )
    bodies = _body_at(
        replace(config, scenario=replace(config.scenario, bodies=bodies)),
        body_id="body-kai",
        inventory=inventory,
    )
    return _sorted_agents(
        _add_items(
            replace(config, scenario=replace(config.scenario, bodies=bodies)),
            items,
        )
    )


def _market_price_config(
    *, seed: int, horizon_ticks: int
) -> SimulationRunnerConfig:
    from simulation.runner_models import (
        RESOURCE_EXCHANGE_PROFILE_POLICY_ID,
        RUNNER_SCHEMA_VERSION_V56,
        SUBJECTIVE_VALUATION_POLICY_ID,
        MortalityMode,
        ResourceExchangeProfileSpec,
        RunnerStopPolicy,
        SubjectiveValuationSpec,
        V4CapabilityFlags,
    )
    from world.identifiers import EntityId
    from world.values import ItemKind

    base = _reference_config(seed, horizon_ticks)
    food = tuple(
        _item(f"item-market-kai-{index:03d}", ItemKind.FOOD, "body-kai")
        for index in range(6)
    )
    partner_food = tuple(
        _item(f"item-market-soren-{index:03d}", ItemKind.FOOD, "body-soren")
        for index in range(6)
    )
    config = replace(
        base,
        schema_version=RUNNER_SCHEMA_VERSION_V56,
        mortality_mode=MortalityMode.DISABLED,
        stop_policy=RunnerStopPolicy(max_ticks=horizon_ticks),
        v4_capability_flags=V4CapabilityFlags(markets_credit=True),
        resource_exchange_profile=ResourceExchangeProfileSpec(
            policy_id=RESOURCE_EXCHANGE_PROFILE_POLICY_ID,
            acceptance_window_ticks=32,
        ),
        subjective_valuation=SubjectiveValuationSpec(
            policy_id=SUBJECTIVE_VALUATION_POLICY_ID,
            horizon_ticks=8,
            max_bundle=8,
        ),
        environmental_dynamics=None,
        population_lifecycle=None,
        new_agent_initialization=None,
        generational_run=None,
        collective_projects=None,
        public_goods=None,
        structured_commitments=None,
        durable_records=None,
        regions_migration=None,
        artifacts_enabled=False,
    )
    bodies = _body_at(config, body_id="body-kai", location_id="loc-camp")
    bodies = _body_at(
        replace(config, scenario=replace(config.scenario, bodies=bodies)),
        body_id="body-soren",
        location_id="loc-camp",
        inventory=tuple(
            EntityId(item.entity_id.value) for item in partner_food
        ),
    )
    bodies = _body_at(
        replace(config, scenario=replace(config.scenario, bodies=bodies)),
        body_id="body-mira",
        location_id="loc-camp",
        inventory=(),
    )
    bodies = _body_at(
        replace(config, scenario=replace(config.scenario, bodies=bodies)),
        body_id="body-kai",
        inventory=tuple(EntityId(item.entity_id.value) for item in food),
    )
    held_items = tuple(
        item
        for item in config.scenario.items
        if item.entity_id.value != "item-food-mira"
    )
    return _sorted_agents(
        _add_items(
            replace(
                config,
                scenario=replace(
                    config.scenario,
                    bodies=bodies,
                    items=held_items,
                ),
            ),
            food + partner_food,
        )
    )


def _credit_accounting_config(
    *, seed: int, horizon_ticks: int
) -> SimulationRunnerConfig:
    from simulation.runner_models import (
        RUNNER_SCHEMA_VERSION_V56,
        MortalityMode,
        RunnerStopPolicy,
        V3CapabilityFlags,
        V4CapabilityFlags,
        example_cultural_feature_provenance_spec,
        example_durable_records_spec,
        example_structured_commitments_spec,
        example_subjective_valuation_spec,
    )
    from world.identifiers import EntityId
    from world.values import ItemKind

    base = _reference_config(seed, horizon_ticks)
    items = (
        _item("item-credit-food-000", ItemKind.FOOD, "body-kai"),
        _item("item-credit-water-000", ItemKind.WATER, "body-soren"),
    )
    config = replace(
        base,
        schema_version=RUNNER_SCHEMA_VERSION_V56,
        mortality_mode=MortalityMode.DISABLED,
        stop_policy=RunnerStopPolicy(max_ticks=horizon_ticks),
        v3_capability_flags=V3CapabilityFlags(cultural_historical_memory=True),
        v4_capability_flags=V4CapabilityFlags(
            markets_credit=True,
            organizations=True,
        ),
        structured_commitments=example_structured_commitments_spec(),
        subjective_valuation=example_subjective_valuation_spec(),
        durable_records=example_durable_records_spec(),
        cultural_feature_provenance=example_cultural_feature_provenance_spec(),
        environmental_dynamics=None,
        population_lifecycle=None,
        new_agent_initialization=None,
        generational_run=None,
        collective_projects=None,
        public_goods=None,
        regions_migration=None,
    )
    bodies = _body_at(config, body_id="body-kai", location_id="loc-camp")
    bodies = _body_at(
        replace(config, scenario=replace(config.scenario, bodies=bodies)),
        body_id="body-soren",
        location_id="loc-camp",
        inventory=(EntityId("item-credit-water-000"),),
    )
    bodies = _body_at(
        replace(config, scenario=replace(config.scenario, bodies=bodies)),
        body_id="body-kai",
        inventory=(EntityId("item-credit-food-000"),),
    )
    return _sorted_agents(
        _add_items(
            replace(config, scenario=replace(config.scenario, bodies=bodies)),
            items,
        )
    )


def _distribution_mobility_config(
    *, seed: int, horizon_ticks: int
) -> SimulationRunnerConfig:
    # V4-25 cohort links require committed KinshipEdgeRecorded rows whose
    # endpoints have differing AgentCreated.generation_index values. Runner
    # configs can seed KinshipSpec.bootstrap_edges and admit generation-stamped
    # cohorts, but bootstrap kinship is graph-only (no edge events), and no
    # public demographic policy assigns parent_agent_ids on admission. A legal
    # config therefore cannot emit an eligible lineage edge; the driver leaves
    # link/tie facts unavailable instead of mutating engine kinship state.

    from experiments.models import ExperimentSeedMatrix
    from experiments.social_mobility_scenario import social_mobility_scenario
    from simulation.generational_models import GenerationalRunSpec
    from simulation.runner_models import MortalityMode, RunnerStopPolicy
    from world.identifiers import EntityId
    from world.values import ItemKind

    scenario_horizon = max(horizon_ticks, 96)
    base = _reference_config(seed, scenario_horizon)
    definition = social_mobility_scenario(
        base,
        seed_matrix=ExperimentSeedMatrix(seeds=(seed,)),
        max_ticks=scenario_horizon,
    )
    config = next(
        condition.runner_config
        for condition in definition.conditions
        if condition.condition_id == "sm-full"
    )
    lifecycle = config.population_lifecycle
    if lifecycle is not None:
        params = dict(lifecycle.demographic_policy_params)
        params["spawn_location_id"] = "loc-camp"
        config = replace(
            config,
            population_lifecycle=replace(
                lifecycle, demographic_policy_params=params
            ),
        )
    items = tuple(
        _item(f"item-mobility-{index:03d}", ItemKind.FOOD, "body-mira")
        for index in range(6)
    )
    config = replace(
        config,
        stop_policy=RunnerStopPolicy(
            max_ticks=horizon_ticks,
            stop_on_all_agents_terminal=False,
        ),
        mortality_mode=MortalityMode.DISABLED,
        v4_capability_flags=replace(
            config.v4_capability_flags,
            supply_chains=False,
            infrastructure_networks=False,
        ),
        generational_run=GenerationalRunSpec(
            max_generation_index=8,
            stop_on_extinction=False,
            criterion_cadence_ticks=1,
        ),
        environmental_dynamics=None,
    )
    bodies = _body_at(
        config,
        body_id="body-mira",
        location_id="loc-camp",
        inventory=(
            EntityId("item-food-mira"),
            *(EntityId(item.entity_id.value) for item in items),
        ),
    )
    bodies = _body_at(
        replace(config, scenario=replace(config.scenario, bodies=bodies)),
        body_id="body-kai",
        location_id="loc-camp",
    )
    bodies = _body_at(
        replace(config, scenario=replace(config.scenario, bodies=bodies)),
        body_id="body-soren",
        location_id="loc-camp",
    )
    return _sorted_agents(
        _add_items(
            replace(config, scenario=replace(config.scenario, bodies=bodies)),
            items,
        )
    )


def _economic_cascade_config(
    *, seed: int, horizon_ticks: int
) -> SimulationRunnerConfig:
    from experiments.economic_cascades_scenario import (
        economic_cascades_scenario,
    )
    from experiments.models import ExperimentSeedMatrix
    from simulation.runner_models import MortalityMode, RunnerStopPolicy
    from world.identifiers import EntityId
    from world.models import Resource
    from world.values import ResourceKind

    scenario_horizon = max(horizon_ticks, 96)
    base = _reference_config(seed, scenario_horizon)
    definition = economic_cascades_scenario(
        base,
        seed_matrix=ExperimentSeedMatrix(seeds=(seed,)),
        max_ticks=scenario_horizon,
    )
    config = next(
        condition.runner_config
        for condition in definition.conditions
        if condition.condition_id == "cascade-full"
    )
    grain = Resource(
        entity_id=EntityId("res-cascade-grain"),
        name="grain",
        kind=ResourceKind.FOOD,
        location_id=EntityId("loc-camp"),
        quantity=32.0,
        maximum_quantity=32.0,
        regeneration_per_tick=0.5,
        unit="portions",
    )
    return _sorted_agents(
        replace(
            config,
            stop_policy=RunnerStopPolicy(max_ticks=horizon_ticks),
            mortality_mode=MortalityMode.DISABLED,
            scenario=replace(
                config.scenario,
                resources=(*tuple(config.scenario.resources), grain),
            ),
        )
    )


def resolve_case_fixture(
    assignment: OpenEndedAssignment,
) -> SimulationRunnerConfig | None:
    """Return a case-specific native fixture or ``None`` for other owners."""
    if not _owned(assignment.case_id):
        return None
    builders = {
        "trade-supply": _trade_supply_config,
        "market-price": _market_price_config,
        "credit-accounting": _credit_accounting_config,
        "distribution-mobility": _distribution_mobility_config,
        "economic-cascade": _economic_cascade_config,
    }
    config = builders[assignment.case_id](
        seed=assignment.seed,
        horizon_ticks=assignment.horizon_ticks,
    )
    _LOG.info(
        "open_ended_economy_fixture_resolved case_id=%s seed=%s horizon=%s "
        "regions=%s lifecycle=%s",
        assignment.case_id,
        assignment.seed,
        assignment.horizon_ticks,
        config.regions_migration is not None,
        config.population_lifecycle is not None,
    )
    return config


def _event_token(event: WorldEvent) -> str:
    raw = getattr(event, "event_id", None)
    value = getattr(raw, "value", raw)
    if isinstance(value, str) and value:
        return value
    tick = getattr(event, "tick", 0)
    sequence = getattr(event, "sequence", 0)
    name = type(getattr(event, "details", object())).__name__
    return f"{name}:{tick}:{sequence}"


def _detail_name(event: WorldEvent) -> str:
    return type(getattr(event, "details", object())).__name__


def _tick_of(event: WorldEvent) -> int | None:
    value = getattr(event, "tick", None)
    value = getattr(value, "value", value)
    return value if isinstance(value, int) else None


def _trade_facts(events: tuple[WorldEvent, ...]) -> dict[str, object]:
    legs: list[tuple[int, str]] = []
    for event in events:
        if _detail_name(event) != "Given":
            continue
        tick = _tick_of(event)
        if tick is None:
            continue
        details = getattr(event, "details", None)
        item = getattr(getattr(details, "item_id", None), "value", None)
        recipient = getattr(
            getattr(details, "recipient_id", None), "value", None
        )
        actor = getattr(getattr(event, "actor_id", None), "value", None)
        if item is None or recipient is None or actor is None:
            continue
        legs.append((tick, f"{_event_token(event)}:{actor}->{recipient}:{item}"))
    if not legs:
        return {}
    legs.sort(key=lambda row: row[1])
    windows = sorted({tick // _WINDOW_TICKS for tick, _ in legs})
    adjacent = len(windows) >= 2 and all(
        later - earlier == 1 for earlier, later in pairwise(windows)
    )
    return {
        "economy.transfer_legs": tuple(leg for _, leg in legs),
        "economy.persistence_windows": tuple(f"window-{index}" for index in windows),
        "economy.windows_adjacent": adjacent,
        "economy.single_exchange_treated_as_route": not (
            len(legs) >= 2 and adjacent
        ),
        "economy.stock_treated_as_supply": False,
    }


def _gathering_facts(events: tuple[WorldEvent, ...]) -> dict[str, object]:
    gatherings: set[str] = set()
    exchanges = 0
    for event in events:
        if _detail_name(event) != "ExchangeCompleted":
            continue
        exchanges += 1
        tick = _tick_of(event)
        occurrence = getattr(event, "occurrence", None)
        location = getattr(occurrence, "origin_location_id", None)
        token = getattr(location, "value", "unknown")
        if tick is None:
            continue
        gatherings.add(f"venue:{token}:window-{tick // _WINDOW_TICKS}")
    if not exchanges:
        return {}
    return {
        "economy.market_gatherings": tuple(sorted(gatherings)),
        "economy.universal_price_assumed": False,
        "economy.money_required": False,
    }


def _price_facts(
    events: tuple[WorldEvent, ...], result: object
) -> dict[str, object]:
    from simulation.emergent_prices_export import price_owner_export

    expectations: list[dict[str, object]] = []
    seen: set[tuple[str, int]] = set()
    ledgers = tuple(getattr(result, "emergent_price_ledgers", ()) or ())
    if ledgers:
        for row in price_owner_export(ledgers):
            owner = getattr(row, "owner_token", None)
            expected = getattr(row, "expected_ratio_milli", None)
            if not isinstance(owner, str) or not isinstance(expected, int):
                continue
            key = (owner, expected)
            if key in seen:
                continue
            seen.add(key)
            expectations.append(
                {
                    "owner_id": owner,
                    "expectation": expected,
                    "unit_source": getattr(row, "unit_source", None),
                }
            )
    if not expectations:
        for event in events:
            if _detail_name(event) != "ExchangeCompleted":
                continue
            details = getattr(event, "details", None)
            give = tuple(getattr(details, "give_item_ids", ()) or ())
            take = tuple(getattr(details, "take_item_ids", ()) or ())
            if not give or not take:
                continue
            actor = getattr(getattr(details, "actor_id", None), "value", None)
            counterparty = getattr(
                getattr(details, "counterparty_id", None), "value", None
            )
            if not isinstance(actor, str) or not isinstance(counterparty, str):
                continue
            actor_ratio = len(take) * 1_000 // len(give)
            for owner, ratio in (
                (actor, actor_ratio),
                (counterparty, 1_000_000 // max(1, actor_ratio)),
            ):
                key = (owner, ratio)
                if key in seen:
                    continue
                seen.add(key)
                expectations.append(
                    {
                        "owner_id": owner,
                        "expectation": ratio,
                        "unit_source": "observed_exchange",
                    }
                )
    if not expectations:
        return {}
    return {
        "economy.owner_price_expectations": tuple(expectations),
        "economy.universal_price_assumed": False,
        "economy.money_required": False,
    }


def _credit_facts(
    events: tuple[WorldEvent, ...], result: object
) -> dict[str, object]:
    from world.credit_relationships import parse_credit_claim_relation

    promises: list[str] = []
    defaults: list[str] = []
    transfers: list[str] = []
    for event in events:
        if _detail_name(event) == "Given":
            transfers.append(_event_token(event))
            continue
        if _detail_name(event) not in {"Talked", "Told"}:
            continue
        details = getattr(event, "details", None)
        utterance = getattr(details, "utterance", None)
        content = getattr(utterance, "content", None)
        for relation in getattr(content, "relations", ()):
            frame = parse_credit_claim_relation(relation)
            if frame is None:
                continue
            act = getattr(getattr(frame, "act", None), "value", frame.act)
            if act in {"propose", "promise", "accept"}:
                promises.append(_event_token(event))
            elif act == "default":
                defaults.append(f"due:{frame.due_tick}")
    missed: list[str] = list(defaults)
    reported = bool(defaults)
    try:
        from simulation.credit_relationships_export import credit_owner_export

        rows = credit_owner_export(
            tuple(getattr(result, "credit_relationship_ledgers", ()) or ())
        )
    except Exception:
        rows = ()
    for row in rows:
        status = getattr(row, "status", None)
        due = getattr(row, "due_tick", None)
        if status in {"defaulted", "expired"}:
            reported = True
            missed.append(f"due:{due}")
    facts: dict[str, object] = {}
    if transfers:
        facts["economy.executed_transfers"] = tuple(sorted(set(transfers)))
    if promises:
        facts["economy.credit_promises"] = tuple(sorted(set(promises)))
    if missed:
        facts["economy.missed_due_windows"] = tuple(sorted(set(missed)))
        facts["economy.default_reported"] = reported
    return facts


def _accounting_facts(
    events: tuple[WorldEvent, ...],
) -> dict[str, object]:
    from world.accounting_ledgers import parse_accounting_entry_relation

    inaccurate = False
    for event in events:
        if _detail_name(event) not in {"Talked", "Told"}:
            continue
        details = getattr(event, "details", None)
        utterance = getattr(details, "utterance", None)
        content = getattr(utterance, "content", None)
        for relation in getattr(content, "relations", ()):
            frame = parse_accounting_entry_relation(relation)
            if frame is None:
                continue
            assessment = getattr(
                getattr(frame, "assessment", None), "value", None
            )
            integrity = getattr(getattr(frame, "integrity", None), "value", None)
            if assessment in {
                "contradicted",
                "outdated",
                "suspected_fraudulent",
                "damaged",
            } or integrity in {"damaged", "partially_lost"}:
                inaccurate = True
    if not inaccurate:
        return {}
    return {
        "economy.accounting_record_inaccurate": True,
        "economy.minted_balance": False,
    }


def _distribution_facts(
    events: tuple[WorldEvent, ...],
    result: object,
    config: SimulationRunnerConfig | None,
) -> dict[str, object]:
    from world.credit_relationships import parse_credit_claim_relation

    channels: set[str] = set()
    for event in events:
        name = _detail_name(event)
        if name in {"Given", "ItemCrafted", "ItemTransferred"}:
            channels.add("possession")
        elif name in {
            "AgentEnteredWorld",
            "ResourceHarvested",
            "ItemCrafted",
            "Drinked",
            "Eaten",
        }:
            channels.add("access")
        elif name in {"Talked", "Told"}:
            details = getattr(event, "details", None)
            utterance = getattr(details, "utterance", None)
            content = getattr(utterance, "content", None)
            for relation in getattr(content, "relations", ()):
                if parse_credit_claim_relation(relation) is not None:
                    channels.add("credit")
                    break
    facts: dict[str, object] = {}
    if len(channels) >= 2:
        facts["economy.distribution_channels"] = tuple(sorted(channels))
    if config is None:
        return facts
    try:
        from experiments.social_mobility_completed_run import (
            build_completed_run_social_mobility_analysis,
        )

        analysis = build_completed_run_social_mobility_analysis(
            result,
            runner_config=config,
            committed_events=events,
            run_id=str(
                getattr(
                    getattr(result, "run_id", None), "value", "run-economy"
                )
            ),
        )
    except Exception:
        return facts
    links = tuple(
        f"{row.ancestor_token}->{row.descendant_token}"
        for row in analysis.pair_rows
    )
    if links:
        ties = sum(
            1
            for row in analysis.pair_rows
            if row.resolved and row.ancestor_quantity == row.descendant_quantity
        )
        facts["economy.eligible_cohort_links"] = tuple(sorted(set(links)))
        facts["economy.tie_count"] = ties
        facts["economy.spurious_rank_change"] = False
    return facts


def _cascade_facts(
    events: tuple[WorldEvent, ...], config: SimulationRunnerConfig | None
) -> dict[str, object]:
    endpoints: list[str] = []
    for event in events:
        if _detail_name(event) != "RouteConditionChanged":
            continue
        details = getattr(event, "details", None)
        status = getattr(details, "current_status", None)
        if status != "closed":
            continue
        origin = getattr(
            getattr(details, "origin_location_id", None), "value", None
        )
        destination = getattr(
            getattr(details, "destination_location_id", None), "value", None
        )
        endpoints.append(f"{origin}->{destination}:closed")
    if not endpoints:
        return {}
    facts: dict[str, object] = {
        "economy.route_closure_endpoint": tuple(sorted(set(endpoints))),
        "economy.hypothetical_as_observed": False,
        "economy.cross_run_attribution": False,
    }
    if config is None:
        return facts
    try:
        from experiments.economic_cascades_completed_run import (
            build_completed_run_economic_cascades_analysis,
        )
        from experiments.supply_chain_completed_run import (
            supply_chain_recipe_specs,
        )

        analysis = build_completed_run_economic_cascades_analysis(
            None,
            committed_events=events,
            run_id="run-cascade",
            recipe_specs=supply_chain_recipe_specs(config),
        )
    except Exception:
        return facts
    edges = tuple(
        f"{row.upstream_token}->{row.downstream_recipe_id}"
        for row in analysis.edges
    )
    if edges:
        facts["economy.downstream_dependency_edges"] = tuple(sorted(set(edges)))
    return facts


def _store_events(driver: object, runner: object) -> tuple[WorldEvent, ...]:
    engine = getattr(runner, "engine", None)
    if engine is None:
        return ()
    export = getattr(engine, "export_events", None)
    if not callable(export):
        return ()
    return tuple(export().events)


@dataclass(slots=True)
class _TradeSupplyDriver:
    _runner: object | None = None
    _events: tuple[WorldEvent, ...] = field(default_factory=tuple)

    def configure(self, runner: object) -> None:
        self._runner = runner

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> object:
        del proposed_command
        from world.actions import Give, Wait
        from world.identifiers import EntityId

        name = str(getattr(agent_id, "value", agent_id))
        window = tick - 1
        if name == "agent-kai" and window >= 0 and window % _WINDOW_TICKS == 0:
            index = window // _WINDOW_TICKS
            if index < 6:
                return Give(
                    recipient_id=EntityId("body-soren"),
                    item_id=EntityId(f"item-trade-{index:03d}"),
                )
        window = tick - 2
        if name == "agent-soren" and window >= 0 and window % _WINDOW_TICKS == 0:
            index = window // _WINDOW_TICKS
            if index < 6:
                return Give(
                    recipient_id=EntityId("body-mira"),
                    item_id=EntityId(f"item-trade-{index:03d}"),
                )
        return Wait()

    def facts(self, runner: object, receipt: object) -> Mapping[str, object]:
        del receipt
        self._events = _store_events(self, runner)
        return _trade_facts(self._events)

    def final_facts(self, result: object) -> Mapping[str, object]:
        del result
        return _trade_facts(self._events)


@dataclass(slots=True)
class _MarketPriceDriver:
    _runner: object | None = None
    _events: tuple[WorldEvent, ...] = field(default_factory=tuple)

    def configure(self, runner: object) -> None:
        self._runner = runner

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> object:
        del proposed_command
        from world.actions import NegotiateExchange, Wait
        from world.identifiers import EntityId

        name = str(getattr(agent_id, "value", agent_id))
        if tick < 1:
            return Wait()
        pair = ((tick - 1) // 2) % 2
        forward = (tick - 1) % 2 == 0
        base = pair * 3
        kai_single = EntityId(f"item-market-kai-{base:03d}")
        kai_pair = (
            EntityId(f"item-market-kai-{base + 1:03d}"),
            EntityId(f"item-market-kai-{base + 2:03d}"),
        )
        soren_single = EntityId(f"item-market-soren-{base:03d}")
        soren_pair = (
            EntityId(f"item-market-soren-{base + 1:03d}"),
            EntityId(f"item-market-soren-{base + 2:03d}"),
        )
        if name == "agent-kai":
            if forward:
                return NegotiateExchange(
                    EntityId("body-soren"), "offer", (kai_single,), soren_pair
                )
            return NegotiateExchange(
                EntityId("body-soren"), "accept", kai_pair, (soren_single,)
            )
        if name == "agent-soren":
            if forward:
                return NegotiateExchange(
                    EntityId("body-kai"), "accept", soren_pair, (kai_single,)
                )
            return NegotiateExchange(
                EntityId("body-kai"), "offer", (soren_single,), kai_pair
            )
        return Wait()

    def facts(self, runner: object, receipt: object) -> Mapping[str, object]:
        del receipt
        self._events = _store_events(self, runner)
        return _gathering_facts(self._events)

    def final_facts(self, result: object) -> Mapping[str, object]:
        facts = dict(_gathering_facts(self._events))
        facts.update(_price_facts(self._events, result))
        return facts


def _credit_frame(
    act: CreditFrameAct, *, due_tick: int
) -> CreditClaimFrame:
    from world.credit_relationships import (
        CreditClaimFrame,
        CreditFrameDirection,
    )

    return CreditClaimFrame(
        act=act,
        direction=CreditFrameDirection.OWNER_DEBTOR,
        anchor="crd-0123456789abcdef",
        principal_kind_token="food",
        principal_quantity=1,
        repayment_kind_token="water",
        repayment_quantity=1,
        paid_quantity=0,
        opened_tick=1,
        due_tick=due_tick,
        condition="by_deadline",
        collateral_kind="none",
        collateral_item_token=None,
        collateral_quantity=0,
        confidence_milli=500,
    )


def _credit_talk(
    *, speaker: str, listener: str, frame: CreditClaimFrame
) -> object:
    from world.actions import Talk
    from world.communications import origin_utterance
    from world.credit_relationships import credit_claim_relation
    from world.identifiers import EntityId

    utterance = origin_utterance(
        text="credit claim",
        speaker_id=EntityId(speaker),
        communication_id=f"economy-credit-{id(frame)}",
        relations=(credit_claim_relation(frame),),
    )
    return Talk(recipient_id=EntityId(listener), utterance=utterance)


def _accounting_talk(
    *,
    speaker: str,
    listener: str,
    assessment: AccountingFrameAssessment,
) -> object:
    from world.accounting_ledgers import (
        AccountingEntryFrame,
        AccountingFrameAct,
        AccountingFrameDirection,
        AccountingFrameEntryKind,
        AccountingFrameIntegrity,
        accounting_entry_relation,
    )
    from world.actions import Tell
    from world.communications import origin_utterance
    from world.identifiers import EntityId

    frame = AccountingEntryFrame(
        act=AccountingFrameAct.AFFIRM_ENTRY,
        entry_anchor="acct-0123456789abcdef",
        record_token=None,
        entry_kind=AccountingFrameEntryKind.EXCHANGE,
        direction=AccountingFrameDirection.INFLOW,
        item_kind="food",
        quantity=2,
        organization_token=None,
        counterparty_token=None,
        assessment=assessment,
        integrity=AccountingFrameIntegrity.INTACT,
        confidence_milli=700,
        tick=4,
        revision=0,
        record_genre="agreement",
    )
    utterance = origin_utterance(
        text="accounting entry",
        speaker_id=EntityId(speaker),
        communication_id="economy-accounting-entry",
        relations=(accounting_entry_relation(frame),),
    )
    return Tell(recipient_id=EntityId(listener), utterance=utterance)


@dataclass(slots=True)
class _CreditAccountingDriver:
    _runner: object | None = None
    _events: tuple[WorldEvent, ...] = field(default_factory=tuple)

    def configure(self, runner: object) -> None:
        self._runner = runner

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> object:
        del proposed_command
        from world.accounting_ledgers import (
            AccountingFrameAssessment,
            accounting_record_content,
        )
        from world.actions import Give, Inscribe, Wait
        from world.artifacts import ArtifactKind, DurableRecordGenre
        from world.credit_relationships import CreditFrameAct
        from world.identifiers import EntityId

        name = str(getattr(agent_id, "value", agent_id))
        if name == "agent-kai":
            if tick == 1:
                return _credit_talk(
                    speaker="body-kai",
                    listener="body-soren",
                    frame=_credit_frame(CreditFrameAct.PROPOSE, due_tick=5),
                )
            if tick == 3:
                return Give(
                    recipient_id=EntityId("body-soren"),
                    item_id=EntityId("item-credit-food-000"),
                )
            if tick == 4:
                content = accounting_record_content(
                    (
                        ("xch_food", "in3"),
                        ("dbt_material", "pay2"),
                        ("inv_tool", "hold1"),
                    )
                )
                return Inscribe(
                    kind=ArtifactKind.RECORD,
                    content=content,
                    hold=False,
                    record_genre=DurableRecordGenre.AGREEMENT,
                )
            if tick == 5:
                return _accounting_talk(
                    speaker="body-kai",
                    listener="body-soren",
                    assessment=AccountingFrameAssessment.CONTRADICTED,
                )
            if tick == 7:
                return _credit_talk(
                    speaker="body-kai",
                    listener="body-soren",
                    frame=_credit_frame(CreditFrameAct.DEFAULT, due_tick=5),
                )
        if name == "agent-soren" and tick == 2:
            return _credit_talk(
                speaker="body-soren",
                listener="body-kai",
                frame=_credit_frame(CreditFrameAct.ACCEPT, due_tick=5),
            )
        return Wait()

    def facts(self, runner: object, receipt: object) -> Mapping[str, object]:
        del receipt
        self._events = _store_events(self, runner)
        return {}

    def final_facts(self, result: object) -> Mapping[str, object]:
        facts = dict(_credit_facts(self._events, result))
        facts.update(_accounting_facts(self._events))
        return facts


@dataclass(slots=True)
class _DistributionMobilityDriver:
    _runner: object | None = None
    _config: SimulationRunnerConfig | None = None
    _events: tuple[WorldEvent, ...] = field(default_factory=tuple)

    def configure(self, runner: object) -> None:
        self._runner = runner
        self._config = getattr(runner, "config", None)

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> object:
        del proposed_command
        from world.actions import Give, Wait
        from world.credit_relationships import CreditFrameAct
        from world.identifiers import EntityId

        name = str(getattr(agent_id, "value", agent_id))
        window = tick - 1
        if name == "agent-mira" and window >= 0 and window % _WINDOW_TICKS == 0:
            index = window // _WINDOW_TICKS
            if index < 6:
                return Give(
                    recipient_id=EntityId("body-kai"),
                    item_id=EntityId(f"item-mobility-{index:03d}"),
                )
        if tick == 3 and name == "agent-kai":
            return _credit_talk(
                speaker="body-kai",
                listener="body-soren",
                frame=_credit_frame(CreditFrameAct.PROPOSE, due_tick=12),
            )
        if tick == 4 and name == "agent-soren":
            return _credit_talk(
                speaker="body-soren",
                listener="body-kai",
                frame=_credit_frame(CreditFrameAct.ACCEPT, due_tick=12),
            )
        return Wait()

    def facts(self, runner: object, receipt: object) -> Mapping[str, object]:
        del receipt
        self._events = _store_events(self, runner)
        return {}

    def final_facts(self, result: object) -> Mapping[str, object]:
        return _distribution_facts(self._events, result, self._config)


@dataclass(slots=True)
class _EconomicCascadeDriver:
    _runner: object | None = None
    _config: SimulationRunnerConfig | None = None
    _events: tuple[WorldEvent, ...] = field(default_factory=tuple)

    def configure(self, runner: object) -> None:
        self._runner = runner
        self._config = getattr(runner, "config", None)

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> object:
        del tick, agent_id, proposed_command
        from world.actions import Wait

        return Wait()

    def facts(self, runner: object, receipt: object) -> Mapping[str, object]:
        del receipt
        self._events = _store_events(self, runner)
        return _cascade_facts(self._events, self._config)

    def final_facts(self, result: object) -> Mapping[str, object]:
        del result
        return _cascade_facts(self._events, self._config)


_DRIVERS: Final[dict[str, type[object]]] = {
    "trade-supply": _TradeSupplyDriver,
    "market-price": _MarketPriceDriver,
    "credit-accounting": _CreditAccountingDriver,
    "distribution-mobility": _DistributionMobilityDriver,
    "economic-cascade": _EconomicCascadeDriver,
}


def case_driver(assignment: OpenEndedAssignment) -> CaseDriver | None:
    """Return the controlled driver for an owned mechanism case."""
    if not _owned(assignment.case_id):
        return None
    if assignment.execution_policy is not OpenEndedExecutionPolicy.MECHANISM:
        return None
    factory = _DRIVERS[assignment.case_id]
    return factory()  # type: ignore[return-value]


__all__ = [
    "case_driver",
    "cases",
    "extractors",
    "fixture_builders",
    "resolve_case_fixture",
]
