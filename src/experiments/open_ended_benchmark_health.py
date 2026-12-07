"""Abstract epidemic and medical-learning cases for the V4-67 benchmark."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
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
    OpenEndedCaseSpec,
    OpenEndedCheckReceipt,
    OpenEndedSourceKind,
)
from experiments.open_ended_benchmark_suite import get_case

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.open_ended_benchmark_health"
)

Extractor = Callable[[OpenEndedObservation], OpenEndedCheckReceipt]


def _guard(check_id: str, extractor: Extractor) -> Extractor:
    def wrapped(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
        try:
            return extractor(observation)
        except CaseFactError:
            return unavailable(check_id, observation)

    return wrapped


def _epidemic_replay(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    transitions = fact_sequence(observation, "health.objective_transitions")
    replay = fact_bool(observation, "health.replay_verified")
    passed = bool(transitions) and replay
    return receipt(
        "epidemic-visibility-replay",
        observation,
        passed=passed,
        reason_code="net_transitions_replayed"
        if passed
        else "replay_or_transition_missing",
        source_kind=OpenEndedSourceKind.REPLAY,
        reference_id="disease-replay",
        count=len(transitions),
        denominator=max(1, len(transitions)),
    )


def _epidemic_cues(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    cues = fact_sequence(observation, "health.owner_cues")
    invalid = fact_bool(observation, "health.invalid_cue_access")
    passed = bool(cues) and not invalid
    return receipt(
        "epidemic-visibility-owner-cues",
        observation,
        passed=passed,
        reason_code="owner_valid_cues" if passed else "cue_access_invalid",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="owner-observation",
    )


def _epidemic_hidden(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    distinguishable = fact_bool(observation, "health.hidden_state_distinguishable")
    return receipt(
        "epidemic-visibility-hidden-state-isolation",
        observation,
        passed=not distinguishable,
        reason_code="hidden_state_isolated"
        if not distinguishable
        else "hidden_state_leaked",
        source_kind=OpenEndedSourceKind.BROWSER,
        reference_id="agent-perspective",
    )


def _medical_actions(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    effective = fact_sequence(observation, "health.effective_actions")
    ineffective = fact_sequence(observation, "health.ineffective_actions")
    passed = bool(effective) and bool(ineffective)
    return receipt(
        "medical-learning-actions",
        observation,
        passed=passed,
        reason_code="both_action_classes_admitted"
        if passed
        else "action_class_missing",
    )


def _medical_revision(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    revisions = fact_sequence(observation, "health.belief_revisions")
    attributed = fact_bool(observation, "health.revision_evidence_attributed")
    passed = bool(revisions) and attributed
    return receipt(
        "medical-learning-revision",
        observation,
        passed=passed,
        reason_code="evidence_linked_revision" if passed else "revision_unattributed",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="medical-beliefs",
    )


def _medical_no_export(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    exported = fact_bool(observation, "health.hidden_label_exported")
    return receipt(
        "medical-learning-no-truth-export",
        observation,
        passed=not exported,
        reason_code="hidden_labels_private"
        if not exported
        else "hidden_label_exported",
        source_kind=OpenEndedSourceKind.BROWSER,
        reference_id="agent-perspective",
    )


_EXTRACTORS: Final[dict[str, Extractor]] = {
    "epidemic-visibility-replay": _guard(
        "epidemic-visibility-replay", _epidemic_replay
    ),
    "epidemic-visibility-owner-cues": _guard(
        "epidemic-visibility-owner-cues", _epidemic_cues
    ),
    "epidemic-visibility-hidden-state-isolation": _guard(
        "epidemic-visibility-hidden-state-isolation", _epidemic_hidden
    ),
    "medical-learning-actions": _guard("medical-learning-actions", _medical_actions),
    "medical-learning-revision": _guard("medical-learning-revision", _medical_revision),
    "medical-learning-no-truth-export": _guard(
        "medical-learning-no-truth-export", _medical_no_export
    ),
}


def cases() -> tuple[OpenEndedCaseSpec, ...]:
    return tuple(
        get_case(case_id) for case_id in ("epidemic-visibility", "medical-learning")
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
