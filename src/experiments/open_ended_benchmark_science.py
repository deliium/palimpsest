"""Science cases and independent evidence checks for the V4-67 benchmark."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from typing import Final

from experiments.open_ended_benchmark_case_facts import (
    CaseFactError,
    distinct,
    fact_bool,
    fact_int,
    fact_sequence,
    receipt,
    unavailable,
)
from experiments.open_ended_benchmark_evidence import OpenEndedObservation
from experiments.open_ended_benchmark_models import (
    OpenEndedCaseSpec,
    OpenEndedCheckReceipt,
    OpenEndedSourceKind,
)
from experiments.open_ended_benchmark_suite import get_case

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.open_ended_benchmark_science"
)

Extractor = Callable[[OpenEndedObservation], OpenEndedCheckReceipt]


def _guard(check_id: str, extractor: Extractor) -> Extractor:
    def wrapped(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
        try:
            return extractor(observation)
        except CaseFactError:
            return unavailable(check_id, observation)

    return wrapped


def _hypothesis_source(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    hypotheses = fact_sequence(observation, "science.hypotheses")
    passed = bool(hypotheses)
    return receipt(
        "hypothesis-experiment-source",
        observation,
        passed=passed,
        reason_code="hypothesis_source_retained" if passed else "hypothesis_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="scientific-hypotheses",
    )


def _hypothesis_trial(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    trials = fact_sequence(observation, "science.committed_trials")
    passed = bool(trials)
    return receipt(
        "hypothesis-experiment-trial",
        observation,
        passed=passed,
        reason_code="trial_committed" if passed else "trial_missing",
    )


def _hypothesis_outcome(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    outcomes = fact_sequence(observation, "science.observed_outcomes")
    passed = bool(outcomes)
    return receipt(
        "hypothesis-experiment-outcome",
        observation,
        passed=passed,
        reason_code="outcome_timed_and_attributed" if passed else "outcome_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="scientific-hypotheses-outcomes",
    )


def _replication_roots(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    if observation.fact("science.independent_design_roots") is not None:
        roots = distinct(fact_sequence(observation, "science.independent_design_roots"))
    else:
        roots = distinct(fact_sequence(observation, "science.design_roots"))
    passed = len(roots) >= 2
    return receipt(
        "replication-measurement-roots",
        observation,
        passed=passed,
        reason_code="independent_roots" if passed else "shared_root_only",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="scientific-replication",
        count=len(roots),
        denominator=max(2, len(roots)),
    )


def _replication_error(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    errors = fact_sequence(observation, "science.measurement_errors")
    reference = fact_bool(observation, "science.detached_reference_used")
    passed = bool(errors) and reference
    return receipt(
        "replication-measurement-error",
        observation,
        passed=passed,
        reason_code="error_quantified" if passed else "error_unquantified",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="measurement-instruments",
        count=len(errors),
        denominator=max(1, len(errors)),
    )


def _replication_conflict(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    conflicts = fact_sequence(observation, "science.conflicting_results")
    passed = bool(conflicts)
    return receipt(
        "replication-measurement-conflict",
        observation,
        passed=passed,
        reason_code="conflict_retained" if passed else "conflict_erased",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="scientific-replication-results",
    )


def _theory_frozen(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    forecasts = fact_sequence(observation, "science.frozen_forecasts")
    targets = fact_sequence(observation, "science.target_ticks")
    passed = bool(forecasts) and bool(targets)
    return receipt(
        "theory-prediction-frozen",
        observation,
        passed=passed,
        reason_code="forecasts_frozen_before_targets" if passed else "forecast_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="competing-theories",
    )


def _theory_accuracy(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    hits = fact_int(observation, "science.forecast_hits")
    misses = fact_int(observation, "science.forecast_misses")
    denominator = hits + misses
    passed = denominator > 0
    return receipt(
        "theory-prediction-accuracy",
        observation,
        passed=passed,
        reason_code="shared_denominator" if passed else "no_eligible_forecast",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="scientific-models",
        count=hits,
        denominator=max(1, denominator),
    )


def _theory_wrong(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    misses = fact_int(observation, "science.forecast_misses")
    unresolved = fact_int(observation, "science.forecast_unresolved")
    passed = misses > 0 or unresolved > 0
    return receipt(
        "theory-prediction-wrong-retained",
        observation,
        passed=passed,
        reason_code="wrong_or_unresolved_retained"
        if passed
        else "wrong_forecasts_hidden",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="competing-theories",
    )


def _knowledge_transmission(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    edges = fact_sequence(observation, "science.transmission_edges")
    passed = bool(edges)
    return receipt(
        "knowledge-institution-transmission",
        observation,
        passed=passed,
        reason_code="transmission_evidence" if passed else "transmission_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="knowledge-genealogy",
        count=len(edges),
        denominator=max(1, len(edges)),
    )


def _knowledge_recurrence(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    windows = fact_sequence(observation, "science.recurrence_windows")
    passed = len(windows) >= 2
    return receipt(
        "knowledge-institution-recurrence",
        observation,
        passed=passed,
        reason_code="recurrence_detected" if passed else "recurrence_short",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="scientific-institutions",
        count=len(windows),
        denominator=max(2, len(windows)),
    )


def _knowledge_no_actor(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    actor = fact_bool(observation, "science.institution_actor_used")
    return receipt(
        "knowledge-institution-no-actor",
        observation,
        passed=not actor,
        reason_code="practice_is_agent_mediated" if not actor else "institution_actor",
    )


_EXTRACTORS: Final[dict[str, Extractor]] = {
    "hypothesis-experiment-source": _guard(
        "hypothesis-experiment-source", _hypothesis_source
    ),
    "hypothesis-experiment-trial": _guard(
        "hypothesis-experiment-trial", _hypothesis_trial
    ),
    "hypothesis-experiment-outcome": _guard(
        "hypothesis-experiment-outcome", _hypothesis_outcome
    ),
    "replication-measurement-roots": _guard(
        "replication-measurement-roots", _replication_roots
    ),
    "replication-measurement-error": _guard(
        "replication-measurement-error", _replication_error
    ),
    "replication-measurement-conflict": _guard(
        "replication-measurement-conflict", _replication_conflict
    ),
    "theory-prediction-frozen": _guard("theory-prediction-frozen", _theory_frozen),
    "theory-prediction-accuracy": _guard(
        "theory-prediction-accuracy", _theory_accuracy
    ),
    "theory-prediction-wrong-retained": _guard(
        "theory-prediction-wrong-retained", _theory_wrong
    ),
    "knowledge-institution-transmission": _guard(
        "knowledge-institution-transmission", _knowledge_transmission
    ),
    "knowledge-institution-recurrence": _guard(
        "knowledge-institution-recurrence", _knowledge_recurrence
    ),
    "knowledge-institution-no-actor": _guard(
        "knowledge-institution-no-actor", _knowledge_no_actor
    ),
}


def cases() -> tuple[OpenEndedCaseSpec, ...]:
    return tuple(
        get_case(case_id)
        for case_id in (
            "hypothesis-experiment",
            "replication-measurement",
            "theory-prediction",
            "knowledge-institution",
        )
    )


def extractors() -> Mapping[str, Extractor]:
    return dict(_EXTRACTORS)


def fixture_builders() -> Mapping[str, str]:
    return {
        variant.fixture_id: variant.config_builder_id
        for case in cases()
        for variant in case.variants
    }


__all__ = ["cases", "extractors", "fixture_builders"]
