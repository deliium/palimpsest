"""Detached V4 replay proof and objective fact extraction."""

from __future__ import annotations

from dataclasses import replace
from types import MappingProxyType, SimpleNamespace
from typing import TypedDict

import pytest

from simulation.clock import Tick
from simulation.engine import WorldEngine
from simulation.models import RunId
from simulation.observer_v4_facts import (
    ObserverV4DiseaseTotalsRow,
    ObserverV4EcologicalRow,
    ObserverV4FactAvailability,
    ObserverV4FactFamily,
    ObserverV4Facts,
    ObserverV4InfrastructureRow,
    ObserverV4ReplaySelection,
    ObserverV4RouteRow,
)
from simulation.replay import scene_at_tick, scene_through_event
from tests.unit.test_observer_replay import (
    RUN_ID,
    observer_replay_service,
)
from world._disease import DiseaseConditionRow, DiseasePhase
from world._ecological_resources import EcologicalStockRow
from world.identifiers import EntityId
from world.travel_network import (
    RouteBlockageCause,
    RouteCondition,
    RouteStatus,
    SeasonalAvailability,
)

pytestmark = pytest.mark.unit


class _Value:
    def __init__(self, value: str) -> None:
        self.value = value


class _ProxyEngine:
    """Minimal state carrier for the engine's detached copy method."""

    def __init__(
        self,
        *,
        infrastructure: object | None = None,
        travel_network: tuple[RouteCondition, ...] = (),
        stocks: dict[EntityId, object] | None = None,
        capacities: dict[EntityId, int] | None = None,
        disease: object | None = None,
        infrastructure_active: bool = True,
        travel_active: bool = True,
    ) -> None:
        resources = {
            stock_id: SimpleNamespace(location_id=EntityId("loc-1"))
            for stock_id in (stocks or {})
        }
        state = SimpleNamespace(
            infrastructure=infrastructure,
            travel_network=travel_network,
            ecological_resources=stocks,
            resources=resources,
            disease_state=disease,
        )
        self._snapshot = SimpleNamespace(world=SimpleNamespace(state=state))
        self._infrastructure_networks_active = infrastructure_active
        self._travel_network_active = travel_active
        self._capacities = capacities

    def detached_ecological_capacities(self) -> object:
        return (
            None
            if self._capacities is None
            else MappingProxyType(self._capacities)
        )

    def _observer_v4_route_key(self, origin_id: str, destination_id: str) -> str:
        return WorldEngine._observer_v4_route_key(origin_id, destination_id)


def _asset() -> object:
    return SimpleNamespace(
        asset_id=EntityId("asset-1"),
        kind=_Value("bridge"),
        status=_Value("operational"),
        integrity=0.75,
        location_id=EntityId("loc-1"),
        endpoint_location_id=EntityId("loc-2"),
    )


def _route() -> RouteCondition:
    return RouteCondition(
        origin_id=EntityId("loc-1"),
        destination_id=EntityId("loc-2"),
        status=RouteStatus.RESTRICTED,
        seasonal_availability=SeasonalAvailability.RESTRICTED,
        blockage_cause=RouteBlockageCause.SEASONAL,
        duration_ticks=3,
        fatigue_cost=4.5,
        capacity=6,
        risk=0.3,
        infrastructure_quality=0.4,
        reason_codes=("season_autumn",),
        as_of_tick=1,
    )


def _facts(proxy: _ProxyEngine, family: ObserverV4FactFamily) -> ObserverV4Facts:
    return WorldEngine.detached_observer_v4_facts(proxy, family)  # type: ignore[arg-type]


def test_infrastructure_facts_are_explicit_and_sorted() -> None:
    facts = _facts(
        _ProxyEngine(infrastructure={EntityId("asset-1"): _asset()}),
        ObserverV4FactFamily.INFRASTRUCTURE,
    )
    assert facts.availability is ObserverV4FactAvailability.AVAILABLE
    row = facts.rows[0]
    assert isinstance(row, ObserverV4InfrastructureRow)
    assert row.key == "asset-1"
    assert row.endpoint_location_id == "loc-2"
    assert row.integrity == 0.75


def test_routes_facts_encode_sorted_endpoints() -> None:
    facts = _facts(
        _ProxyEngine(travel_network=(_route(),)),
        ObserverV4FactFamily.ROUTES,
    )
    assert facts.rows[0].key == "loc-1->loc-2"
    route_row = facts.rows[0]
    assert isinstance(route_row, ObserverV4RouteRow)
    assert route_row.status == "restricted"
    assert route_row.blockage_cause == "seasonal"


def test_ecological_facts_use_authoritative_capacity() -> None:
    stock = EcologicalStockRow(
        resource_id=EntityId("res-food"),
        minimum_capacity_tenths=10,
        damage_tenths=25,
    )
    facts = _facts(
        _ProxyEngine(
            stocks={EntityId("res-food"): stock},
            capacities={EntityId("res-food"): 75},
        ),
        ObserverV4FactFamily.ECOLOGICAL_STATE,
    )
    ecological_row = facts.rows[0]
    assert isinstance(ecological_row, ObserverV4EcologicalRow)
    assert ecological_row.effective_capacity_tenths == 75
    assert ecological_row.location_id == "loc-1"


def test_disease_totals_reduce_before_leaving_engine() -> None:
    rows = {
        EntityId("b1"): DiseaseConditionRow(phase=DiseasePhase.LATENT, due_tick=3),
        EntityId("b2"): DiseaseConditionRow(
            phase=DiseasePhase.ACTIVE, due_tick=3, symptomatic=True
        ),
        EntityId("b3"): DiseaseConditionRow(
            phase=DiseasePhase.ACTIVE, due_tick=3, symptomatic=False
        ),
        EntityId("b4"): DiseaseConditionRow(phase=DiseasePhase.IMMUNE),
    }
    facts = _facts(
        _ProxyEngine(disease=rows), ObserverV4FactFamily.DISEASE_RESEARCHER_STATE
    )
    assert len(facts.rows) == 1
    row = facts.rows[0]
    assert isinstance(row, ObserverV4DiseaseTotalsRow)
    assert row.key == "totals"
    assert (row.latent_count, row.active_count, row.immune_count) == (1, 2, 1)
    assert row.symptomatic_active_count == 1


class _ProxyKwargs(TypedDict, total=False):
    infrastructure: object | None
    infrastructure_active: bool


@pytest.mark.parametrize(
    "kwargs",
    [
        {"infrastructure": None, "infrastructure_active": True},
        {
            "infrastructure": {EntityId("asset-1"): _asset()},
            "infrastructure_active": False,
        },
    ],
)
def test_channel_off_is_disabled_not_empty(kwargs: _ProxyKwargs) -> None:
    facts = _facts(_ProxyEngine(**kwargs), ObserverV4FactFamily.INFRASTRUCTURE)
    assert facts.availability is ObserverV4FactAvailability.FEATURE_DISABLED
    assert facts.rows == ()


def test_present_empty_channels_are_available() -> None:
    facts = _facts(
        _ProxyEngine(infrastructure={}), ObserverV4FactFamily.INFRASTRUCTURE
    )
    assert facts.availability is ObserverV4FactAvailability.AVAILABLE
    assert facts.rows == ()


@pytest.mark.asyncio
async def test_full_boundary_proof_carries_predecessor_and_no_sequence() -> None:
    service, _events = observer_replay_service()
    history = await scene_at_tick(
        service,
        RunId(RUN_ID),
        target_tick=Tick(1),
        v4=ObserverV4ReplaySelection(),
    )
    assert history.v4_proof is not None
    assert history.v4_proof.resolved_tick == 1
    assert history.v4_proof.resolved_through_sequence is None
    assert history.v4_facts is None


@pytest.mark.asyncio
async def test_last_event_alias_normalizes_to_next_boundary() -> None:
    service, events = observer_replay_service()
    history = await scene_through_event(
        service,
        RunId(RUN_ID),
        tick=Tick(0),
        through_sequence=1,
        v4=ObserverV4ReplaySelection(),
    )
    assert history.v4_proof is not None
    assert history.v4_proof.resolved_tick == 1
    assert history.v4_proof.resolved_through_sequence is None
    assert history.v4_proof.predecessor_commit_hash is not None
    assert len(history.v4_proof.predecessor_commit_hash) == 64
    assert len(events) == 2


@pytest.mark.asyncio
async def test_incomplete_prefix_keeps_its_sequence_and_no_boundary_hash() -> None:
    service, _events = observer_replay_service()
    history = await scene_through_event(
        service,
        RunId(RUN_ID),
        tick=Tick(0),
        through_sequence=0,
        v4=ObserverV4ReplaySelection(),
    )
    assert history.v4_proof is not None
    assert history.v4_proof.resolved_tick == 0
    assert history.v4_proof.resolved_through_sequence == 0
    assert history.v4_proof.predecessor_commit_hash is None


@pytest.mark.asyncio
async def test_legacy_fold_is_unchanged() -> None:
    service, _events = observer_replay_service()
    history = await scene_at_tick(
        service, RunId(RUN_ID), target_tick=Tick(1)
    )
    assert history.v4_proof is None
    assert history.v4_facts is None
    assert replace(history, v4_proof=None).v4_facts is None
