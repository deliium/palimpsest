"""Pure paired seed-block statistics regressions."""

from __future__ import annotations

import math

import pytest

from analysis.statistical_experiments import compare_paired_samples


def test_known_answer_final_interval_distance_and_effect() -> None:
    result = compare_paired_samples(
        [(1.0, 2.0), (2.0, 4.0), (3.0, 6.0)],
        confidence=0.95,
        standardized_effect=True,
        is_final=True,
    )
    assert result.status == "final"
    assert result.difference_mean == 2.0
    assert result.difference_sample_sd == 1.0
    assert result.degrees_of_freedom == 2
    assert result.interval_status == "present"
    assert result.interval_low == pytest.approx(-0.4841, abs=1e-4)
    assert result.interval_high == pytest.approx(4.4841, abs=1e-4)
    assert result.standardized_effect == pytest.approx(2.0)
    assert result.wasserstein_distance == pytest.approx(2.0)
    assert result.control_ecdf.denominator == 3
    assert result.treatment_ecdf.denominator == 3


def test_provisional_suppresses_interval_and_effect_but_keeps_distributions() -> None:
    result = compare_paired_samples(
        [(1.0, 2.0), (2.0, 4.0), (3.0, 6.0)],
        standardized_effect=True,
        is_final=False,
    )
    assert result.status == "study_provisional"
    assert result.difference_mean == 2.0
    assert result.difference_sample_sd == 1.0
    assert result.interval_low is None
    assert result.interval_high is None
    assert result.interval_status == "study_provisional"
    assert result.standardized_effect is None
    assert result.standardized_effect_status == "study_provisional"
    assert result.wasserstein_distance == pytest.approx(2.0)
    assert result.control_ecdf.denominator == 3
    assert result.control_ecdf.points[0].value == 1.0
    assert result.treatment_ecdf.points[0].value == 2.0


def test_single_seed_is_descriptive_only() -> None:
    result = compare_paired_samples([(3.0, 5.0)], is_final=True)
    assert result.status == "descriptive_only"
    assert result.control_mean == 3.0
    assert result.treatment_mean == 5.0
    assert result.difference_mean == 2.0
    assert result.difference_sample_sd is None
    assert result.interval_low is None
    assert result.interval_status == "insufficient_independent_seeds"
    assert result.standardized_effect_status == "insufficient_independent_seeds"


def test_zero_pairs_is_empty() -> None:
    result = compare_paired_samples([], is_final=True)
    assert result.status == "no_matched_seeds"
    assert result.n == 0
    assert result.control_mean is None
    assert result.difference_mean is None
    assert result.wasserstein_distance is None


def test_swapped_pairs_have_identical_marginals_and_zero_distance() -> None:
    result = compare_paired_samples(
        [(1.0, 3.0), (2.0, 2.0), (3.0, 1.0)], is_final=True
    )
    assert result.wasserstein_distance == 0.0
    assert result.differences == (2.0, 0.0, -2.0)
    assert any(value != 0.0 for value in result.differences)


def test_constant_effect_has_zero_variance_and_no_false_certainty() -> None:
    result = compare_paired_samples(
        [(1.0, 2.0), (2.0, 3.0), (3.0, 4.0)],
        standardized_effect=True,
        is_final=True,
    )
    assert result.difference_mean == 1.0
    assert result.difference_sample_sd == 0.0
    assert result.interval_status == "zero_sample_variance"
    assert result.interval_low is None
    assert result.standardized_effect is None
    assert result.standardized_effect_status == "zero_difference_variance"


def test_ecdf_retains_ties_and_canonicalizes_negative_zero() -> None:
    result = compare_paired_samples(
        [(-0.0, 1.0), (1.0, 1.0), (1.0, 2.0)], is_final=True
    )
    assert result.control_ecdf.points[0].value == 0.0
    assert result.control_ecdf.points[0].cumulative_count == 1
    assert result.control_ecdf.points[1].cumulative_count == 3
    assert math.copysign(1.0, result.control_ecdf.points[0].value) == 1.0


@pytest.mark.parametrize("confidence", [0.90, 0.95, 0.99])
def test_supported_confidence_levels(confidence: float) -> None:
    result = compare_paired_samples(
        [(1.0, 2.0), (2.0, 4.0), (3.0, 6.0)],
        confidence=confidence,
        is_final=True,
    )
    assert result.interval_status == "present"


def test_invalid_numeric_inputs_and_confidence_fail() -> None:
    for pairs in (
        [(True, 2.0)],
        [(1.0, "two")],
        [(1.0, float("nan"))],
        [(float("inf"), 1.0)],
    ):
        with pytest.raises((TypeError, ValueError)):
            # Invalid pairs are the subject of this test.
            compare_paired_samples(pairs, is_final=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        compare_paired_samples([(1.0, 2.0)], confidence=0.5, is_final=True)
    with pytest.raises(TypeError):
        # Non-bool flags are rejected at runtime.
        compare_paired_samples(
            [(1.0, 2.0)],
            standardized_effect=1,  # type: ignore[arg-type]
            is_final=True,
        )
    with pytest.raises(TypeError):
        compare_paired_samples([(1.0, 2.0)], is_final=1)  # type: ignore[arg-type]
