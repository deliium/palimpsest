"""Trusted completed-run composition of the observer economy sidecar.

This is an explicit, programmatic producer. It verifies the terminal run,
reads one bounded verified event prefix, reuses the existing completed-run
builders, projects allowlisted rows and publishes one immutable evidence
document. It never runs inside simulation, API or persistence and never
attaches the artifact to runner state.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final, cast

from analysis.observer_economy_flows import build_observer_economy_flows
from experiments.credit_relationships_completed_run import (
    build_completed_run_credit_relationships_analysis,
)
from experiments.economic_inequality_completed_run import (
    build_completed_run_economic_inequality_analysis,
)
from experiments.market_institutions_completed_run import (
    build_completed_run_market_institutions_analysis,
)
from experiments.observer_v4_anchor_publication import verify_completed_run
from experiments.supply_chain_completed_run import (
    build_completed_run_supply_chain_analysis,
    supply_chain_recipe_specs,
)
from experiments.trade_networks_completed_run import (
    build_completed_run_trade_networks_analysis,
    trade_network_recipe_item_kinds,
)
from simulation.observer_economy_evidence import (
    OBSERVER_ECONOMY_MAX_BOUNDARY_TICK,
    OBSERVER_ECONOMY_WINDOW_TICKS,
    ObserverEconomyCoverage,
    ObserverEconomyCreditRow,
    ObserverEconomyEvidence,
    ObserverEconomyFamily,
    ObserverEconomyInequalityRow,
    ObserverEconomyLane,
    ObserverEconomyMarketRow,
    ObserverEconomyProductionChainEdge,
    ObserverEconomyProductionChainRow,
    ObserverEconomyProductionSiteRow,
    ObserverEconomyReason,
    ObserverEconomySourceAnchor,
    ObserverEconomySupplyDependencyRow,
    ObserverEconomyTradeRow,
    ObserverEconomyWindow,
    mint_economy_row_id,
    product_selector_key,
    resource_selector_key,
)
from simulation.persistence import RunControlRepository
from simulation.replay import ReplayService

__all__ = [
    "ObserverEconomyPublicationReceipt",
    "publish_completed_run_observer_economy",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.observer_economy_publication"
)


@dataclass(frozen=True, slots=True)
class ObserverEconomyPublicationReceipt:
    run_id: str
    revision: str
    boundary_tick: int
    row_count: int
    partial_lane_count: int
    reason: str


def _coverage(value: object) -> ObserverEconomyCoverage:
    token = getattr(value, "value", value)
    if token == "complete":
        return ObserverEconomyCoverage.COMPLETE
    if token == "partial":
        return ObserverEconomyCoverage.PARTIAL
    return ObserverEconomyCoverage.MISSING


def _reason(coverage: ObserverEconomyCoverage) -> ObserverEconomyReason:
    if coverage is ObserverEconomyCoverage.COMPLETE:
        return ObserverEconomyReason.NONE
    if coverage is ObserverEconomyCoverage.PARTIAL:
        return ObserverEconomyReason.SOURCE_PARTIAL
    return ObserverEconomyReason.NOT_CAPTURED


def _enum(value: object) -> str:
    return str(getattr(value, "value", value))


def _digest(value: object) -> str:
    material = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def _recipe_specs_map(recipe_specs: Sequence[object]) -> dict[str, object]:
    return {
        getattr(spec, "recipe_id", ""): spec
        for spec in recipe_specs
        if getattr(spec, "recipe_id", "")
    }


def _filter_keys(spec: object | None) -> tuple[str, ...]:
    if spec is None:
        return ()
    keys: set[str] = set()
    for name in getattr(spec, "resource_input_names", ()) or ():
        keys.add(resource_selector_key(str(name)))
    output_name = getattr(spec, "output_name", None)
    output_kind = getattr(spec, "output_kind", None)
    if isinstance(output_name, str) and isinstance(output_kind, str):
        keys.add(product_selector_key(output_kind, output_name))
    return tuple(sorted(keys))


def _window_count(boundary: int) -> int:
    return (boundary + OBSERVER_ECONOMY_WINDOW_TICKS - 1) // (
        OBSERVER_ECONOMY_WINDOW_TICKS
    )


def _trade_rows_by_window(trade: object) -> dict[int, list[object]]:
    grouped: dict[int, list[object]] = defaultdict(list)
    for row in getattr(trade, "corridors", ()) or ():
        window = int(getattr(row, "window_index", 0))
        grouped[window].append(
            ObserverEconomyTradeRow(
                row_id=mint_economy_row_id(
                    ObserverEconomyFamily.TRADE,
                    f"{row.from_location_token}|{row.to_location_token}|"
                    f"{row.corridor_token}",
                    window,
                ),
                window_index=window,
                coverage=_coverage(getattr(row, "coverage", "complete")),
                from_location_id=str(row.from_location_token),
                to_location_id=str(row.to_location_token),
                corridor_id=str(row.corridor_token),
                transfer_count=int(row.transfer_count),
                flow_counts=tuple(
                    (str(name), int(count))
                    for name, count in getattr(row, "flow_counts", ())
                ),
            )
        )
    return grouped


def _supply_rows_by_window(
    supply: object, recipe_specs: object
) -> dict[int, list[object]]:
    grouped: dict[int, list[object]] = defaultdict(list)
    specs = _recipe_specs_map(cast(Sequence[object], recipe_specs))
    for row in getattr(supply, "edges", ()) or ():
        window = int(row.window_index)
        grouped[window].append(
            ObserverEconomySupplyDependencyRow(
                row_id=mint_economy_row_id(
                    ObserverEconomyFamily.SUPPLY_DEPENDENCIES,
                    f"{_enum(row.from_kind)}:{row.from_token}|"
                    f"{_enum(row.to_kind)}:{row.to_token}|"
                    f"{_enum(row.edge_kind)}|{row.recipe_id}",
                    window,
                ),
                window_index=window,
                coverage=_coverage(row.coverage),
                from_kind=_enum(row.from_kind),
                from_token=str(row.from_token),
                to_kind=_enum(row.to_kind),
                to_token=str(row.to_token),
                edge_kind=_enum(row.edge_kind),
                recipe_id=str(row.recipe_id),
                observed_count=int(row.observed_count),
                completed_count=int(row.completed_count),
                share_milli=int(row.share_milli),
                created_elsewhere_count=int(row.created_elsewhere_count),
                filter_keys=_filter_keys(specs.get(str(row.recipe_id))),
            )
        )
    sites: dict[tuple[int, str, str, str], list[int]] = defaultdict(
        lambda: [0, 0]
    )
    labels: dict[tuple[int, str, str, str], str] = {}
    for stage in getattr(supply, "stages", ()) or ():
        window = int(stage.window_index)
        location = str(stage.location_token)
        key = (window, str(stage.recipe_id), str(stage.action), location)
        entry = sites[key]
        if bool(stage.attempt):
            entry[0] += 1
        if bool(stage.completed):
            entry[1] += 1
        names = tuple(getattr(stage, "item_names", ()) or ())
        if names and key not in labels:
            labels[key] = str(names[0])
    for (window, recipe_id, action, location), (attempts, completions) in sorted(
        sites.items()
    ):
        spec = specs.get(recipe_id)
        label = labels.get((window, recipe_id, action, location), recipe_id)
        grouped[window].append(
            ObserverEconomyProductionSiteRow(
                row_id=mint_economy_row_id(
                    ObserverEconomyFamily.PRODUCTION_CHAINS,
                    f"{location}|{recipe_id}|{action}",
                    window,
                ),
                window_index=window,
                coverage=ObserverEconomyCoverage.COMPLETE,
                location_id=None if location == "none" else location,
                recipe_id=recipe_id,
                action=action,
                output_label=label,
                attempts=attempts,
                completions=completions,
                filter_keys=_filter_keys(spec),
            )
        )
    edges_by_window: dict[tuple[int, str], object] = {}
    for row in getattr(supply, "edges", ()) or ():
        edges_by_window[(int(row.window_index), str(row.edge_token))] = row
    for chain in getattr(supply, "chains", ()) or ():
        window = int(chain.window_index)
        chain_edges: list[ObserverEconomyProductionChainEdge] = []
        for token in tuple(getattr(chain, "edge_tokens", ()) or ())[:8]:
            edge_value = edges_by_window.get((window, str(token)))
            if edge_value is None:
                continue
            edge = cast(Any, edge_value)
            chain_edges.append(
                ObserverEconomyProductionChainEdge(
                    edge_token=str(edge.edge_token),
                    recipe_id=str(edge.recipe_id),
                    edge_kind=_enum(edge.edge_kind),
                    from_kind=_enum(edge.from_kind),
                    from_token=str(edge.from_token),
                    to_kind=_enum(edge.to_kind),
                    to_token=str(edge.to_token),
                )
            )
        keys: set[str] = set()
        for edge in chain_edges:
            keys.update(
                _filter_keys(specs.get(edge.recipe_id))
            )
        grouped[window].append(
            ObserverEconomyProductionChainRow(
                row_id=mint_economy_row_id(
                    ObserverEconomyFamily.PRODUCTION_CHAINS,
                    str(chain.chain_token),
                    window,
                ),
                window_index=window,
                coverage=(
                    _coverage(chain.coverage)
                    if len(chain_edges) == len(chain.edge_tokens)
                    else ObserverEconomyCoverage.PARTIAL
                ),
                chain_id=str(chain.chain_token),
                depth=int(chain.depth),
                completed_count=int(chain.completed_count),
                edges=tuple(chain_edges),
                filter_keys=tuple(sorted(keys)),
            )
        )
    return grouped


def _market_rows_by_window(market: object) -> dict[int, list[object]]:
    grouped: dict[int, list[object]] = defaultdict(list)
    for row in getattr(market, "venues", ()) or ():
        window = int(row.window_index)
        location = str(row.location_token)
        grouped[window].append(
            ObserverEconomyMarketRow(
                row_id=mint_economy_row_id(
                    ObserverEconomyFamily.MARKET_LOCATIONS,
                    f"{row.venue_id}|{location}",
                    window,
                ),
                window_index=window,
                coverage=_coverage(row.coverage),
                venue_id=str(row.venue_id),
                location_id=None if location == "none" else location,
                status=_enum(row.status),
                market_like=bool(row.market_like),
                exchange_count=int(row.exchange_count),
                proposal_count=int(row.proposal_count),
                recurrence_milli=int(row.recurrence_milli),
            )
        )
    return grouped


def _credit_rows_by_window(credit: object) -> dict[int, list[object]]:
    grouped: dict[int, list[object]] = defaultdict(list)
    for row in getattr(credit, "relationships", ()) or ():
        window = int(row.window_index)
        grouped[window].append(
            ObserverEconomyCreditRow(
                row_id=mint_economy_row_id(
                    ObserverEconomyFamily.CREDIT_DEBT,
                    str(row.relationship_id),
                    window,
                ),
                window_index=window,
                coverage=_coverage(row.coverage),
                relationship_id=str(row.relationship_id),
                owner_token=str(row.owner_token),
                counterparty_token=str(row.counterparty_token),
                direction=_enum(row.direction),
                status=_enum(row.status),
                principal_kind=str(row.principal_kind),
                principal_quantity=int(row.principal_quantity),
                repayment_kind=str(row.repayment_kind),
                repayment_quantity=int(row.repayment_quantity),
                due_tick=row.due_tick,
            )
        )
    return grouped


def _inequality_rows_by_window(inequality: object) -> dict[int, list[object]]:
    grouped: dict[int, list[object]] = defaultdict(list)
    for row in getattr(inequality, "dimension_rows", ()) or ():
        window = int(row.window_index)
        grouped[window].append(
            ObserverEconomyInequalityRow(
                row_id=mint_economy_row_id(
                    ObserverEconomyFamily.INEQUALITY,
                    f"{_enum(row.dimension)}|{_enum(row.measure)}",
                    window,
                ),
                window_index=window,
                coverage=_coverage(row.coverage),
                dimension=_enum(row.dimension),
                measure=_enum(row.measure),
                source_window_tick=int(row.window_tick),
                observed_owner_count=int(row.observed_owner_count),
                total_owner_count=int(row.owner_count),
                p25=row.p25,
                median=row.median,
                p75=row.p75,
                gini_milli=row.gini_milli,
                theil_t_milli=row.theil_t_milli,
                atkinson_milli=row.atkinson_eps_1_milli,
                top_share_milli=row.top_share_milli,
                availability=_enum(row.availability),
            )
        )
    return grouped


def _lane(
    family: ObserverEconomyFamily,
    rows: list[object],
    source_coverage: object,
) -> ObserverEconomyLane:
    coverage = _coverage(source_coverage)
    if rows and coverage is ObserverEconomyCoverage.MISSING:
        coverage = ObserverEconomyCoverage.PARTIAL
    return ObserverEconomyLane(
        family=family,
        coverage=coverage,
        reason=_reason(coverage),
        rows=tuple(rows),  # type: ignore[arg-type]
    )


def _source_anchors(
    trade: object,
    supply: object,
    market: object,
    credit: object,
    inequality: object,
    flows: object,
) -> tuple[ObserverEconomySourceAnchor, ...]:
    policies: tuple[tuple[ObserverEconomyFamily, str, object], ...] = (
        (
            ObserverEconomyFamily.TRADE,
            getattr(trade, "policy_version", "trade-networks.v1"),
            trade,
        ),
        (ObserverEconomyFamily.RESOURCE_FLOWS, "observer-economy-flows.v1", flows),
        (ObserverEconomyFamily.SUPPLY_DEPENDENCIES, "supply-chains.v1", supply),
        (ObserverEconomyFamily.PRODUCTION_CHAINS, "supply-chains.v1", supply),
        (
            ObserverEconomyFamily.MARKET_LOCATIONS,
            getattr(market, "policy_version", "market-institutions.v1"),
            market,
        ),
        (
            ObserverEconomyFamily.CREDIT_DEBT,
            getattr(credit, "policy_version", "credit-relationships.v1"),
            credit,
        ),
        (
            ObserverEconomyFamily.INEQUALITY,
            getattr(inequality, "policy_version", "economic-inequality.v1"),
            inequality,
        ),
    )
    return tuple(
        sorted(
            (
                ObserverEconomySourceAnchor(
                    source_family=family,
                    policy=str(policy),
                    digest=_digest(
                        [
                            family.value,
                            str(policy),
                            str(getattr(source, "coverage", "missing")),
                        ]
                    ),
                )
                for family, policy, source in policies
            ),
            key=lambda item: (item.source_family.value, item.policy),
        )
    )


async def publish_completed_run_observer_economy(
    result: object,
    *,
    run_control: RunControlRepository,
    replay: ReplayService,
    publisher: object,
) -> ObserverEconomyPublicationReceipt:
    """Verify, compose and atomically publish one economy sidecar."""

    proof = await verify_completed_run(
        result, run_control=run_control, replay=replay
    )
    boundary = proof.boundary_tick
    if boundary < 1 or boundary > OBSERVER_ECONOMY_MAX_BOUNDARY_TICK:
        raise ValueError("observer_economy_boundary")
    head = await replay.head(proof.run_id)
    events = await replay.read_verified_event_prefix(
        proof.run_id, head=head, max_events=100_000
    )
    config = getattr(result, "runner_config", None)
    recipe_specs = supply_chain_recipe_specs(config)
    recipe_kinds = trade_network_recipe_item_kinds(config)
    run_token = proof.run_id.value

    trade = build_completed_run_trade_networks_analysis(
        result,
        committed_events=events,
        run_id=run_token,
        window_tick=boundary - 1,
        recipe_item_kinds=recipe_kinds,
    )
    supply = build_completed_run_supply_chain_analysis(
        result,
        committed_events=events,
        run_id=run_token,
        recipe_specs=recipe_specs,
        window_tick=boundary - 1,
    )
    market = build_completed_run_market_institutions_analysis(
        result,
        committed_events=events,
        run_id=run_token,
        window_end=(boundary - 1) // OBSERVER_ECONOMY_WINDOW_TICKS,
    )
    credit = build_completed_run_credit_relationships_analysis(
        result,
        committed_events=events,
        run_id=run_token,
        window_end=boundary - 1,
    )
    inequality = build_completed_run_economic_inequality_analysis(
        result,
        runner_config=config,
        committed_events=events,
        run_id=run_token,
        window_end=boundary - 1,
    )
    flows = build_observer_economy_flows(events, recipe_specs=recipe_specs)

    trade_rows = _trade_rows_by_window(trade)
    supply_rows = _supply_rows_by_window(supply, recipe_specs)
    market_rows = _market_rows_by_window(market)
    credit_rows = _credit_rows_by_window(credit)
    inequality_rows = _inequality_rows_by_window(inequality)
    flow_rows: dict[int, list[object]] = defaultdict(list)
    for row in (*flows.movements, *flows.activities):
        flow_rows[row.window_index].append(row)
    selectors_by_window: dict[int, tuple[object, ...]] = defaultdict(tuple)
    for row in (*flows.movements, *flows.activities):
        if row.window_index in selectors_by_window:
            continue
        selectors_by_window[row.window_index] = flows.selectors

    windows: list[ObserverEconomyWindow] = []
    for index in range(_window_count(boundary)):
        start = index * OBSERVER_ECONOMY_WINDOW_TICKS
        end = min(start + OBSERVER_ECONOMY_WINDOW_TICKS, boundary)
        lanes = (
            _lane(
                ObserverEconomyFamily.TRADE,
                trade_rows.get(index, []),
                getattr(trade, "coverage", "missing"),
            ),
            _lane(
                ObserverEconomyFamily.RESOURCE_FLOWS,
                flow_rows.get(index, []),
                flows.coverage,
            ),
            _lane(
                ObserverEconomyFamily.SUPPLY_DEPENDENCIES,
                supply_rows.get(index, []),
                getattr(supply, "coverage", "missing"),
            ),
            _lane(
                ObserverEconomyFamily.PRODUCTION_CHAINS,
                supply_rows.get(index, []),
                getattr(supply, "coverage", "missing"),
            ),
            _lane(
                ObserverEconomyFamily.MARKET_LOCATIONS,
                market_rows.get(index, []),
                getattr(market, "coverage", "missing"),
            ),
            _lane(
                ObserverEconomyFamily.CREDIT_DEBT,
                credit_rows.get(index, []),
                getattr(credit, "coverage", "missing"),
            ),
            _lane(
                ObserverEconomyFamily.INEQUALITY,
                inequality_rows.get(index, []),
                getattr(inequality, "coverage", "missing"),
            ),
        )
        windows.append(
            ObserverEconomyWindow(
                window_index=index,
                start_tick=start,
                end_tick=end,
                terminal_partial=end - start < OBSERVER_ECONOMY_WINDOW_TICKS,
                lanes=lanes,
                selectors=tuple(selectors_by_window.get(index, ())),  # type: ignore[arg-type]
            )
        )

    evidence = ObserverEconomyEvidence(
        run_id=run_token,
        boundary_tick=boundary,
        predecessor_commit_hash=proof.final_commit_hash,
        source_window_ticks=OBSERVER_ECONOMY_WINDOW_TICKS,
        sources=_source_anchors(trade, supply, market, credit, inequality, flows),
        windows=tuple(windows),
    )
    revision = publisher.publish(evidence)  # type: ignore[attr-defined]
    row_count = sum(
        len(lane.rows) for window in evidence.windows for lane in window.lanes
    )
    partial = sum(
        1
        for window in evidence.windows
        for lane in window.lanes
        if lane.coverage is ObserverEconomyCoverage.PARTIAL
    )
    _LOG.info(
        "observer_economy_publish_complete run_id_present=%s boundary=%s "
        "rows=%s partial_lanes=%s",
        bool(run_token),
        boundary,
        row_count,
        partial,
    )
    return ObserverEconomyPublicationReceipt(
        run_id=run_token,
        revision=revision,
        boundary_tick=boundary,
        row_count=row_count,
        partial_lane_count=partial,
        reason="published",
    )
