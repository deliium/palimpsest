"""Unit tests for science case extractors."""

from __future__ import annotations

from collections.abc import Mapping

from experiments.open_ended_benchmark_models import (
    OpenEndedCheckReceipt,
    OpenEndedCheckStatus,
)
from experiments.open_ended_benchmark_science import extractors
from tests.unit.open_ended_helpers import observation


def _extract(
    case_id: str, facts: Mapping[str, object], check_id: str
) -> OpenEndedCheckReceipt:
    return extractors()[check_id](observation(case_id, facts))


def test_hypothesis_trial_and_outcome_are_separate() -> None:
    facts = {
        "science.hypotheses": ("hyp-1",),
        "science.committed_trials": ("trial-1",),
        "science.observed_outcomes": ("outcome-1",),
    }
    assert (
        _extract("hypothesis-experiment", facts, "hypothesis-experiment-source").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract("hypothesis-experiment", facts, "hypothesis-experiment-trial").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract("hypothesis-experiment", facts, "hypothesis-experiment-outcome").status
        is OpenEndedCheckStatus.PASS
    )


def test_replication_requires_independent_roots_and_retains_conflict() -> None:
    facts = {
        "science.independent_design_roots": ("root-a", "root-b"),
        "science.shared_root_retellings": ("root-a-retelling",),
        "science.measurement_errors": (0.1, 0.2),
        "science.detached_reference_used": True,
        "science.conflicting_results": ("result-a", "result-b"),
    }
    roots = _extract("replication-measurement", facts, "replication-measurement-roots")
    assert roots.status is OpenEndedCheckStatus.PASS
    assert roots.count == 2
    assert (
        _extract(
            "replication-measurement", facts, "replication-measurement-error"
        ).status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract(
            "replication-measurement", facts, "replication-measurement-conflict"
        ).status
        is OpenEndedCheckStatus.PASS
    )
    facts["science.independent_design_roots"] = ("root-a",)
    assert (
        _extract(
            "replication-measurement", facts, "replication-measurement-roots"
        ).status
        is OpenEndedCheckStatus.FAIL
    )


def test_theory_predictions_are_frozen_and_wrong_results_remain() -> None:
    facts = {
        "science.frozen_forecasts": ("forecast-1", "forecast-2"),
        "science.target_ticks": (10, 20),
        "science.forecast_hits": 1,
        "science.forecast_misses": 1,
        "science.forecast_unresolved": 0,
    }
    assert (
        _extract("theory-prediction", facts, "theory-prediction-frozen").status
        is OpenEndedCheckStatus.PASS
    )
    accuracy = _extract("theory-prediction", facts, "theory-prediction-accuracy")
    assert accuracy.status is OpenEndedCheckStatus.PASS
    assert accuracy.count == 1
    assert accuracy.denominator == 2
    assert (
        _extract("theory-prediction", facts, "theory-prediction-wrong-retained").status
        is OpenEndedCheckStatus.PASS
    )
    facts["science.forecast_misses"] = 0
    facts["science.forecast_unresolved"] = 0
    assert (
        _extract("theory-prediction", facts, "theory-prediction-wrong-retained").status
        is OpenEndedCheckStatus.FAIL
    )


def test_knowledge_institution_is_practice_not_an_actor() -> None:
    facts = {
        "science.transmission_edges": ("teach-1",),
        "science.recurrence_windows": ("w1", "w2"),
        "science.institution_actor_used": False,
    }
    assert (
        _extract(
            "knowledge-institution", facts, "knowledge-institution-transmission"
        ).status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract(
            "knowledge-institution", facts, "knowledge-institution-recurrence"
        ).status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract(
            "knowledge-institution", facts, "knowledge-institution-no-actor"
        ).status
        is OpenEndedCheckStatus.PASS
    )
    facts["science.institution_actor_used"] = True
    assert (
        _extract(
            "knowledge-institution", facts, "knowledge-institution-no-actor"
        ).status
        is OpenEndedCheckStatus.FAIL
    )
