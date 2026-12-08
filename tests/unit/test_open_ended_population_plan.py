"""Unit tests for the frozen V4-67 population measurement plan."""

from __future__ import annotations

import pytest

from tests.benchmarks.v4_open_ended_population import (
    BUDGETS,
    CAPACITY_TIER,
    HIGHER_TIERS,
    LIVE_OWNER_FLOOR,
    POPULATION_SEEDS,
    POPULATION_TICKS,
    PROVIDER_ARMS,
    REFERENCE_SIZES,
    REVIEWED_ARMS,
    TARGET_SIZES,
    PopulationMeasurementCell,
    arm_order,
    build_measurement_config,
    nearest_rank,
    plan_document,
    scale_site_roster,
)


def test_plan_freezes_mandatory_matrix() -> None:
    plan = plan_document()
    assert POPULATION_SEEDS == (23, 47, 89)
    assert POPULATION_TICKS == 256
    assert REFERENCE_SIZES == (32, 64)
    assert TARGET_SIZES == (128, 256)
    assert CAPACITY_TIER == 256
    assert LIVE_OWNER_FLOOR == 200
    assert HIGHER_TIERS == (512, 1024, 2048)
    assert plan["budgets"] is BUDGETS
    assert plan["capacity_tier"] == CAPACITY_TIER
    assert plan["live_owner_floor"] == LIVE_OWNER_FLOOR


def test_arm_order_rotates_and_reverses_by_seed() -> None:
    assert arm_order(23) == REVIEWED_ARMS
    assert arm_order(47)[0] == "reviewed-high"
    assert arm_order(47)[1:] == tuple(reversed(REVIEWED_ARMS[1:]))
    assert arm_order(89)[0] == "reviewed-event"


def test_measurement_configs_spread_founders_and_round_trip() -> None:
    for founders in (32, 128, 256):
        for arm in ("reviewed-high", "reviewed-event", "reviewed-combined"):
            cell = PopulationMeasurementCell(
                f"target-{founders}", arm, "reviewed_v4", founders, 23, 16
            )
            config = build_measurement_config(cell)
            assert len(config.agents) == founders
            assert len(config.scenario.locations) == max(4, founders // 8)
            assert config.wire_schema_version in {
                "runner-config-v4",
                "runner-config-v65",
                "runner-config-v67",
            }


def test_routing_measurement_uses_provider_family_without_transport() -> None:
    for arm in PROVIDER_ARMS:
        cell = PopulationMeasurementCell(
            "routing-128", arm, "provider_capable", 128, 23, 16
        )
        config = build_measurement_config(cell)
        assert config.cognition_trace is not None and config.cognition_trace.enabled
        assert config.provider.model is not None
        assert all(
            agent.cognition.prospective_mode.value != "disabled"
            for agent in config.agents
        )
    with pytest.raises(ValueError, match="invalid_measurement_arm"):
        PopulationMeasurementCell(
            "routing-128", "reviewed-high", "provider_capable", 128, 23, 16
        )


def test_site_roster_preserves_stock_ratio() -> None:
    cell = PopulationMeasurementCell(
        "reference-32", "reviewed-high", "reviewed_v4", 32, 23, 16
    )
    config = scale_site_roster(build_measurement_config(cell), 32)
    totals = sum(row.quantity for row in config.scenario.resources)
    assert totals == 16 * 4 * 2 * 8


def test_nearest_rank_is_nearest_rank() -> None:
    assert nearest_rank([1.0, 2.0, 3.0, 4.0], 0.5) == 2.0
    assert nearest_rank([1.0, 2.0, 3.0, 4.0], 0.95) == 4.0
    with pytest.raises(ValueError, match="invalid_percentile_sample"):
        nearest_rank([1.0, float("nan")], 0.5)
