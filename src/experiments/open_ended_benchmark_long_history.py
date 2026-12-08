"""Long-horizon multi-society composition for the V4-67 benchmark."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Final

from experiments.open_ended_benchmark_case_facts import (
    CaseFactError,
    fact_bool,
    fact_sequence,
    receipt,
    unavailable,
)
from experiments.open_ended_benchmark_evidence import OpenEndedObservation
from experiments.open_ended_benchmark_models import (
    HISTORY_HORIZON_TICKS,
    OpenEndedCaseSpec,
    OpenEndedCheckReceipt,
    OpenEndedSourceKind,
)
from experiments.open_ended_benchmark_suite import get_case
from experiments.regional_migration_scenario import regional_migration_scenario
from simulation.runner_models import SimulationRunnerConfig

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.open_ended_benchmark_long_history"
)

Extractor = Callable[[OpenEndedObservation], OpenEndedCheckReceipt]

SMOKE_HORIZON_TICKS: Final[int] = 64


def resolve_history_config(
    *, seed: int, horizon_ticks: int = HISTORY_HORIZON_TICKS
) -> SimulationRunnerConfig:
    """Resolve the native multi-region donor for the long-history case."""
    definition = regional_migration_scenario(seed=seed, max_ticks=horizon_ticks)
    config = next(
        item.runner_config
        for item in definition.conditions
        if item.condition_id == "ay-accurate-evidence"
    )
    if config.stop_policy.max_ticks != horizon_ticks:
        config = replace(
            config,
            stop_policy=replace(config.stop_policy, max_ticks=horizon_ticks),
        )
    _LOG.info(
        "open_ended_history_config_resolved seed=%s horizon=%s regions=%s routes=%s",
        seed,
        horizon_ticks,
        (config.regions_migration.regions if config.regions_migration else ()),
        (config.regions_migration.routes if config.regions_migration else ()),
    )
    return config


def _guard(check_id: str, extractor: Extractor) -> Extractor:
    def wrapped(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
        try:
            return extractor(observation)
        except CaseFactError:
            return unavailable(check_id, observation)

    return wrapped


def _history_horizon(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    raw_ticks = observation.fact("history.finalized_ticks")
    ticks = int(raw_ticks) if isinstance(raw_ticks, (int, str)) else 0
    replay = observation.fact("history.replay_verified") is True
    passed = ticks >= HISTORY_HORIZON_TICKS and replay
    return receipt(
        "open-ended-history-horizon",
        observation,
        passed=passed,
        reason_code="full_horizon_replayed" if passed else "horizon_or_replay_short",
        source_kind=OpenEndedSourceKind.REPLAY,
        reference_id="history-replay",
        count=min(ticks, HISTORY_HORIZON_TICKS),
        denominator=HISTORY_HORIZON_TICKS,
    )


def _history_coverage(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    boundaries = fact_sequence(observation, "history.cohort_boundaries")
    routes = fact_sequence(observation, "history.route_opportunities")
    complete = fact_bool(observation, "history.window_coverage_complete")
    passed = len(boundaries) >= 2 and bool(routes) and complete
    return receipt(
        "open-ended-history-coverage",
        observation,
        passed=passed,
        reason_code="cohort_route_and_window_coverage" if passed else "coverage_short",
        source_kind=OpenEndedSourceKind.CAPTURE,
        reference_id="history-capture",
        count=len(boundaries),
        denominator=max(2, len(boundaries)),
    )


def _history_no_macro(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    required = fact_bool(observation, "history.named_macro_outcome_required")
    return receipt(
        "open-ended-history-no-scripted-macro",
        observation,
        passed=not required,
        reason_code="macro_outcomes_optional"
        if not required
        else "macro_outcome_required",
    )


_EXTRACTORS: Final[dict[str, Extractor]] = {
    "open-ended-history-horizon": _guard(
        "open-ended-history-horizon", _history_horizon
    ),
    "open-ended-history-coverage": _guard(
        "open-ended-history-coverage", _history_coverage
    ),
    "open-ended-history-no-scripted-macro": _guard(
        "open-ended-history-no-scripted-macro", _history_no_macro
    ),
}


def cases() -> tuple[OpenEndedCaseSpec, ...]:
    return (get_case("open-ended-history"),)


def extractors() -> Mapping[str, Extractor]:
    return dict(_EXTRACTORS)


def fixture_builders() -> Mapping[str, str]:
    return {
        variant.fixture_id: variant.config_builder_id
        for case in cases()
        for variant in case.variants
    }


__all__ = [
    "SMOKE_HORIZON_TICKS",
    "cases",
    "extractors",
    "fixture_builders",
    "resolve_history_config",
]
