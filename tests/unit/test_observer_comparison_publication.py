# mypy: ignore-errors
"""Pure comparison fold: native windows, candidate scope, and explicit gaps."""

from __future__ import annotations

from analysis.macro_society_contract import MacroSocietyLane
from experiments.observer_comparison_capture import ComparisonCaptureEvidence
from experiments.observer_comparison_publication import (
    build_observer_comparison_snapshots,
)
from simulation.observer_comparison import (
    ComparisonCoverage,
    ComparisonFamily,
    ComparisonReason,
    ComparisonView,
)
from simulation.observer_comparison_evidence import (
    ComparisonBatchEvents,
    ComparisonBoundaryFrame,
    ComparisonEdge,
    ComparisonForecastRow,
    ComparisonOwnerFrame,
)
from simulation.resilience_evidence import (
    OwnerLaneState,
    ResilienceBodyRow,
    ResilienceExchangeRow,
    ResilienceOwnerKeys,
    ResilienceShockReceiptRow,
    ResilienceStockRow,
)

RUN_ID = "run-comparison-1"
BODY_IDS = ("body-1", "body-2", "body-3", "body-4", "body-5")
AGENT_IDS = ("agent-1", "agent-2", "agent-3", "agent-4", "agent-5")


def _edge(
    lane: MacroSocietyLane, source: str, target: str, tick: int
) -> ComparisonEdge:
    return ComparisonEdge(
        lane=lane.value,
        source=source,
        target=target,
        tick=tick,
    )


def _window_edges(tick: int) -> tuple[ComparisonEdge, ...]:
    members = BODY_IDS[:4]
    pairs = tuple(
        (members[left], members[right])
        for left in range(len(members))
        for right in range(left + 1, len(members))
    )
    return tuple(
        [
            *(
                _edge(MacroSocietyLane.COMMUNICATION, source, target, tick)
                for source, target in pairs
            ),
            *(
                _edge(MacroSocietyLane.INTERACTION, target, source, tick)
                for source, target in pairs
            ),
        ]
    )


def _body(
    index: int, *, living: bool = True, location_id: str = "loc-1"
) -> ResilienceBodyRow:
    return ResilienceBodyRow(
        body_id=BODY_IDS[index],
        agent_id=AGENT_IDS[index],
        living=living,
        held_item_count=0,
        region_id=None,
        location_id=location_id,
    )


def _stock(
    stock_id: str,
    *,
    kind: str = "water",
    unit: str = "litre",
    quantity: int = 100,
    capacity: int = 200,
    location_id: str = "loc-1",
) -> ResilienceStockRow:
    return ResilienceStockRow(
        stock_id=stock_id,
        resource_kind=kind,
        unit=unit,
        quantity_tenths=quantity,
        effective_capacity_tenths=capacity,
        location_id=location_id,
    )


def _owner(
    index: int,
    *,
    living: bool = True,
    institution_state: OwnerLaneState = OwnerLaneState.COMPLETE,
    knowledge_state: OwnerLaneState = OwnerLaneState.COMPLETE,
    concepts: tuple[str, ...] = (),
    keys: tuple[str, ...] = (),
) -> ResilienceOwnerKeys:
    return ResilienceOwnerKeys(
        agent_id=AGENT_IDS[index],
        body_id=BODY_IDS[index],
        living=living,
        institution_state=institution_state,
        knowledge_state=knowledge_state,
        recognized_concept_ids=concepts,
        active_content_keys=keys,
    )


def _owner_frame(
    *,
    living_range: tuple[int, ...] = (0, 1, 2, 3),
    cultural: bool = True,
    science: bool = True,
) -> ComparisonOwnerFrame:
    owners = tuple(
        _owner(
            index,
            living=True,
            concepts=(f"concept-{index}",),
            keys=(f"technique-{index}",),
        )
        for index in living_range
    )
    if 3 not in living_range:
        owners = (
            *owners,
            _owner(
                3,
                living=False,
                institution_state=OwnerLaneState.OFF,
                knowledge_state=OwnerLaneState.OFF,
            ),
        )
    forecasts = (
        ComparisonForecastRow(
            owner_id=AGENT_IDS[0],
            case_id="case-1",
            issued_tick=5,
            target_tick=7,
            observed=True,
        ),
        ComparisonForecastRow(
            owner_id=AGENT_IDS[0],
            case_id="case-2",
            issued_tick=40,
            target_tick=70,
            observed=False,
        ),
    )
    return ComparisonOwnerFrame(
        owners=owners,
        cultural_traits=(
            ((AGENT_IDS[0], "practice:one"), (AGENT_IDS[1], "term:two"))
            if cultural
            else ()
        ),
        cultural_observed_owner_ids=((AGENT_IDS[0], AGENT_IDS[1]) if cultural else ()),
        culture_channel=(OwnerLaneState.COMPLETE if cultural else OwnerLaneState.OFF),
        forecasts=forecasts if science else (),
        science_observed_owner_ids=((AGENT_IDS[0],) if science else ()),
        science_channel=(OwnerLaneState.COMPLETE if science else OwnerLaneState.OFF),
    )


def _frame(
    tick: int,
    *,
    bodies: tuple[ResilienceBodyRow, ...],
    stocks: tuple[ResilienceStockRow, ...] = (),
    owner: ComparisonOwnerFrame | None = None,
    ecology: OwnerLaneState = OwnerLaneState.COMPLETE,
) -> ComparisonBoundaryFrame:
    return ComparisonBoundaryFrame(
        boundary_tick=tick,
        revision=tick,
        body_projection_hash=None,
        history_length=0,
        ecology_channel=ecology,
        bodies=bodies,
        stocks=stocks,
        owner=owner,
    )


def _exchange(
    tick: int, actor: str, counterparty: str, sequence: int = 0
) -> ResilienceExchangeRow:
    return ResilienceExchangeRow(
        event_id=f"event-{tick}-{sequence}",
        tick=tick,
        sequence=sequence,
        venue_location_id="loc-1",
        item_ids=(f"item-{tick}-{sequence}",),
        actor_id=actor,
        counterparty_id=counterparty,
    )


def _shock(tick: int, *, outcome: str = "applied") -> ResilienceShockReceiptRow:
    return ResilienceShockReceiptRow(
        event_id=f"shock-event-{tick}",
        tick=tick,
        sequence=0,
        rule_id="flood",
        kind="flood_like",
        origin="scheduled",
        outcome=outcome,
    )


def _batch(
    tick: int,
    *,
    edges: tuple[ComparisonEdge, ...] = (),
    exchanges: tuple[ResilienceExchangeRow, ...] = (),
    shocks: tuple[ResilienceShockReceiptRow, ...] = (),
) -> ComparisonBatchEvents:
    return ComparisonBatchEvents(
        tick=tick,
        resulting_revision=tick + 1,
        edges=edges,
        exchanges=exchanges,
        shocks=shocks,
        event_count=len(edges) + len(exchanges) + len(shocks),
    )


def _evidence(
    *, head: int = 64, gaps: tuple[int, ...] = ()
) -> ComparisonCaptureEvidence:
    frames = {
        0: _frame(0, bodies=tuple(_body(i) for i in range(4))),
        32: _frame(
            32,
            bodies=tuple(_body(i) for i in range(4)),
            stocks=(
                _stock("stock-1", quantity=100, capacity=200),
                _stock("stock-2", quantity=50, capacity=100),
                _stock(
                    "stock-3",
                    kind="water",
                    unit="kilogram",
                    quantity=70,
                    capacity=140,
                    location_id="loc-2",
                ),
            ),
            owner=_owner_frame(),
        ),
        40: _frame(40, bodies=tuple(_body(i) for i in range(4))),
        41: _frame(
            41,
            bodies=(_body(0), _body(1), _body(2), _body(3, living=False)),
        ),
        48: _frame(
            48,
            bodies=(_body(0), _body(1), _body(2), _body(3, living=False)),
        ),
        64: _frame(
            64,
            bodies=(_body(0), _body(1), _body(2), _body(3, living=False)),
            stocks=(
                _stock("stock-1", quantity=90, capacity=200),
                _stock("stock-2", quantity=40, capacity=100),
                _stock(
                    "stock-3",
                    kind="water",
                    unit="kilogram",
                    quantity=60,
                    capacity=140,
                    location_id="loc-2",
                ),
            ),
            owner=_owner_frame(living_range=(0, 1, 2)),
        ),
    }
    batches = {tick: _batch(tick) for tick in range(head) if tick not in gaps}
    batches[11] = _batch(11, edges=_window_edges(11))
    batches[31] = _batch(
        31,
        edges=_window_edges(31),
        exchanges=(_exchange(31, BODY_IDS[0], BODY_IDS[1]),),
    )
    batches[32] = _batch(32, exchanges=(_exchange(32, BODY_IDS[0], BODY_IDS[4]),))
    batches[41] = _batch(
        41,
        edges=_window_edges(41),
        exchanges=(_exchange(41, BODY_IDS[0], BODY_IDS[4]),),
    )
    batches[40] = _batch(40, shocks=(_shock(40),))
    batches[48] = _batch(48, shocks=(_shock(48),))
    return ComparisonCaptureEvidence(
        run_id=RUN_ID,
        head_boundary=head,
        predecessor_commit_hash="a" * 64,
        frames=tuple(frames[tick] for tick in sorted(frames) if tick <= head),
        batches=tuple(batches[tick] for tick in sorted(batches) if tick < head),
        seal_reason=None,
    )


def _series(snapshot: object, family: ComparisonFamily, indicator: str, scope: str):
    return next(
        item
        for item in snapshot.series
        if item.family is family
        and item.indicator_id == indicator
        and item.scope.key == scope
    )


def test_bundle_has_independent_projection_catalogues() -> None:
    bundle = build_observer_comparison_snapshots(_evidence())
    assert bundle.objective.view is ComparisonView.OBJECTIVE
    assert bundle.researcher.view is ComparisonView.RESEARCHER
    assert bundle.objective.scope_catalogue == (f"run:{RUN_ID}",)
    assert len(bundle.researcher.scopes) == 2
    assert any(scope.candidate_id for scope in bundle.researcher.scopes)
    assert bundle.objective.revision != bundle.researcher.revision
    assert all(
        indicator.indicator_id != "owner_recognized_institution_concepts"
        for indicator in bundle.objective.indicators
    )


def test_fixed_windows_attribute_tick_31_and_32_separately() -> None:
    bundle = build_observer_comparison_snapshots(_evidence())
    candidate_scope = next(
        scope.key
        for scope in bundle.researcher.scopes
        if scope.kind.value == "candidate"
    )
    exchanges = _series(
        bundle.researcher,
        ComparisonFamily.ECONOMY,
        "completed_exchanges",
        candidate_scope,
    )
    values = [sample.value for sample in exchanges.samples]
    assert values[0] == 1
    assert values[1] == 0


def test_candidate_population_and_stock_use_native_membership() -> None:
    bundle = build_observer_comparison_snapshots(_evidence())
    candidate_scope = next(
        scope.key
        for scope in bundle.researcher.scopes
        if scope.kind.value == "candidate"
    )
    population = _series(
        bundle.researcher,
        ComparisonFamily.POPULATION,
        "living_bodies",
        candidate_scope,
    )
    assert [sample.value for sample in population.samples] == [4, 3]
    stock = next(
        item
        for item in bundle.researcher.series
        if item.family is ComparisonFamily.RESOURCE_SUSTAINABILITY
        and item.indicator_id == "managed_stock_quantity"
        and item.scope.key == candidate_scope
        and item.stratum is not None
        and item.stratum.unit == "litre"
    )
    assert [sample.value for sample in stock.samples] == [150, 130]
    assert stock.stratum is not None
    assert stock.stratum.unit == "litre"


def test_stock_units_stay_on_independent_axes() -> None:
    bundle = build_observer_comparison_snapshots(_evidence())
    run_series = [
        item
        for item in bundle.researcher.series
        if item.indicator_id == "managed_stock_quantity"
        and item.scope.key == f"run:{RUN_ID}"
    ]
    assert {item.stratum.unit for item in run_series if item.stratum} == {
        "litre",
        "kilogram",
    }


def test_unverified_middle_window_is_explicit_gap() -> None:
    bundle = build_observer_comparison_snapshots(_evidence(gaps=(50,)))
    run_population = _series(
        bundle.researcher,
        ComparisonFamily.POPULATION,
        "living_bodies",
        f"run:{RUN_ID}",
    )
    assert run_population.samples[1].coverage is ComparisonCoverage.UNAVAILABLE
    assert run_population.samples[1].reason is ComparisonReason.PROJECTION_GAP


def test_verified_zero_population_is_complete_zero() -> None:
    evidence = _evidence()
    frames = list(evidence.frames)
    frames = [
        _frame(0, bodies=()) if frame.boundary_tick == 0 else frame for frame in frames
    ]
    frames = [
        _frame(32, bodies=(), owner=_owner_frame())
        if frame.boundary_tick == 32
        else frame
        for frame in frames
    ]
    bundle = build_observer_comparison_snapshots(
        ComparisonCaptureEvidence(
            run_id=evidence.run_id,
            head_boundary=evidence.head_boundary,
            predecessor_commit_hash=evidence.predecessor_commit_hash,
            frames=tuple(frames),
            batches=evidence.batches,
            seal_reason=None,
        )
    )
    population = _series(
        bundle.researcher,
        ComparisonFamily.POPULATION,
        "living_bodies",
        f"run:{RUN_ID}",
    )
    assert population.samples[0].value == 0
    assert population.samples[0].coverage is ComparisonCoverage.COMPLETE


def test_resilience_retains_fixed_cohort_and_censors_at_next_shock() -> None:
    bundle = build_observer_comparison_snapshots(_evidence())
    resilience = _series(
        bundle.researcher,
        ComparisonFamily.RESILIENCE,
        "pre_shock_cohort_retention_milli",
        f"run:{RUN_ID}",
    )
    assert resilience.samples[0].value == 750
    assert resilience.samples[0].shock_offset == 1
    assert resilience.samples[-1].reason is ComparisonReason.RIGHT_CENSORED
    assert resilience.samples[-1].coverage is ComparisonCoverage.UNAVAILABLE


def test_science_does_not_count_late_outcomes_at_earlier_close() -> None:
    bundle = build_observer_comparison_snapshots(_evidence())
    issued = _series(
        bundle.researcher,
        ComparisonFamily.SCIENTIFIC_MODELS,
        "issued_model_forecasts",
        f"run:{RUN_ID}",
    )
    observed = _series(
        bundle.researcher,
        ComparisonFamily.SCIENTIFIC_MODELS,
        "forecasts_with_observed_outcomes",
        f"run:{RUN_ID}",
    )
    assert [sample.value for sample in issued.samples] == [1, 1]
    assert [sample.value for sample in observed.samples] == [1, 0]


def test_institution_and_culture_lanes_expose_owner_coverage() -> None:
    bundle = build_observer_comparison_snapshots(_evidence())
    institutions = _series(
        bundle.researcher,
        ComparisonFamily.INSTITUTIONS,
        "owner_recognized_institution_concepts",
        f"run:{RUN_ID}",
    )
    culture = _series(
        bundle.researcher,
        ComparisonFamily.CULTURE,
        "living_owner_cultural_trait_pairs",
        f"run:{RUN_ID}",
    )
    assert institutions.samples[0].value == 4
    assert institutions.samples[0].observed == 4
    assert culture.samples[0].value == 2
    assert culture.samples[1].value == 2


def test_candidate_absent_window_is_unavailable_not_zero() -> None:
    evidence = _evidence()
    batches = tuple(
        _batch(batch.tick, edges=(), exchanges=batch.exchanges, shocks=batch.shocks)
        if batch.tick == 41
        else batch
        for batch in evidence.batches
    )
    bundle = build_observer_comparison_snapshots(
        ComparisonCaptureEvidence(
            run_id=evidence.run_id,
            head_boundary=evidence.head_boundary,
            predecessor_commit_hash=evidence.predecessor_commit_hash,
            frames=evidence.frames,
            batches=batches,
            seal_reason=None,
        )
    )
    candidate_scope = next(
        scope.key for scope in bundle.researcher.scopes if scope.candidate_id
    )
    for family, indicator in (
        (ComparisonFamily.POPULATION, "living_bodies"),
        (ComparisonFamily.INSTITUTIONS, "owner_recognized_institution_concepts"),
        (ComparisonFamily.ECONOMY, "completed_exchanges"),
    ):
        series = _series(bundle.researcher, family, indicator, candidate_scope)
        absent = series.samples[1]
        assert absent.coverage is ComparisonCoverage.UNAVAILABLE
        assert absent.reason is ComparisonReason.CANDIDATE_ABSENT
        assert absent.value is None
    stock = next(
        item
        for item in bundle.researcher.series
        if item.scope.key == candidate_scope
        and item.indicator_id == "managed_stock_quantity"
        and item.stratum is not None
        and item.stratum.unit == "litre"
    )
    assert stock.samples[1].coverage is ComparisonCoverage.UNAVAILABLE
    assert stock.samples[1].reason is ComparisonReason.CANDIDATE_ABSENT
    assert stock.samples[1].value is None


def test_pre_shock_retention_uses_preceding_living_roster() -> None:
    evidence = _evidence()
    frames = []
    for frame in evidence.frames:
        if frame.boundary_tick == 40:
            frames.append(_frame(40, bodies=(_body(0), _body(1), _body(2))))
        else:
            frames.append(frame)
    frames.append(_frame(39, bodies=tuple(_body(index) for index in range(4))))
    bundle = build_observer_comparison_snapshots(
        ComparisonCaptureEvidence(
            run_id=evidence.run_id,
            head_boundary=evidence.head_boundary,
            predecessor_commit_hash=evidence.predecessor_commit_hash,
            frames=tuple(sorted(frames, key=lambda frame: frame.boundary_tick)),
            batches=evidence.batches,
            seal_reason=None,
        )
    )
    retention = _series(
        bundle.researcher,
        ComparisonFamily.RESILIENCE,
        "pre_shock_cohort_retention_milli",
        f"run:{RUN_ID}",
    )
    first = retention.samples[0]
    assert first.value == 750
    assert first.denominator == 4
    assert first.observed == 3


def test_snapshot_round_trip_through_publication_codec() -> None:
    from simulation.observer_comparison import (
        decode_comparison_snapshot,
        encode_comparison_snapshot,
    )

    bundle = build_observer_comparison_snapshots(_evidence())
    for snapshot in (bundle.objective, bundle.researcher):
        assert (
            decode_comparison_snapshot(encode_comparison_snapshot(snapshot)) == snapshot
        )
