"""Reusable V4 mechanism preset expansion and config-parity tests."""

from __future__ import annotations

import pytest

from experiments.statistical_design import (
    ExecutionProvenance,
    PreparedStudy,
    StatisticalDesignError,
    StatisticalStudySpec,
    canonical_json_bytes,
    decode_frozen_study,
)
from experiments.statistical_presets import (
    get_statistical_preset,
    list_statistical_presets,
    prepare_statistical_study,
)
from simulation.runner_serialization import runner_config_fingerprint


def _provenance() -> ExecutionProvenance:
    return ExecutionProvenance(
        package_version="0.1.0",
        code_revision="abcdef0",
        python_version="3.12.14",
        numpy_version="2.0.0",
        scipy_version="1.11.0",
    )


def _spec(
    preset_id: str, levels: tuple[str, ...], seeds: tuple[int, ...] = (23, 47)
) -> StatisticalStudySpec:
    return StatisticalStudySpec(
        schema="statistical-study-spec-v1",
        preset_id=preset_id,
        seeds=seeds,
        levels=levels,
        confidence=0.95,
        exclusions=(),
    )


def _fingerprints(prepared: PreparedStudy) -> dict[tuple[str, int], str]:
    return {
        (row.arm_id, row.seed): row.config_fingerprint
        for row in prepared.manifest.roster
    }


def test_registry_is_fixed_and_ordered() -> None:
    presets = list_statistical_presets()
    assert [preset.preset_id for preset in presets] == [
        "science-trial-budget@1",
        "market-exchange@1",
        "commons-stock@1",
        "ecology-withdrawal-allowance@1",
    ]
    with pytest.raises(StatisticalDesignError):
        get_statistical_preset("unknown@1")


def test_all_native_presets_expand_with_matched_configs() -> None:
    cases = (
        ("science-trial-budget@1", ("2", "4"), 6),
        ("market-exchange@1", ("on",), 4),
        ("commons-stock@1", ("on",), 4),
        ("ecology-withdrawal-allowance@1", ("10", "20"), 6),
    )
    for preset_id, levels, expected in cases:
        prepared = prepare_statistical_study(_spec(preset_id, levels), _provenance())
        assert len(prepared.assignments) == expected
        assert len(prepared.manifest.roster) == expected
        loaded = decode_frozen_study(
            canonical_json_bytes(prepared.manifest.to_document())
        )
        assert loaded.study_digest == prepared.manifest.study_digest
        resolved = get_statistical_preset(preset_id).resolve(levels)
        normalized = [
            runner_config_fingerprint(
                resolved.normalize_config(resolved.control.config)
            )
        ]
        normalized.extend(
            runner_config_fingerprint(
                resolved.normalize_config(arm.config)
            )
            for arm in resolved.treatments
        )
        assert len(set(normalized)) == 1
        assert len({arm.level_id for arm in resolved.treatments}) == len(levels)

        if preset_id == "science-trial-budget@1":
            assert all(
                arm.config.bounded_experimentation is not None
                for arm in (resolved.control, *resolved.treatments)
            )
            control_budget = resolved.control.config.bounded_experimentation
            assert control_budget is not None
            assert control_budget.max_trials_per_tick == 1
            treatment_budgets: list[int] = []
            for arm in resolved.treatments:
                treatment_budget = arm.config.bounded_experimentation
                assert treatment_budget is not None
                treatment_budgets.append(treatment_budget.max_trials_per_tick)
            assert treatment_budgets == [2, 4]
        elif preset_id == "market-exchange@1":
            assert not resolved.control.config.v4_capability_flags.markets_credit
            assert resolved.treatments[0].config.v4_capability_flags.markets_credit
            for arm in (resolved.control, *resolved.treatments):
                assert arm.config.resource_exchange_profile is not None
                assert arm.config.subjective_valuation is not None
        elif preset_id == "commons-stock@1":
            assert resolved.control.config.commons_governance is None
            assert resolved.treatments[0].config.commons_governance is not None
        else:
            assert resolved.control.config.commons_governance is None
            allowances: list[int] = []
            for arm in resolved.treatments:
                ecology = arm.config.ecological_resources
                assert ecology is not None
                allowances.append(ecology.nodes[0].withdrawal_allowance_tenths)
            assert allowances == [10, 20]


def test_existing_arm_fingerprints_survive_unrelated_seeds_and_levels() -> None:
    small = prepare_statistical_study(
        _spec("science-trial-budget@1", ("2", "4"), seeds=(23, 47)),
        _provenance(),
    )
    larger = prepare_statistical_study(
        _spec("science-trial-budget@1", ("2", "3", "4"), seeds=(23, 47, 89)),
        _provenance(),
    )
    small_map = _fingerprints(small)
    large_map = _fingerprints(larger)
    for key, fingerprint in small_map.items():
        assert large_map[key] == fingerprint
    assert len(large_map) == 12


def test_unsupported_level_fails_before_execution() -> None:
    with pytest.raises(StatisticalDesignError) as raised:
        prepare_statistical_study(
            _spec("science-trial-budget@1", ("9",)), _provenance()
        )
    assert raised.value.code == "unregistered_level"
    with pytest.raises(StatisticalDesignError):
        prepare_statistical_study(
            _spec("market-exchange@1", ("off",)), _provenance()
        )
