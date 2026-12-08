"""Unit tests for abstract epidemic and medical-learning cases."""

from __future__ import annotations

from collections.abc import Mapping

from experiments.open_ended_benchmark_health import extractors
from experiments.open_ended_benchmark_models import (
    OpenEndedCheckReceipt,
    OpenEndedCheckStatus,
)
from tests.unit.open_ended_helpers import observation


def _extract(
    case_id: str, facts: Mapping[str, object], check_id: str
) -> OpenEndedCheckReceipt:
    return extractors()[check_id](observation(case_id, facts))


def test_epidemic_replay_and_owner_cue_isolation() -> None:
    facts = {
        "health.objective_transitions": ("infected-1", "recovered-1"),
        "health.replay_verified": True,
        "health.owner_cues": ("agent-1:unwell",),
        "health.invalid_cue_access": False,
        "health.hidden_state_distinguishable": False,
    }
    assert (
        _extract("epidemic-visibility", facts, "epidemic-visibility-replay").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract("epidemic-visibility", facts, "epidemic-visibility-owner-cues").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract(
            "epidemic-visibility",
            facts,
            "epidemic-visibility-hidden-state-isolation",
        ).status
        is OpenEndedCheckStatus.PASS
    )
    facts["health.hidden_state_distinguishable"] = True
    assert (
        _extract(
            "epidemic-visibility",
            facts,
            "epidemic-visibility-hidden-state-isolation",
        ).status
        is OpenEndedCheckStatus.FAIL
    )


def test_medical_learning_requires_both_actions_and_attributed_revision() -> None:
    facts = {
        "health.effective_actions": ("rest-1",),
        "health.ineffective_actions": ("herb-1",),
        "health.belief_revisions": ("revision-1",),
        "health.revision_evidence_attributed": True,
        "health.hidden_label_exported": False,
    }
    assert (
        _extract("medical-learning", facts, "medical-learning-actions").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract("medical-learning", facts, "medical-learning-revision").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract("medical-learning", facts, "medical-learning-no-truth-export").status
        is OpenEndedCheckStatus.PASS
    )
    facts["health.hidden_label_exported"] = True
    assert (
        _extract("medical-learning", facts, "medical-learning-no-truth-export").status
        is OpenEndedCheckStatus.FAIL
    )
