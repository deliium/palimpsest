"""V4-59 named resource/product flow attribution contracts."""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast

import pytest

from analysis.observer_economy_flows import build_observer_economy_flows
from analysis.supply_chain_events import SupplyRecipeSpec
from world.events import Given, ItemCrafted, ResourceHarvested, WorldEvent
from world.identifiers import EntityId, EventId, RecipeId

pytestmark = pytest.mark.unit


def _event(
    token: str,
    details: object,
    *,
    tick: int = 0,
    sequence: int = 0,
    origin: str | None = "loc-a",
    actor: str = "body-a",
) -> WorldEvent:
    return cast(
        WorldEvent,
        SimpleNamespace(
            event_id=EventId(token),
            tick=tick,
            sequence=sequence,
            actor_id=EntityId(actor),
            details=details,
            occurrence=SimpleNamespace(
                origin_location_id=None if origin is None else EntityId(origin)
            ),
        ),
    )


def _harvest(
    token: str,
    *,
    item: str,
    recipe: str = "harvest_grain",
    tick: int = 0,
    sequence: int = 0,
    origin: str | None = "loc-a",
    success: bool = True,
) -> WorldEvent:
    return _event(
        token,
        ResourceHarvested(
            recipe_id=RecipeId(recipe),
            resource_id=EntityId("res-" + recipe),
            success=success,
            duration_ticks=1,
            resulting_resource_quantity=1.0,
            created_item_id=None if not success else EntityId(item),
        ),
        tick=tick,
        sequence=sequence,
        origin=origin,
    )


def _craft(
    token: str,
    *,
    item: str,
    recipe: str = "bake_bread",
    tick: int = 0,
    sequence: int = 0,
    origin: str | None = "loc-a",
) -> WorldEvent:
    return _event(
        token,
        ItemCrafted(
            recipe_id=RecipeId(recipe),
            created_item_id=EntityId(item),
            resulting_holder_id=EntityId("body-a"),
            duration_ticks=1,
        ),
        tick=tick,
        sequence=sequence,
        origin=origin,
    )


def _gift(
    token: str,
    *,
    item: str,
    tick: int = 0,
    sequence: int = 0,
    origin: str | None = "loc-b",
) -> WorldEvent:
    return _event(
        token,
        Given(recipient_id=EntityId("body-b"), item_id=EntityId(item)),
        tick=tick,
        sequence=sequence,
        origin=origin,
    )


def _specs() -> tuple[SupplyRecipeSpec, ...]:
    return (
        SupplyRecipeSpec(
            recipe_id="harvest_grain",
            action="harvest",
            resource_input_names=("grain",),
            item_input_names=(),
            input_kinds=(),
            output_name="grain",
            output_kind="food",
        ),
        SupplyRecipeSpec(
            recipe_id="harvest_berry",
            action="harvest",
            resource_input_names=("berry",),
            item_input_names=(),
            input_kinds=(),
            output_name="berry",
            output_kind="food",
        ),
        SupplyRecipeSpec(
            recipe_id="bake_bread",
            action="craft",
            resource_input_names=(),
            item_input_names=("grain",),
            input_kinds=("food",),
            output_name="bread",
            output_kind="food",
        ),
    )


def test_named_movement_uses_exact_creation_and_direction() -> None:
    flows = build_observer_economy_flows(
        (_harvest("e1", item="item-grain"), _gift("e2", item="item-grain", tick=1)),
        recipe_specs=_specs(),
    )
    assert len(flows.movements) == 1
    movement = flows.movements[0]
    assert (movement.origin_location_id, movement.destination_location_id) == (
        "loc-a",
        "loc-b",
    )
    assert movement.observed_item_count == 1
    assert len(movement.selector_keys) == 2  # product + harvest input
    # A craft has a product selector but no harvest resource selector.
    crafted = build_observer_economy_flows(
        (_craft("e1", item="item-bread"), _gift("e2", item="item-bread", tick=1)),
        recipe_specs=_specs(),
    )
    assert len(crafted.movements) == 1
    assert len(crafted.movements[0].selector_keys) == 1


def test_two_products_of_same_kind_select_distinct_rows() -> None:
    flows = build_observer_economy_flows(
        (
            _harvest("e1", item="item-grain", recipe="harvest_grain"),
            _harvest("e2", item="item-berry", recipe="harvest_berry", sequence=1),
            _gift("e3", item="item-grain", tick=1),
            _gift("e4", item="item-berry", tick=1, sequence=1),
        ),
        recipe_specs=_specs(),
    )
    assert len(flows.movements) == 2
    keys = {row.selector_keys for row in flows.movements}
    assert len(keys) == 2
    assert all(len(key) == 2 for key in keys)


def test_reverse_directions_and_same_site_turnover_stay_separate() -> None:
    flows = build_observer_economy_flows(
        (
            _harvest("e1", item="item-grain"),
            _gift("e2", item="item-grain", tick=1, origin="loc-b"),
            _gift("e3", item="item-grain", tick=2, origin="loc-a"),
            _gift("e4", item="item-grain", tick=3, origin="loc-a"),
        ),
        recipe_specs=_specs(),
    )
    assert len(flows.movements) == 2
    assert {
        (row.origin_location_id, row.destination_location_id)
        for row in flows.movements
    } == {
        ("loc-a", "loc-b"),
        ("loc-b", "loc-a"),
    }
    assert any(row.activity == "local_transfer" for row in flows.activities)


def test_unresolved_endpoint_preexisting_item_and_failed_harvest() -> None:
    flows = build_observer_economy_flows(
        (
            _harvest("e1", item="item-grain"),
            _gift("e2", item="item-grain", tick=1, origin=None),
            _gift("e3", item="item-preexisting", tick=1, sequence=1),
            _harvest("e4", item="item-failed", success=False, tick=2),
        ),
        recipe_specs=_specs(),
    )
    assert flows.unplaced_transfer_count == 1
    assert flows.unknown_lineage_count >= 1
    assert any(row.activity == "unplaced_transfer" for row in flows.activities)
    assert flows.coverage.value == "partial"


def test_recipe_ambiguity_stays_unnamed() -> None:
    ambiguous = (
        SupplyRecipeSpec(
            recipe_id="harvest_grain",
            action="harvest",
            resource_input_names=("grain",),
            item_input_names=(),
            input_kinds=(),
            output_name="grain",
            output_kind="food",
        ),
        SupplyRecipeSpec(
            recipe_id="harvest_grain",
            action="harvest",
            resource_input_names=("wheat",),
            item_input_names=(),
            input_kinds=(),
            output_name="wheat",
            output_kind="food",
        ),
    )
    flows = build_observer_economy_flows(
        (
            _harvest("e1", item="item-grain"),
            _gift("e2", item="item-grain", tick=1),
        ),
        recipe_specs=ambiguous,
    )
    assert flows.movements == ()
    assert flows.unresolved_creation_count == 1
    assert flows.coverage.value == "partial"


def test_tick_31_and_32_land_in_different_windows() -> None:
    flows = build_observer_economy_flows(
        (
            _harvest("e1", item="item-grain"),
            _gift("e2", item="item-grain", tick=31),
            _harvest("e3", item="item-grain-2", sequence=0, tick=32),
            _gift("e4", item="item-grain-2", tick=33),
        ),
        recipe_specs=_specs(),
    )
    windows = {row.window_index for row in flows.movements}
    assert windows == {0, 1}
