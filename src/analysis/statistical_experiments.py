"""Pure seed-level paired statistics for detached V4 studies.

One numeric seed contributes exactly one paired observation. The module imports
no runner, store, experiment registry, or CLI code and never decides emergence.
"""

from __future__ import annotations

import logging
import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final

from scipy.stats import wasserstein_distance

from analysis.seed_block_statistics import DEFAULT_CONFIDENCE, student_t_interval

__all__ = [
    "EcdfPoint",
    "EmpiricalCdf",
    "PairedComparison",
    "compare_paired_samples",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "analysis.statistical_experiments"
)

_CONFIDENCES: Final[frozenset[float]] = frozenset({0.90, 0.95, 0.99})


@dataclass(frozen=True, slots=True)
class EcdfPoint:
    """One sorted unique marginal value with its cumulative count."""

    value: float
    cumulative_count: int


@dataclass(frozen=True, slots=True)
class EmpiricalCdf:
    """Empirical CDF over a common paired-support denominator."""

    denominator: int
    points: tuple[EcdfPoint, ...]

    def to_document(self) -> dict[str, object]:
        return {
            "denominator": self.denominator,
            "points": [
                {
                    "value": point.value,
                    "cumulative_count": point.cumulative_count,
                }
                for point in self.points
            ],
        }


@dataclass(frozen=True, slots=True)
class PairedComparison:
    """Descriptive and inferential results for one matched contrast."""

    n: int
    control_values: tuple[float, ...]
    treatment_values: tuple[float, ...]
    differences: tuple[float, ...]
    control_mean: float | None
    treatment_mean: float | None
    difference_mean: float | None
    difference_sample_sd: float | None
    difference_standard_error: float | None
    degrees_of_freedom: int | None
    interval_low: float | None
    interval_high: float | None
    interval_status: str
    status: str
    control_ecdf: EmpiricalCdf
    treatment_ecdf: EmpiricalCdf
    wasserstein_distance: float | None
    standardized_effect: float | None
    standardized_effect_status: str


def _canonical_zero(value: float) -> float:
    if value == 0.0:
        return 0.0
    return value


def _finite_pair(value: object, path: str) -> tuple[float, float]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise TypeError(f"{path} must be a pair")
    pair = tuple(value)
    if len(pair) != 2:
        raise ValueError(f"{path} must contain exactly two numbers")
    numbers: list[float] = []
    for item in pair:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise TypeError(f"{path} must contain numbers")
        number = float(item)
        if not math.isfinite(number):
            raise ValueError(f"{path} must contain finite numbers")
        numbers.append(number)
    return numbers[0], numbers[1]


def _ecdf(values: Sequence[float]) -> EmpiricalCdf:
    ordered = sorted(values)
    if not ordered:
        return EmpiricalCdf(denominator=0, points=())
    counts: dict[float, int] = {}
    for value in ordered:
        key = _canonical_zero(value)
        counts[key] = counts.get(key, 0) + 1
    cumulative = 0
    points: list[EcdfPoint] = []
    for value in sorted(counts):
        cumulative += counts[value]
        points.append(
            EcdfPoint(value=value, cumulative_count=cumulative)
        )
    return EmpiricalCdf(denominator=len(ordered), points=tuple(points))


def _mean(values: Sequence[float]) -> float:
    try:
        value = statistics.fmean(values)
    except (OverflowError, statistics.StatisticsError) as exc:
        raise ValueError("arithmetic_overflow") from exc
    if not math.isfinite(value):
        raise ValueError("arithmetic_overflow")
    return _canonical_zero(value)


def _sample_sd(values: Sequence[float]) -> float:
    try:
        value = statistics.stdev(values)
    except (OverflowError, statistics.StatisticsError) as exc:
        raise ValueError("arithmetic_overflow") from exc
    if not math.isfinite(value):
        raise ValueError("arithmetic_overflow")
    return _canonical_zero(value)


def compare_paired_samples(
    pairs: Sequence[Sequence[float]],
    *,
    confidence: float = DEFAULT_CONFIDENCE,
    standardized_effect: bool = False,
    is_final: bool = False,
) -> PairedComparison:
    """Compare one matched control/treatment scalar per independent seed."""

    if isinstance(pairs, (str, bytes)) or not isinstance(pairs, Sequence):
        raise TypeError("pairs must be an ordered sequence")
    if isinstance(confidence, bool) or type(confidence) not in {int, float}:
        raise TypeError("confidence must be numeric")
    normalized_confidence = float(confidence)
    if (
        not math.isfinite(normalized_confidence)
        or normalized_confidence not in _CONFIDENCES
    ):
        raise ValueError("unsupported confidence")
    if type(standardized_effect) is not bool:
        raise TypeError("standardized_effect must be bool")
    if type(is_final) is not bool:
        raise TypeError("is_final must be bool")

    controls: list[float] = []
    treatments: list[float] = []
    differences: list[float] = []
    for index, pair in enumerate(pairs):
        control, treatment = _finite_pair(pair, f"pairs[{index}]")
        difference = treatment - control
        if not math.isfinite(difference):
            raise ValueError("arithmetic_overflow")
        controls.append(_canonical_zero(control))
        treatments.append(_canonical_zero(treatment))
        differences.append(_canonical_zero(difference))

    n = len(pairs)
    control_ecdf = _ecdf(controls)
    treatment_ecdf = _ecdf(treatments)
    base: dict[str, Any] = dict(
        n=n,
        control_values=tuple(controls),
        treatment_values=tuple(treatments),
        differences=tuple(differences),
        control_ecdf=control_ecdf,
        treatment_ecdf=treatment_ecdf,
    )
    if n == 0:
        result = PairedComparison(
            **base,
            control_mean=None,
            treatment_mean=None,
            difference_mean=None,
            difference_sample_sd=None,
            difference_standard_error=None,
            degrees_of_freedom=None,
            interval_low=None,
            interval_high=None,
            interval_status="insufficient_independent_seeds",
            status="no_matched_seeds",
            wasserstein_distance=None,
            standardized_effect=None,
            standardized_effect_status="insufficient_independent_seeds",
        )
        _LOG.info("paired_comparison_empty")
        return result

    control_mean = _mean(controls)
    treatment_mean = _mean(treatments)
    difference_mean = _mean(differences)
    if n == 1:
        result = PairedComparison(
            **base,
            control_mean=control_mean,
            treatment_mean=treatment_mean,
            difference_mean=difference_mean,
            difference_sample_sd=None,
            difference_standard_error=None,
            degrees_of_freedom=None,
            interval_low=None,
            interval_high=None,
            interval_status="insufficient_independent_seeds",
            status="descriptive_only",
            wasserstein_distance=None,
            standardized_effect=None,
            standardized_effect_status="insufficient_independent_seeds",
        )
        _LOG.info("paired_comparison_descriptive n=1")
        return result

    sample_sd = _sample_sd(differences)
    try:
        distance = float(wasserstein_distance(controls, treatments))
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("arithmetic_overflow") from exc
    if not math.isfinite(distance):
        raise ValueError("arithmetic_overflow")
    distance = _canonical_zero(distance)

    if not is_final:
        result = PairedComparison(
            **base,
            control_mean=control_mean,
            treatment_mean=treatment_mean,
            difference_mean=difference_mean,
            difference_sample_sd=sample_sd,
            difference_standard_error=None,
            degrees_of_freedom=None,
            interval_low=None,
            interval_high=None,
            interval_status="study_provisional",
            status="study_provisional",
            wasserstein_distance=distance,
            standardized_effect=None,
            standardized_effect_status="study_provisional",
        )
        _LOG.info("paired_comparison_provisional n=%s", n)
        return result

    if sample_sd == 0.0:
        result = PairedComparison(
            **base,
            control_mean=control_mean,
            treatment_mean=treatment_mean,
            difference_mean=difference_mean,
            difference_sample_sd=0.0,
            difference_standard_error=None,
            degrees_of_freedom=None,
            interval_low=None,
            interval_high=None,
            interval_status="zero_sample_variance",
            status="final",
            wasserstein_distance=distance,
            standardized_effect=None,
            standardized_effect_status=(
                "zero_difference_variance"
                if standardized_effect
                else "not_applicable"
            ),
        )
        _LOG.info("paired_comparison_final_zero_variance n=%s", n)
        return result

    try:
        interval = student_t_interval(
            differences, confidence=normalized_confidence
        )
    except (OverflowError, ValueError) as exc:
        raise ValueError("arithmetic_overflow") from exc
    if interval.status != "present":
        raise ValueError("interval_unavailable")
    if (
        interval.low is None
        or interval.high is None
        or interval.standard_error is None
        or interval.df is None
    ):
        raise ValueError("interval_unavailable")
    effect = None
    effect_status = "not_applicable"
    if standardized_effect:
        effect = _canonical_zero(difference_mean / sample_sd)
        effect_status = "present"
    result = PairedComparison(
        **base,
        control_mean=control_mean,
        treatment_mean=treatment_mean,
        difference_mean=difference_mean,
        difference_sample_sd=sample_sd,
        difference_standard_error=_canonical_zero(interval.standard_error),
        degrees_of_freedom=interval.df,
        interval_low=_canonical_zero(interval.low),
        interval_high=_canonical_zero(interval.high),
        interval_status="present",
        status="final",
        wasserstein_distance=distance,
        standardized_effect=effect,
        standardized_effect_status=effect_status,
    )
    _LOG.info(
        "paired_comparison_final n=%s standardized=%s",
        n,
        standardized_effect,
    )
    return result
