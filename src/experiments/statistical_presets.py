"""Registered reusable V4 mechanism presets for statistical studies.

Each preset builds one trusted control and one or more ordered treatment levels
from a native V4 fixture under a fixed template seed, a preset-specific
stochastic identity, and a fixed observation horizon. Presets expose only a
narrow factor reader and normalizer so the design layer can prove that every arm
is materially identical apart from the declared factor.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Final

from experiments.commons_governance_scenario import (
    SHARED_POOL_STOCK_ID,
    commons_governance_scenario,
)
from experiments.market_institution_scenario import market_institution_scenario
from experiments.models import ExperimentSeedMatrix
from experiments.reference_scenario import build_reference_scenario
from experiments.regional_migration_scenario import regional_migration_scenario
from experiments.scientific_models_scenario import scientific_models_scenario
from experiments.statistical_design import (
    EndpointSpec,
    ExecutionProvenance,
    PreparedStudy,
    ResolvedArm,
    ResolvedDesign,
    StatisticalDesignError,
    StatisticalStudySpec,
    StudyDescriptor,
    freeze_study,
)
from simulation.ecological_resources_config import (
    ECOLOGICAL_RESOURCES_POLICY_ID,
    EcologicalResourcesSpec,
)
from simulation.models import StochasticIdentity
from simulation.runner_models import (
    RUNNER_SCHEMA_VERSION_V61,
    RunnerStopPolicy,
    SimulationRunnerConfig,
)
from world.production import example_production_catalog

__all__ = [
    "STATISTICAL_PRESET_SCHEMA",
    "StatisticalPreset",
    "get_statistical_preset",
    "list_statistical_presets",
    "prepare_statistical_study",
    "statistical_presets_document",
]

_LOG: Final[logging.Logger] = logging.getLogger("experiments.statistical_presets")

STATISTICAL_PRESET_SCHEMA: Final[str] = "statistical-preset-v1"
_TEMPLATE_SEED: Final[int] = 0
_SCIENCE_PRESET: Final[str] = "science-trial-budget@1"
_MARKET_PRESET: Final[str] = "market-exchange@1"
_COMMONS_PRESET: Final[str] = "commons-stock@1"
_ECOLOGY_PRESET: Final[str] = "ecology-withdrawal-allowance@1"


@dataclass(frozen=True, slots=True)
class StatisticalPreset:
    """One reusable mechanism definition with a bounded factor sweep."""

    preset_id: str
    revision: str
    fixture: str
    factor_id: str
    control_value: str
    levels: tuple[str, ...]
    horizon: int
    endpoint: EndpointSpec
    description: str
    _build: Callable[[tuple[str, ...]], ResolvedDesign]

    def resolve(self, levels: Sequence[str]) -> ResolvedDesign:
        requested = tuple(levels)
        if not requested:
            raise StatisticalDesignError("empty_levels", "$.levels")
        if len(set(requested)) != len(requested):
            raise StatisticalDesignError("duplicate_level", "$.levels")
        for level in requested:
            if level not in self.levels:
                raise StatisticalDesignError(
                    "unregistered_level", "$.levels"
                )
        return self._build(requested)

    def to_document(self) -> dict[str, object]:
        return {
            "schema": STATISTICAL_PRESET_SCHEMA,
            "preset_id": self.preset_id,
            "revision": self.revision,
            "fixture": self.fixture,
            "factor_id": self.factor_id,
            "control": self.control_value,
            "levels": list(self.levels),
            "horizon": self.horizon,
            "endpoint": self.endpoint.to_document(),
            "description": self.description,
        }


def _fixed_stop(horizon: int) -> RunnerStopPolicy:
    return RunnerStopPolicy(
        max_ticks=horizon,
        stop_on_all_agents_terminal=False,
        allow_injected_stop=False,
    )


def _with_fixed_stop(
    config: SimulationRunnerConfig, horizon: int
) -> SimulationRunnerConfig:
    return replace(config, stop_policy=_fixed_stop(horizon))


def _with_stochastic_identity(
    config: SimulationRunnerConfig, identity: str
) -> SimulationRunnerConfig:
    return replace(config, stochastic_identity=StochasticIdentity(identity))


def _with_template_seed(config: SimulationRunnerConfig) -> SimulationRunnerConfig:
    return replace(config, seed=_TEMPLATE_SEED)


def _reference_base(horizon: int, identity: str) -> SimulationRunnerConfig:
    bundle = build_reference_scenario(
        seed=_TEMPLATE_SEED,
        max_ticks=horizon,
        stochastic_identity=identity,
    )
    return _with_fixed_stop(bundle.config, horizon)


def _science_design(levels: tuple[str, ...]) -> ResolvedDesign:
    horizon = 96
    identity = "science-trial-budget-v1"
    base = _reference_base(horizon, identity)
    definition = scientific_models_scenario(
        base,
        seed_matrix=ExperimentSeedMatrix(seeds=(_TEMPLATE_SEED,)),
        max_ticks=horizon,
    )
    control = next(
        row.runner_config
        for row in definition.conditions
        if row.condition_id == "models-production"
    )
    control = _with_fixed_stop(
        _with_template_seed(_with_stochastic_identity(control, identity)),
        horizon,
    )
    control = replace(
        control,
        agents=tuple(
            replace(
                agent,
                cognition=replace(
                    agent.cognition,
                    production_catalog=example_production_catalog(),
                ),
            )
            for agent in control.agents
        ),
    )
    if control.bounded_experimentation is None:
        raise StatisticalDesignError("preset_fixture_invalid", "$.preset")
    control_spec = control.bounded_experimentation
    if control_spec.max_trials_per_tick != 1:
        raise StatisticalDesignError("preset_fixture_invalid", "$.preset")
    treatments = tuple(
        ResolvedArm(
            arm_id=f"treatment-{level}",
            level_id=level,
            factor_value=level,
            config=replace(
                control,
                bounded_experimentation=replace(
                    control_spec, max_trials_per_tick=int(level)
                ),
            ),
        )
        for level in levels
    )
    return ResolvedDesign(
        descriptor=StudyDescriptor(
            preset_id=_SCIENCE_PRESET,
            preset_revision="1",
            factor_id="bounded_experimentation.max_trials_per_tick",
            control_value="1",
            level_values=levels,
            horizon=horizon,
            stochastic_identity=identity,
            endpoint=EndpointSpec(
                endpoint_id="resolved_trial_count",
                unit="events",
                revision="1",
                effect_size="native_only",
            ),
        ),
        control=ResolvedArm(
            arm_id="control",
            level_id=None,
            factor_value="1",
            config=control,
        ),
        treatments=treatments,
        normalize_config=lambda config: replace(
            config, bounded_experimentation=control_spec
        ),
        read_factor=lambda config: (
            str(config.bounded_experimentation.max_trials_per_tick)
            if config.bounded_experimentation is not None
            else "absent"
        ),
    )


def _market_design(levels: tuple[str, ...]) -> ResolvedDesign:
    horizon = 96
    identity = "market-exchange-v1"
    regional = regional_migration_scenario(seed=_TEMPLATE_SEED, max_ticks=horizon)
    physics_only = next(
        row.runner_config
        for row in regional.conditions
        if row.condition_id == "ay-physics-only"
    )
    base = replace(
        physics_only,
        seed=_TEMPLATE_SEED,
        stochastic_identity=StochasticIdentity(identity),
        stop_policy=_fixed_stop(horizon),
        agents=tuple(
            sorted(physics_only.agents, key=lambda agent: agent.agent_id.value)
        ),
    )
    definition = market_institution_scenario(
        base,
        seed_matrix=ExperimentSeedMatrix(seeds=(_TEMPLATE_SEED,)),
        max_ticks=horizon,
    )
    control = next(
        row.runner_config
        for row in definition.conditions
        if row.condition_id == "market-institutions-control"
    )
    treatment = next(
        row.runner_config
        for row in definition.conditions
        if row.condition_id == "market-institutions-treatment"
    )
    control = _with_fixed_stop(control, horizon)
    treatment = _with_fixed_stop(treatment, horizon)
    expected = tuple(levels)
    if expected != ("on",):
        raise StatisticalDesignError("unregistered_level", "$.levels")
    return ResolvedDesign(
        descriptor=StudyDescriptor(
            preset_id=_MARKET_PRESET,
            preset_revision="1",
            factor_id="v4_capability_flags.markets_credit",
            control_value="off",
            level_values=expected,
            horizon=horizon,
            stochastic_identity=identity,
            endpoint=EndpointSpec(
                endpoint_id="completed_exchange_count",
                unit="events",
                revision="1",
                effect_size="native_only",
            ),
        ),
        control=ResolvedArm(
            arm_id="control",
            level_id=None,
            factor_value="off",
            config=control,
        ),
        treatments=tuple(
            ResolvedArm(
                arm_id=f"treatment-{level}",
                level_id=level,
                factor_value=level,
                config=treatment,
            )
            for level in expected
        ),
        normalize_config=lambda config: replace(
            config,
            v4_capability_flags=replace(
                config.v4_capability_flags, markets_credit=False
            ),
        ),
        read_factor=lambda config: (
            "on" if config.v4_capability_flags.markets_credit else "off"
        ),
    )


def _commons_configs(
    horizon: int, identity: str
) -> tuple[SimulationRunnerConfig, SimulationRunnerConfig]:
    base = _reference_base(horizon, identity)
    definition = commons_governance_scenario(
        base,
        seed_matrix=ExperimentSeedMatrix(seeds=(_TEMPLATE_SEED,)),
        max_ticks=horizon,
    )
    control = next(
        row.runner_config
        for row in definition.conditions
        if row.condition_id == "shared-pool-off"
    )
    treatment = next(
        row.runner_config
        for row in definition.conditions
        if row.condition_id == "shared-pool-on"
    )
    return _with_fixed_stop(control, horizon), _with_fixed_stop(
        treatment, horizon
    )


def _commons_design(levels: tuple[str, ...]) -> ResolvedDesign:
    horizon = 64
    identity = "commons-stock-v1"
    control, treatment = _commons_configs(horizon, identity)
    expected = tuple(levels)
    if expected != ("on",):
        raise StatisticalDesignError("unregistered_level", "$.levels")
    return ResolvedDesign(
        descriptor=StudyDescriptor(
            preset_id=_COMMONS_PRESET,
            preset_revision="1",
            factor_id="commons_governance",
            control_value="off",
            level_values=expected,
            horizon=horizon,
            stochastic_identity=identity,
            endpoint=EndpointSpec(
                endpoint_id="mean_end_stock_over_baseline",
                unit="ratio",
                revision="1",
                effect_size="paired_dz",
            ),
        ),
        control=ResolvedArm(
            arm_id="control",
            level_id=None,
            factor_value="off",
            config=control,
        ),
        treatments=tuple(
            ResolvedArm(
                arm_id=f"treatment-{level}",
                level_id=level,
                factor_value=level,
                config=treatment,
            )
            for level in expected
        ),
        normalize_config=lambda config: replace(
            config,
            schema_version=RUNNER_SCHEMA_VERSION_V61,
            commons_governance=None,
        ),
        read_factor=lambda config: (
            "off" if config.commons_governance is None else "on"
        ),
    )


def _with_allowance(
    config: SimulationRunnerConfig, tenths: int
) -> SimulationRunnerConfig:
    spec = config.ecological_resources
    if spec is None:
        raise StatisticalDesignError("preset_fixture_invalid", "$.preset")
    nodes = tuple(
        replace(node, withdrawal_allowance_tenths=tenths)
        if node.resource_id == SHARED_POOL_STOCK_ID
        else node
        for node in spec.nodes
    )
    return replace(
        config,
        ecological_resources=EcologicalResourcesSpec(
            policy_id=ECOLOGICAL_RESOURCES_POLICY_ID, nodes=nodes
        ),
    )


def _allowance_of(config: SimulationRunnerConfig) -> str:
    spec = config.ecological_resources
    if spec is None:
        raise StatisticalDesignError("preset_fixture_invalid", "$.preset")
    for node in spec.nodes:
        if node.resource_id == SHARED_POOL_STOCK_ID:
            return str(node.withdrawal_allowance_tenths)
    raise StatisticalDesignError("preset_fixture_invalid", "$.preset")


def _ecology_design(levels: tuple[str, ...]) -> ResolvedDesign:
    horizon = 64
    identity = "ecology-withdrawal-allowance-v1"
    base_control, _unused = _commons_configs(horizon, identity)
    control = _with_allowance(base_control, 0)
    expected = tuple(levels)
    for level in expected:
        if level not in {"10", "20"}:
            raise StatisticalDesignError("unregistered_level", "$.levels")
    return ResolvedDesign(
        descriptor=StudyDescriptor(
            preset_id=_ECOLOGY_PRESET,
            preset_revision="1",
            factor_id="ecological_resources.nodes.withdrawal_allowance_tenths",
            control_value="0",
            level_values=expected,
            horizon=horizon,
            stochastic_identity=identity,
            endpoint=EndpointSpec(
                endpoint_id="mean_end_stock_over_baseline",
                unit="ratio",
                revision="1",
                effect_size="paired_dz",
            ),
        ),
        control=ResolvedArm(
            arm_id="control",
            level_id=None,
            factor_value="0",
            config=control,
        ),
        treatments=tuple(
            ResolvedArm(
                arm_id=f"treatment-{level}",
                level_id=level,
                factor_value=level,
                config=_with_allowance(control, int(level)),
            )
            for level in expected
        ),
        normalize_config=lambda config: _with_allowance(config, 0),
        read_factor=_allowance_of,
    )


_PRESETS: Final[tuple[StatisticalPreset, ...]] = (
    StatisticalPreset(
        preset_id=_SCIENCE_PRESET,
        revision="1",
        fixture="scientific_models_scenario:models-production",
        factor_id="bounded_experimentation.max_trials_per_tick",
        control_value="1",
        levels=("2", "3", "4"),
        horizon=96,
        endpoint=EndpointSpec(
            endpoint_id="resolved_trial_count",
            unit="events",
            revision="1",
            effect_size="native_only",
        ),
        description=(
            "Configured per-tick science trial budget; measures realized "
            "ExperimentResolved events, not forecast accuracy or emergence."
        ),
        _build=_science_design,
    ),
    StatisticalPreset(
        preset_id=_MARKET_PRESET,
        revision="1",
        fixture="market_institution_scenario:ay-physics-only",
        factor_id="v4_capability_flags.markets_credit",
        control_value="off",
        levels=("on",),
        horizon=96,
        endpoint=EndpointSpec(
            endpoint_id="completed_exchange_count",
            unit="events",
            revision="1",
            effect_size="native_only",
        ),
        description=(
            "Owner-scoped market/credit cognition on the sorted regional "
            "fixture; observed exchange volume is not institution emergence."
        ),
        _build=_market_design,
    ),
    StatisticalPreset(
        preset_id=_COMMONS_PRESET,
        revision="1",
        fixture="commons_governance_scenario:shared-pool",
        factor_id="commons_governance",
        control_value="off",
        levels=("on",),
        horizon=64,
        endpoint=EndpointSpec(
            endpoint_id="mean_end_stock_over_baseline",
            unit="ratio",
            revision="1",
            effect_size="paired_dz",
        ),
        description=(
            "Shared renewable stock off/on; retained objective stock coverage "
            "only, with no governance-consensus claim."
        ),
        _build=_commons_design,
    ),
    StatisticalPreset(
        preset_id=_ECOLOGY_PRESET,
        revision="1",
        fixture="commons_governance_scenario:shared-pool-off",
        factor_id="ecological_resources.nodes.withdrawal_allowance_tenths",
        control_value="0",
        levels=("10", "20"),
        horizon=64,
        endpoint=EndpointSpec(
            endpoint_id="mean_end_stock_over_baseline",
            unit="ratio",
            revision="1",
            effect_size="paired_dz",
        ),
        description=(
            "Native local withdrawal allowance sweep on one managed WATER "
            "stock; measures realized stock under pressure, not governance."
        ),
        _build=_ecology_design,
    ),
)

_BY_ID: Final[dict[str, StatisticalPreset]] = {
    preset.preset_id: preset for preset in _PRESETS
}


def list_statistical_presets() -> tuple[StatisticalPreset, ...]:
    """Return the fixed ordered preset registry."""

    return _PRESETS


def get_statistical_preset(preset_id: str) -> StatisticalPreset:
    """Resolve one registered preset or fail closed."""

    if type(preset_id) is not str:
        raise StatisticalDesignError("invalid_preset_id", "$.preset_id")
    preset = _BY_ID.get(preset_id)
    if preset is None:
        raise StatisticalDesignError("unknown_preset", "$.preset_id")
    return preset


def statistical_presets_document() -> list[dict[str, object]]:
    """Canonical CLI descriptors for ``statistical presets``."""

    return [preset.to_document() for preset in _PRESETS]


def prepare_statistical_study(
    spec: StatisticalStudySpec, provenance: ExecutionProvenance
) -> PreparedStudy:
    """Resolve the live preset, validate levels, and freeze the roster."""

    if type(spec) is not StatisticalStudySpec:
        raise TypeError("spec must be StatisticalStudySpec")
    if type(provenance) is not ExecutionProvenance:
        raise TypeError("provenance must be ExecutionProvenance")
    preset = get_statistical_preset(spec.preset_id)
    try:
        resolved = preset.resolve(spec.levels)
        prepared = freeze_study(spec, provenance, resolved)
    except StatisticalDesignError:
        _LOG.error(
            "statistical_preset_prepare_failed preset_id=%s reason_code=%s",
            spec.preset_id,
            "design_validation_failed",
        )
        raise
    _LOG.info(
        "statistical_preset_prepared preset_id=%s level_count=%s seed_count=%s",
        spec.preset_id,
        len(spec.levels),
        len(spec.seeds),
    )
    return prepared
