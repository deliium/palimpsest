"""Pure named resource and product flows reconstructed from committed facts.

This module knows event shapes and the run's detached recipe vocabulary. It
never reads world state, inventories, prices or an owner ledger, and it never
imports the filesystem, API, engine or observer DTOs. Named attribution uses
created item identity plus exact recipe/action/output matches only.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from analysis.supply_chain_events import SupplyRecipeSpec
from analysis.trade_networks_contract import NONE_TOKEN
from analysis.trade_networks_events import (
    trade_transfer_rows_from_events,
)
from analysis.trade_networks_policy import (
    TradeNetworksAnalysisPolicy,
    default_trade_networks_analysis_policy,
)
from simulation.observer_economy_evidence import (
    OBSERVER_ECONOMY_MAX_ROWS_PER_LANE,
    OBSERVER_ECONOMY_MAX_SELECTORS,
    OBSERVER_ECONOMY_WINDOW_TICKS,
    ObserverEconomyCoverage,
    ObserverEconomyFamily,
    ObserverEconomyReason,
    ObserverEconomyResourceActivityRow,
    ObserverEconomyResourceMovementRow,
    ObserverEconomySelector,
    mint_economy_row_id,
    product_selector_key,
    resource_selector_key,
)
from world.events import ItemCrafted, ResourceHarvested, WorldEvent
from world.values import ItemKind

__all__ = [
    "ObserverEconomyFlows",
    "build_observer_economy_flows",
]

_LOG: Final[logging.Logger] = logging.getLogger("analysis.observer_economy_flows")


@dataclass(frozen=True, slots=True)
class ObserverEconomyFlows:
    movements: tuple[ObserverEconomyResourceMovementRow, ...] = ()
    activities: tuple[ObserverEconomyResourceActivityRow, ...] = ()
    selectors: tuple[ObserverEconomySelector, ...] = ()
    unresolved_creation_count: int = 0
    unknown_lineage_count: int = 0
    unplaced_transfer_count: int = 0
    coverage: ObserverEconomyCoverage = ObserverEconomyCoverage.MISSING
    reason: ObserverEconomyReason = ObserverEconomyReason.NOT_CAPTURED

    def __post_init__(self) -> None:
        for name in (
            "unresolved_creation_count",
            "unknown_lineage_count",
            "unplaced_transfer_count",
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or type(value) is not int or value < 0:
                raise ValueError("observer_economy_flow_count_invalid")
        if type(self.coverage) is not ObserverEconomyCoverage:
            raise TypeError("coverage must be ObserverEconomyCoverage")
        if type(self.reason) is not ObserverEconomyReason:
            raise TypeError("reason must be ObserverEconomyReason")


@dataclass(frozen=True, slots=True)
class _Creation:
    tick: int
    sequence: int
    location: str | None
    action: str
    selectors: tuple[str, ...]
    labels: tuple[tuple[str, str], ...]


def _origin(event: object) -> str | None:
    occurrence = getattr(event, "occurrence", None)
    origin = getattr(occurrence, "origin_location_id", None)
    value = getattr(origin, "value", origin)
    return value if isinstance(value, str) and value else None


def _event_identity(event: object) -> tuple[int, int, str]:
    event_id = getattr(getattr(event, "event_id", None), "value", None)
    tick = getattr(event, "tick", None)
    sequence = getattr(event, "sequence", None)
    if (
        not isinstance(event_id, str)
        or isinstance(tick, bool)
        or type(tick) is not int
        or isinstance(sequence, bool)
        or type(sequence) is not int
    ):
        raise ValueError("observer_economy_event_identity")
    return tick, sequence, event_id


def _recipe_lookup(
    recipe_specs: Sequence[SupplyRecipeSpec],
) -> tuple[dict[tuple[str, str], SupplyRecipeSpec], set[str]]:
    lookup: dict[tuple[str, str], SupplyRecipeSpec] = {}
    ambiguous: set[str] = set()
    for spec in recipe_specs:
        if type(spec) is not SupplyRecipeSpec:
            raise TypeError("recipe_specs must contain SupplyRecipeSpec values")
        key = (spec.recipe_id, spec.action)
        existing = lookup.get(key)
        if existing is not None and existing != spec:
            ambiguous.add(spec.recipe_id)
            continue
        lookup[key] = spec
    return lookup, ambiguous


def _item_kind_map(
    recipe_specs: Sequence[SupplyRecipeSpec],
) -> dict[str, ItemKind]:
    kinds: dict[str, ItemKind] = {}
    conflicting: set[str] = set()
    for spec in recipe_specs:
        try:
            kind = ItemKind(spec.output_kind)
        except ValueError:
            continue
        existing = kinds.get(spec.recipe_id)
        if existing is not None and existing is not kind:
            conflicting.add(spec.recipe_id)
            continue
        kinds[spec.recipe_id] = kind
    for token in conflicting:
        kinds.pop(token, None)
    return kinds


def _creation_from_event(
    event: object,
    *,
    lookup: dict[tuple[str, str], SupplyRecipeSpec],
    ambiguous: set[str],
) -> tuple[str, _Creation] | None:
    details = getattr(event, "details", None)
    if isinstance(details, ResourceHarvested):
        if details.success is not True or details.created_item_id is None:
            return None
        action = "harvest"
    elif isinstance(details, ItemCrafted):
        action = "craft"
    else:
        return None
    created_item = details.created_item_id
    if created_item is None:
        return None
    item_token = created_item.value
    recipe_id = details.recipe_id.value
    if recipe_id in ambiguous:
        return item_token, _Creation(
            tick=int(getattr(event, "tick", 0)),
            sequence=int(getattr(event, "sequence", 0)),
            location=_origin(event),
            action=action,
            selectors=(),
            labels=(),
        )
    spec = lookup.get((recipe_id, action))
    if spec is None:
        return item_token, _Creation(
            tick=int(getattr(event, "tick", 0)),
            sequence=int(getattr(event, "sequence", 0)),
            location=_origin(event),
            action=action,
            selectors=(),
            labels=(),
        )
    selectors: list[str] = []
    labels: list[tuple[str, str]] = []
    product = product_selector_key(spec.output_kind, spec.output_name)
    selectors.append(product)
    labels.append((product, spec.output_name))
    if action == "harvest" and len(spec.resource_input_names) == 1:
        resource = resource_selector_key(spec.resource_input_names[0])
        selectors.append(resource)
        labels.append((resource, spec.resource_input_names[0]))
    return item_token, _Creation(
        tick=int(getattr(event, "tick", 0)),
        sequence=int(getattr(event, "sequence", 0)),
        location=_origin(event),
        action=action,
        selectors=tuple(sorted(selectors)),
        labels=tuple(labels),
    )


def build_observer_economy_flows(
    events: Sequence[WorldEvent],
    *,
    recipe_specs: Sequence[SupplyRecipeSpec],
    window_ticks: int = OBSERVER_ECONOMY_WINDOW_TICKS,
    policy: TradeNetworksAnalysisPolicy | None = None,
) -> ObserverEconomyFlows:
    """Build named movements and activities from committed events only."""

    if isinstance(events, (str, bytes)) or not isinstance(events, Sequence):
        raise ValueError("observer_economy_events_invalid")
    if window_ticks != OBSERVER_ECONOMY_WINDOW_TICKS:
        raise ValueError("observer_economy_window_ticks")
    ordered = sorted(events, key=lambda item: (item.tick, item.sequence))
    seen: set[str] = set()
    order: dict[str, tuple[int, int]] = {}
    for event in ordered:
        tick, sequence, token = _event_identity(event)
        if token in seen:
            raise ValueError("observer_economy_duplicate_event")
        seen.add(token)
        order[token] = (tick, sequence)

    lookup, ambiguous = _recipe_lookup(recipe_specs)
    recipe_kinds = _item_kind_map(recipe_specs)

    creations: dict[str, _Creation] = {}
    labels: dict[str, str] = {}
    unresolved = 0
    for event in ordered:
        created = _creation_from_event(
            event, lookup=lookup, ambiguous=ambiguous
        )
        if created is None:
            continue
        item_token, creation = created
        existing = creations.get(item_token)
        if existing is not None and existing != creation:
            raise ValueError("observer_economy_conflicting_creation")
        creations[item_token] = creation
        if not creation.selectors:
            unresolved += 1
        for key, label in creation.labels:
            existing_label = labels.get(key)
            if existing_label is not None and existing_label != label:
                # Two exact identities share a selector key only if the
                # canonical inputs collide; keep the label but degrade it.
                continue
            labels[key] = label

    harvest = trade_transfer_rows_from_events(
        ordered,
        policy=policy or default_trade_networks_analysis_policy(),
        recipe_item_kinds=recipe_kinds,
    )

    movement_counts: dict[
        tuple[int, str, str, tuple[str, ...]], int
    ] = defaultdict(int)
    activity_counts: dict[
        tuple[int, str | None, str, tuple[str, ...]], int
    ] = defaultdict(int)
    unknown_lineage = 0
    unplaced = 0

    for creation in creations.values():
        if not creation.selectors:
            continue
        window = creation.tick // window_ticks
        activity = "harvested" if creation.action == "harvest" else "crafted"
        activity_counts[
            (window, creation.location, activity, creation.selectors)
        ] += 1

    for row in harvest.transfers:
        if row.entity_kind != "item":
            continue
        transfer_creation = creations.get(row.entity_token)
        if transfer_creation is None or not transfer_creation.selectors:
            unknown_lineage += 1
            continue
        transfer_order = order.get(row.event_token)
        if transfer_order is None or transfer_creation.tick > transfer_order[0] or (
            transfer_creation.tick == transfer_order[0]
            and transfer_creation.sequence >= transfer_order[1]
        ):
            unknown_lineage += 1
            continue
        window = row.tick // window_ticks
        previous = row.previous_location_token
        current = row.location_token
        if previous == NONE_TOKEN or current == NONE_TOKEN:
            unplaced += 1
            activity_counts[
                (window, None, "unplaced_transfer", transfer_creation.selectors)
            ] += 1
        elif previous == current:
            activity_counts[
                (window, current, "local_transfer", transfer_creation.selectors)
            ] += 1
        else:
            movement_counts[
                (window, previous, current, transfer_creation.selectors)
            ] += 1

    movements: list[ObserverEconomyResourceMovementRow] = []
    for (window, origin, destination, selector_keys), count in sorted(
        movement_counts.items()
    ):
        source_key = f"{origin}|{destination}|{','.join(selector_keys)}"
        movements.append(
            ObserverEconomyResourceMovementRow(
                row_id=mint_economy_row_id(
                    ObserverEconomyFamily.RESOURCE_FLOWS, source_key, window
                ),
                window_index=window,
                coverage=ObserverEconomyCoverage.COMPLETE,
                selector_keys=selector_keys,
                origin_location_id=origin,
                destination_location_id=destination,
                observed_item_count=count,
            )
        )

    activities: list[ObserverEconomyResourceActivityRow] = []
    for (window, location, activity, selector_keys), count in sorted(
        activity_counts.items(),
        key=lambda item: (
            item[0][0],
            "" if item[0][1] is None else item[0][1],
            item[0][2],
            item[0][3],
        ),
    ):
        source_key = f"{location or ''}|{activity}|{','.join(selector_keys)}"
        activities.append(
            ObserverEconomyResourceActivityRow(
                row_id=mint_economy_row_id(
                    ObserverEconomyFamily.RESOURCE_FLOWS, source_key, window
                ),
                window_index=window,
                coverage=ObserverEconomyCoverage.COMPLETE,
                selector_keys=selector_keys,
                location_id=location,
                activity=activity,
                observed_item_count=count,
            )
        )

    movements.sort(key=lambda row: row.sort_key())
    activities.sort(key=lambda row: row.sort_key())
    if len(movements) > OBSERVER_ECONOMY_MAX_ROWS_PER_LANE:
        movements = movements[:OBSERVER_ECONOMY_MAX_ROWS_PER_LANE]
    if len(activities) > OBSERVER_ECONOMY_MAX_ROWS_PER_LANE:
        activities = activities[:OBSERVER_ECONOMY_MAX_ROWS_PER_LANE]

    used_keys = {
        key
        for row in (*movements, *activities)
        for key in getattr(row, "selector_keys", ())
    }
    selectors = tuple(
        sorted(
            (
                ObserverEconomySelector(key=key, label=labels.get(key, key))
                for key in used_keys
            ),
            key=lambda item: item.sort_key(),
        )
    )
    if len(selectors) > OBSERVER_ECONOMY_MAX_SELECTORS:
        selectors = selectors[:OBSERVER_ECONOMY_MAX_SELECTORS]

    capped = (
        len(movements) >= OBSERVER_ECONOMY_MAX_ROWS_PER_LANE
        or len(activities) >= OBSERVER_ECONOMY_MAX_ROWS_PER_LANE
        or len(selectors) >= OBSERVER_ECONOMY_MAX_SELECTORS
    )
    if not ordered:
        coverage = ObserverEconomyCoverage.MISSING
        reason = ObserverEconomyReason.NOT_CAPTURED
    elif capped:
        coverage = ObserverEconomyCoverage.PARTIAL
        reason = ObserverEconomyReason.LIMIT_REACHED
    elif unresolved or unknown_lineage or unplaced:
        coverage = ObserverEconomyCoverage.PARTIAL
        reason = ObserverEconomyReason.SOURCE_PARTIAL
    else:
        coverage = ObserverEconomyCoverage.COMPLETE
        reason = ObserverEconomyReason.NONE

    _LOG.debug(
        "observer_economy_flows movements=%s activities=%s selectors=%s "
        "unresolved=%s unknown=%s unplaced=%s coverage=%s",
        len(movements),
        len(activities),
        len(selectors),
        unresolved,
        unknown_lineage,
        unplaced,
        coverage.value,
    )
    return ObserverEconomyFlows(
        movements=tuple(movements),
        activities=tuple(activities),
        selectors=tuple(selectors),
        unresolved_creation_count=unresolved,
        unknown_lineage_count=unknown_lineage,
        unplaced_transfer_count=unplaced,
        coverage=coverage,
        reason=reason,
    )
