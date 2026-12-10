"""Integration smoke for the V4-67 long-history composition."""

from __future__ import annotations

from dataclasses import replace

import pytest
from tests.unit.open_ended_helpers import assignment

from experiments.open_ended_benchmark_execution import (
    execute_open_ended_assignment,
    verify_objective_twin,
)
from experiments.open_ended_benchmark_long_history import (
    HISTORY_CONFIG_FAMILY,
    SMOKE_HORIZON_TICKS,
    V63_REGIONS_REJECTION,
    extractors,
    history_fact_collector,
    resolve_history_config,
    resolve_history_shock_config,
)
from experiments.open_ended_benchmark_models import OpenEndedCheckStatus
from experiments.open_ended_benchmark_suite import get_case

pytestmark = pytest.mark.integration


async def test_long_history_smoke_replays_and_rejects_short_coverage() -> None:
    case = get_case("open-ended-history")
    assert [variant.variant_id for variant in case.variants] == ["autonomous"]
    base_assignment = assignment("open-ended-history", "autonomous")
    smoke_assignment = replace(base_assignment, horizon_ticks=SMOKE_HORIZON_TICKS)
    config = resolve_history_config(
        seed=smoke_assignment.seed, horizon_ticks=SMOKE_HORIZON_TICKS
    )
    assert config.experiment is None
    assert config.schema_version == "runner-config-v60"
    assert config.regions_migration is not None
    assert len(config.regions_migration.regions) >= 3
    assert len(config.regions_migration.routes) >= 1
    assert config.generational_run is not None
    assert config.population_lifecycle is not None
    assert config.new_agent_initialization is not None
    assert config.stop_policy.stop_on_all_agents_terminal is False
    assert config.ecological_resources is not None
    assert config.bounded_experimentation is not None
    flags = config.v4_capability_flags
    assert flags.organizations is True
    assert flags.formal_rules is True
    assert flags.diplomacy is True
    assert flags.science is True
    assert flags.markets_credit is True
    assert flags.ecological_feedback is True
    assert flags.epidemics is True
    assert flags.disasters is False
    assert all(not agent.initial_goals for agent in config.agents)

    collector_a = history_fact_collector()
    collector_b = history_fact_collector()
    first = await execute_open_ended_assignment(
        smoke_assignment, config, fact_collector=collector_a
    )
    second = await execute_open_ended_assignment(
        smoke_assignment, config, fact_collector=collector_b
    )
    verify_objective_twin(first, second)
    collector_a.mark_replay_verified()
    first = replace(
        first,
        case_facts={
            **dict(first.case_facts),
            **collector_a.final_facts(first.result),
            "history.replay_verified": True,
        },
    )
    assert first.ticks_committed == SMOKE_HORIZON_TICKS
    assert first.boundaries
    assert len(first.boundaries) == SMOKE_HORIZON_TICKS + 1
    assert first.fact("history.config_family") == HISTORY_CONFIG_FAMILY
    assert first.fact("history.named_macro_outcome_required") is False
    assert first.fact("history.v63_regions_rejection") == V63_REGIONS_REJECTION
    routes = first.fact("history.route_opportunities")
    assert isinstance(routes, tuple) and routes
    cohorts = first.fact("history.cohort_boundaries")
    assert isinstance(cohorts, tuple)
    windows = first.fact("history.window_ticks")
    assert isinstance(windows, tuple) and windows
    lanes = first.fact("history.authority_lanes")
    assert isinstance(lanes, tuple)
    assert "regions_migration" in lanes
    assert "ecological_resources" in lanes
    assert "science" in lanes

    horizon = extractors()["open-ended-history-horizon"]
    receipt = horizon(first)
    assert receipt.status is OpenEndedCheckStatus.FAIL
    assert receipt.reason_code == "horizon_or_replay_short"

    no_macro = extractors()["open-ended-history-no-scripted-macro"](first)
    assert no_macro.status is OpenEndedCheckStatus.PASS

    shock = resolve_history_shock_config(
        seed=smoke_assignment.seed, horizon_ticks=SMOKE_HORIZON_TICKS
    )
    assert shock.schema_version == "runner-config-v63"
    assert shock.disasters is not None
    assert shock.regions_migration is None
    assert shock.v4_capability_flags.disasters is True
