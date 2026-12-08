"""Frozen measurement plan for the V4-67 open-ended population envelope.

The module is benchmark-only. It composes the Task 12 fidelity arms with a
co-location-bounded site roster and declares the mandatory populations, seeds,
budgets and capacity gate before any attempt runs. Simulation authority is not
touched: every cell builds an ordinary ``SimulationRunnerConfig``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Final

from agents.models import AgentId
from simulation.runner_models import (
    CognitionTraceSpec,
    ProspectiveImaginationMode,
    RunnerCheckpointPolicy,
    RunnerPersistenceSpec,
    SimulationRunnerConfig,
)
from simulation.runner_serialization import (
    decode_runner_config,
    encode_runner_config,
    runner_config_fingerprint,
    scenario_fingerprint,
)
from tests.benchmarks.v4_open_ended_fidelity import build_fidelity_arms
from tests.simulation_helpers import make_location, make_resource, make_weather
from world.identifiers import EntityId
from world.values import ResourceKind

PLAN_SCHEMA: Final[str] = "v4-open-ended-population-plan-v1"
MANIFEST_SCHEMA: Final[str] = "v4-open-ended-population-manifest-v1"
ATTEMPT_SCHEMA: Final[str] = "v4-open-ended-population-attempt-v1"
WORKER_SCHEMA: Final[str] = "v4-open-ended-population-worker-v1"
REPORT_SCHEMA: Final[str] = "v4-open-ended-population-report-v1"
REQUEST_SCHEMA: Final[str] = "v4-open-ended-population-request-v1"

MEASUREMENT_LAYOUT_ID: Final[str] = "open-ended-population-sites-v1"
POPULATION_SEEDS: Final[tuple[int, ...]] = (23, 47, 89)
POPULATION_TICKS: Final[int] = 256
REFERENCE_SIZES: Final[tuple[int, ...]] = (32, 64)
TARGET_SIZES: Final[tuple[int, ...]] = (128, 256)
HIGHER_TIERS: Final[tuple[int, ...]] = (512, 1024, 2048)
CAPACITY_TIER: Final[int] = 256
LIVE_OWNER_FLOOR: Final[int] = 200
SITES_PER_COLOCATION: Final[int] = 8
WARMUP_TICKS: Final[int] = 32
CHECKPOINT_CADENCE_TICKS: Final[int] = 32
ROUTING_SIZES: Final[tuple[int, ...]] = (128,)

REVIEWED_ARMS: Final[tuple[str, ...]] = (
    "reviewed-high",
    "reviewed-lod",
    "reviewed-event",
    "reviewed-routine",
    "reviewed-scheduler",
    "reviewed-combined",
)
PROVIDER_ARMS: Final[tuple[str, ...]] = (
    "routing-single",
    "routing",
    "routing-scheduler",
)
TREATMENT_ARMS: Final[dict[str, tuple[str, ...]]] = {
    "lod-v64": ("reviewed-lod",),
    "event-driven-v65": ("reviewed-event",),
    "routine-v66": ("reviewed-routine",),
    "scheduler-v67": ("reviewed-scheduler",),
    "routing-v68": ("routing",),
}
BUDGETS: Final[dict[str, object]] = {
    "warmup_ticks": WARMUP_TICKS,
    "tick_p95_ms": 1000,
    "worker_rss_bytes": 3 * 1024**3,
    "wall_seconds": 900,
    "query_p95_ms": 250,
    "query_min_samples": 30,
    "artifact_bytes": 2 * 1024**3,
    "process_tree_hard_cap_bytes": 4 * 1024**3,
    "higher_tiers_require_qualified_lower": True,
}
REPLAY_BOUNDARIES: Final[tuple[int, ...]] = (1, 32, 64, 96, 128, 160, 192, 224, 256)


@dataclass(frozen=True, slots=True)
class PopulationMeasurementCell:
    """One frozen measurement cell."""

    tier: str
    arm_id: str
    family: str
    founders: int
    seed: int
    ticks: int = POPULATION_TICKS
    durable: bool = False

    def __post_init__(self) -> None:
        if self.family not in {"reviewed_v4", "provider_capable"}:
            raise ValueError("invalid_measurement_family")
        if self.seed not in POPULATION_SEEDS:
            raise ValueError("invalid_measurement_seed")
        if not 1 <= self.ticks <= POPULATION_TICKS:
            raise ValueError("invalid_measurement_horizon")
        if self.founders not in (*REFERENCE_SIZES, *TARGET_SIZES, *HIGHER_TIERS):
            raise ValueError("invalid_measurement_size")
        if type(self.tier) is not str or not self.tier:
            raise ValueError("invalid_measurement_tier")
        if type(self.durable) is not bool:
            raise ValueError("invalid_measurement_durability")
        allowed = REVIEWED_ARMS if self.family == "reviewed_v4" else PROVIDER_ARMS
        if self.arm_id not in allowed:
            raise ValueError("invalid_measurement_arm")

    @property
    def run_id(self) -> str:
        durability = "d" if self.durable else "m"
        return f"run-v467-pop-{self.tier}-{self.arm_id}-{self.seed}-{durability}"

    def identity(self) -> dict[str, object]:
        return {
            "layout": MEASUREMENT_LAYOUT_ID,
            "tier": self.tier,
            "family": self.family,
            "arm_id": self.arm_id,
            "founders": self.founders,
            "seed": self.seed,
            "ticks": self.ticks,
            "durable": self.durable,
        }

    def manifest(self, config: SimulationRunnerConfig) -> dict[str, object]:
        return {
            **self.identity(),
            "run_id": self.run_id,
            "config_fingerprint": runner_config_fingerprint(config),
            "scenario_fingerprint": scenario_fingerprint(config),
            "config_bytes": len(encode_runner_config(config)),
            "wire_schema_version": config.wire_schema_version,
            "sites": len(config.scenario.locations),
            "agents": len(config.agents),
            "sites_per_colocation": SITES_PER_COLOCATION,
            "checkpoint_cadence": config.persistence.checkpoint.cadence_ticks,
        }


def _site_count(founders: int) -> int:
    return max(4, math.ceil(founders / SITES_PER_COLOCATION))


def scale_site_roster(
    config: SimulationRunnerConfig, founders: int
) -> SimulationRunnerConfig:
    """Spread founders over enough sites to bound per-tick candidate growth.

    This is a benchmark fixture adaptation, not a domain change. Every arm of a
    size uses the same roster, stock ratio and ring adjacency.
    """
    count = _site_count(founders)
    identifiers = tuple(f"loc-fid-{index:02d}" for index in range(count))
    capacity = founders + 8
    locations = tuple(
        make_location(
            location_id,
            name=location_id.removeprefix("loc-fid-"),
            adjacent=(identifiers[index - 1], identifiers[(index + 1) % count]),
            body_capacity=capacity,
            item_capacity=capacity * 2,
        )
        for index, location_id in enumerate(identifiers)
    )
    bodies = tuple(
        replace(body, location_id=EntityId(identifiers[index % count]))
        for index, body in enumerate(config.scenario.bodies)
    )
    quantity = float(16 * max(1, founders // count))
    resources = tuple(
        make_resource(
            f"res-fid-{kind.value}-{location}",
            name=kind.value,
            kind=kind,
            location_id=location,
            quantity=quantity,
            maximum_quantity=quantity,
            unit=unit,
        )
        for location in identifiers
        for kind, unit in (
            (ResourceKind.FOOD, "portions"),
            (ResourceKind.WATER, "litres"),
        )
    )
    return replace(
        config,
        scenario=replace(
            config.scenario,
            locations=locations,
            bodies=bodies,
            resources=resources,
            weather=tuple(make_weather(location) for location in identifiers),
        ),
    )


def _enable_routing_measurement(
    config: SimulationRunnerConfig,
) -> SimulationRunnerConfig:
    """Make the provider-capable family actually exercise routed selectors.

    The frozen arm keeps the deterministic disabled adapter, so this measures
    routing decisions and model names without inventing transport latency or
    billing. Exact recorded replay remains a separate provider capability.
    """
    return replace(
        config,
        schema_version="runner-config-v7",
        cognition_trace=CognitionTraceSpec(enabled=True),
        agents=tuple(
            replace(
                agent,
                cognition=replace(
                    agent.cognition,
                    prospective_mode=ProspectiveImaginationMode.LLM_ASSISTED,
                ),
            )
            for agent in config.agents
        ),
    )


def build_measurement_config(cell: PopulationMeasurementCell) -> SimulationRunnerConfig:
    """Build one exact, round-trippable measurement config."""
    arms = {
        arm.arm_id: arm
        for arm in build_fidelity_arms(
            seed=cell.seed, founders=cell.founders, ticks=cell.ticks
        )
    }
    arm = arms[cell.arm_id]
    if arm.family != cell.family:
        raise ValueError("measurement_family_mismatch")
    config = scale_site_roster(arm.config, cell.founders)
    if cell.family == "provider_capable":
        config = _enable_routing_measurement(config)
    if cell.durable:
        config = replace(
            config,
            persistence=RunnerPersistenceSpec(
                durable=True,
                checkpoint=RunnerCheckpointPolicy(
                    True, CHECKPOINT_CADENCE_TICKS
                ),
            ),
        )
    payload = encode_runner_config(config)
    decoded = decode_runner_config(payload)
    if encode_runner_config(decoded) != payload:
        raise ValueError("measurement_config_roundtrip_mismatch")
    if len(decoded.agents) != cell.founders:
        raise ValueError("measurement_founder_mismatch")
    if {agent.agent_id for agent in decoded.agents} != {
        AgentId(f"agent-fid-{index:04d}") for index in range(cell.founders)
    }:
        raise ValueError("measurement_owner_identity_mismatch")
    return decoded


def nearest_rank(samples: list[float], fraction: float) -> float:
    if not samples or not 0 < fraction <= 1:
        raise ValueError("invalid_percentile")
    if any(
        type(value) not in (int, float)
        or not math.isfinite(value)
        or value < 0
        for value in samples
    ):
        raise ValueError("invalid_percentile_sample")
    return sorted(samples)[math.ceil(len(samples) * fraction) - 1]


def arm_order(seed: int) -> tuple[str, ...]:
    """Rotate arm order deterministically by seed; reverse on odd indexes."""
    index = POPULATION_SEEDS.index(seed)
    ordered = REVIEWED_ARMS[index % len(REVIEWED_ARMS):] + REVIEWED_ARMS[
        : index % len(REVIEWED_ARMS)
    ]
    return tuple(reversed(ordered)) if index % 2 else ordered


def reference_cells() -> tuple[PopulationMeasurementCell, ...]:
    return tuple(
        PopulationMeasurementCell(
            tier=f"reference-{size}",
            arm_id="reviewed-high",
            family="reviewed_v4",
            founders=size,
            seed=seed,
        )
        for size in REFERENCE_SIZES
        for seed in POPULATION_SEEDS
    )


def target_cells() -> tuple[PopulationMeasurementCell, ...]:
    return tuple(
        PopulationMeasurementCell(
            tier=f"target-{size}",
            arm_id=arm,
            family="reviewed_v4",
            founders=size,
            seed=seed,
            durable=True,
        )
        for size in TARGET_SIZES
        for seed in POPULATION_SEEDS
        for arm in arm_order(seed)
    )


def routing_cells() -> tuple[PopulationMeasurementCell, ...]:
    return tuple(
        PopulationMeasurementCell(
            tier=f"routing-{size}",
            arm_id=arm,
            family="provider_capable",
            founders=size,
            seed=seed,
        )
        for size in ROUTING_SIZES
        for seed in POPULATION_SEEDS
        for arm in PROVIDER_ARMS
    )


def plan_document() -> dict[str, object]:
    return {
        "schema": PLAN_SCHEMA,
        "layout": MEASUREMENT_LAYOUT_ID,
        "seeds": POPULATION_SEEDS,
        "ticks": POPULATION_TICKS,
        "reference_sizes": REFERENCE_SIZES,
        "target_sizes": TARGET_SIZES,
        "higher_tiers": HIGHER_TIERS,
        "capacity_tier": CAPACITY_TIER,
        "live_owner_floor": LIVE_OWNER_FLOOR,
        "sites_per_colocation": SITES_PER_COLOCATION,
        "warmup_ticks": WARMUP_TICKS,
        "reviewed_arms": REVIEWED_ARMS,
        "provider_arms": PROVIDER_ARMS,
        "treatment_arms": TREATMENT_ARMS,
        "budgets": BUDGETS,
        "replay_boundaries": REPLAY_BOUNDARIES,
        "arm_order": {str(seed): arm_order(seed) for seed in POPULATION_SEEDS},
    }


__all__ = [
    "ATTEMPT_SCHEMA",
    "BUDGETS",
    "CAPACITY_TIER",
    "HIGHER_TIERS",
    "LIVE_OWNER_FLOOR",
    "MANIFEST_SCHEMA",
    "MEASUREMENT_LAYOUT_ID",
    "PLAN_SCHEMA",
    "POPULATION_SEEDS",
    "POPULATION_TICKS",
    "PROVIDER_ARMS",
    "REFERENCE_SIZES",
    "REPLAY_BOUNDARIES",
    "REPORT_SCHEMA",
    "REQUEST_SCHEMA",
    "REVIEWED_ARMS",
    "ROUTING_SIZES",
    "SITES_PER_COLOCATION",
    "TARGET_SIZES",
    "TREATMENT_ARMS",
    "WARMUP_TICKS",
    "WORKER_SCHEMA",
    "PopulationMeasurementCell",
    "arm_order",
    "build_measurement_config",
    "nearest_rank",
    "plan_document",
    "reference_cells",
    "routing_cells",
    "scale_site_roster",
    "target_cells",
]
