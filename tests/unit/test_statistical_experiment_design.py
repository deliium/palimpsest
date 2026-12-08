"""Frozen matched-study design validation and retained-manifest tests."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace

import pytest

from experiments.reference_scenario import build_reference_scenario
from experiments.statistical_design import (
    MAX_STATISTICAL_SPEC_BYTES,
    EndpointSpec,
    ExecutionProvenance,
    ResolvedArm,
    ResolvedDesign,
    RosterExclusion,
    StatisticalDesignError,
    StatisticalStudySpec,
    StudyDescriptor,
    canonical_json_bytes,
    decode_frozen_study,
    decode_statistical_study_spec,
    freeze_study,
)
from simulation.models import StochasticIdentity
from simulation.runner_models import (
    MortalityMode,
    RunnerStopPolicy,
    SimulationRunnerConfig,
)


def _provenance() -> ExecutionProvenance:
    return ExecutionProvenance(
        package_version="0.1.0",
        code_revision="abcdef0",
        python_version="3.12.14",
        numpy_version="2.0.0",
        scipy_version="1.11.0",
    )


def _base() -> SimulationRunnerConfig:
    bundle = build_reference_scenario(
        seed=0,
        max_ticks=64,
        stochastic_identity="statistical-design-test",
    )
    return replace(
        bundle.config,
        stop_policy=RunnerStopPolicy(
            max_ticks=64,
            stop_on_all_agents_terminal=False,
            allow_injected_stop=False,
        ),
    )


def _descriptor(
    *,
    preset_id: str = "synthetic-design@1",
    levels: tuple[str, ...] = ("disabled",),
) -> StudyDescriptor:
    return StudyDescriptor(
        preset_id=preset_id,
        preset_revision="1",
        factor_id="mortality_mode",
        control_value="enabled",
        level_values=levels,
        horizon=64,
        stochastic_identity="statistical-design-test",
        endpoint=EndpointSpec(
            endpoint_id="synthetic_count",
            unit="events",
            revision="1",
        ),
    )


def _resolved(
    *,
    preset_id: str = "synthetic-design@1",
    levels: tuple[str, ...] = ("disabled",),
    treatment_mutator: (
        Callable[[SimulationRunnerConfig], SimulationRunnerConfig] | None
    ) = None,
) -> ResolvedDesign:
    base = _base()
    control = replace(base, mortality_mode=MortalityMode.ENABLED)
    treatments: list[ResolvedArm] = []
    for level in levels:
        config = replace(control, mortality_mode=MortalityMode.DISABLED)
        if treatment_mutator is not None:
            config = treatment_mutator(config)
        treatments.append(
            ResolvedArm(
                arm_id=f"treatment-{level}",
                level_id=level,
                factor_value=level,
                config=config,
            )
        )
    return ResolvedDesign(
        descriptor=_descriptor(preset_id=preset_id, levels=levels),
        control=ResolvedArm(
            arm_id="control",
            level_id=None,
            factor_value="enabled",
            config=control,
        ),
        treatments=tuple(treatments),
        normalize_config=lambda config: replace(
            config, mortality_mode=MortalityMode.ENABLED
        ),
        read_factor=lambda config: config.mortality_mode.value,
    )


def _spec(
    *,
    preset_id: str = "synthetic-design@1",
    seeds: tuple[int, ...] = (5, 3),
    levels: tuple[str, ...] = ("disabled",),
    exclusions: tuple[RosterExclusion, ...] = (),
) -> StatisticalStudySpec:
    return StatisticalStudySpec(
        schema="statistical-study-spec-v1",
        preset_id=preset_id,
        seeds=seeds,
        levels=levels,
        confidence=0.95,
        exclusions=exclusions,
    )


def test_freeze_round_trip_seed_order_and_roster_identity() -> None:
    spec = _spec(
        exclusions=(
            RosterExclusion(
                arm_id="treatment-disabled",
                seed=3,
                reason_code="protocol_exclusion",
                reason_detail="Predeclared fixture omission.",
            ),
        )
    )
    prepared = freeze_study(spec, _provenance(), _resolved())
    manifest = prepared.manifest
    assert manifest.spec.seeds == (3, 5)
    assert [row.arm_id for row in manifest.roster] == [
        "control",
        "control",
        "treatment-disabled",
        "treatment-disabled",
    ]
    assert [row.seed for row in manifest.roster] == [3, 5, 3, 5]
    assert [row.run_id for row in manifest.roster] == [
        assignment.run_id.value for assignment in prepared.assignments
    ]
    assert len({row.run_id for row in manifest.roster}) == 4
    assert all(row.run_id.startswith("stat-") for row in manifest.roster)
    assert manifest.roster[2].exclusion is not None
    loaded = decode_frozen_study(canonical_json_bytes(manifest.to_document()))
    assert loaded == manifest


def test_seed_permutation_is_stable() -> None:
    first = freeze_study(_spec(seeds=(5, 3)), _provenance(), _resolved())
    second = freeze_study(_spec(seeds=(3, 5)), _provenance(), _resolved())
    assert canonical_json_bytes(
        first.manifest.to_document()
    ) == canonical_json_bytes(second.manifest.to_document())


def test_studies_get_disjoint_run_ids() -> None:
    first = freeze_study(
        _spec(preset_id="synthetic-a@1"),
        _provenance(),
        _resolved(preset_id="synthetic-a@1"),
    )
    second = freeze_study(
        _spec(preset_id="synthetic-b@1"),
        _provenance(),
        _resolved(preset_id="synthetic-b@1"),
    )
    assert {
        row.run_id for row in first.manifest.roster
    }.isdisjoint({row.run_id for row in second.manifest.roster})


def test_spec_rejects_duplicate_seed_unknown_key_and_empty_input() -> None:
    with pytest.raises(ValueError):
        _spec(seeds=(3, 3))
    document = {
        "schema": "statistical-study-spec-v1",
        "preset_id": "synthetic-design@1",
        "seeds": [3],
        "levels": ["disabled"],
        "confidence": 0.95,
        "exclusions": [],
        "extra": True,
    }
    with pytest.raises(StatisticalDesignError):
        decode_statistical_study_spec(json.dumps(document).encode("utf-8"))
    with pytest.raises(StatisticalDesignError):
        decode_statistical_study_spec(b"")
    with pytest.raises(StatisticalDesignError):
        decode_statistical_study_spec(b"x" * (MAX_STATISTICAL_SPEC_BYTES + 1))


def test_spec_rejects_invalid_exclusion_and_repeated_levels() -> None:
    with pytest.raises(ValueError):
        _spec(
            exclusions=(
                RosterExclusion(
                    arm_id="treatment-other",
                    seed=3,
                    reason_code="protocol_exclusion",
                    reason_detail="Unknown arm.",
                ),
            )
        )
    with pytest.raises(ValueError):
        _spec(levels=("disabled", "disabled"))


def test_freeze_rejects_unregistered_level() -> None:
    with pytest.raises(StatisticalDesignError) as raised:
        freeze_study(
            _spec(levels=("two",)),
            _provenance(),
            _resolved(levels=("disabled",)),
        )
    assert raised.value.code == "resolved_levels_mismatch"


def test_freeze_rejects_undeclared_resource_drift() -> None:
    def mutate(config: SimulationRunnerConfig) -> SimulationRunnerConfig:
        return replace(config, scenario=replace(config.scenario, resources=()))

    with pytest.raises(StatisticalDesignError) as raised:
        freeze_study(_spec(), _provenance(), _resolved(treatment_mutator=mutate))
    assert raised.value.code == "undeclared_change"


def test_freeze_rejects_agent_horizon_and_stochastic_drift() -> None:
    def mutate_agents(config: SimulationRunnerConfig) -> SimulationRunnerConfig:
        return replace(config, agents=tuple(reversed(config.agents)))

    def mutate_horizon(config: SimulationRunnerConfig) -> SimulationRunnerConfig:
        return replace(
            config,
            stop_policy=replace(config.stop_policy, max_ticks=63),
        )

    def mutate_stochastic(config: SimulationRunnerConfig) -> SimulationRunnerConfig:
        return replace(
            config,
            stochastic_identity=StochasticIdentity("different-identity"),
        )

    for mutator, code in (
        (mutate_agents, "undeclared_change"),
        (mutate_horizon, "horizon_mismatch"),
        (mutate_stochastic, "stochastic_identity_mismatch"),
    ):
        with pytest.raises(StatisticalDesignError) as raised:
            freeze_study(
                _spec(), _provenance(), _resolved(treatment_mutator=mutator)
            )
        assert raised.value.code == code


def test_manifest_tampering_is_rejected() -> None:
    prepared = freeze_study(_spec(), _provenance(), _resolved())
    document = prepared.manifest.to_document()
    roster = document["roster"]
    assert isinstance(roster, list)
    first = roster[0]
    assert isinstance(first, dict)
    first["seed"] = 99
    with pytest.raises(StatisticalDesignError):
        decode_frozen_study(canonical_json_bytes(document))
