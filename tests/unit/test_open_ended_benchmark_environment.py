"""Unit tests for ecology, disruption, and continuity cases."""

from __future__ import annotations

from collections.abc import Mapping

from experiments.open_ended_benchmark_environment import extractors
from experiments.open_ended_benchmark_models import (
    OpenEndedCheckReceipt,
    OpenEndedCheckStatus,
)
from tests.unit.open_ended_helpers import observation


def _extract(
    case_id: str, facts: Mapping[str, object], check_id: str
) -> OpenEndedCheckReceipt:
    return extractors()[check_id](observation(case_id, facts))


def test_renewal_overdraw_requires_stock_ids_and_explicit_window_evidence() -> None:
    facts = {
        "environment.stock_traces": ("trace-1",),
        "environment.stock_ids": ("stock-water-1",),
        "environment.recovery_windows": ("w3",),
        "environment.degradation_windows": ("w1", "w2"),
        "environment.belief_changed_stock": False,
    }
    assert (
        _extract("renewal-overdraw", facts, "renewal-overdraw-stock-trace").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract("renewal-overdraw", facts, "renewal-overdraw-recovery").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract("renewal-overdraw", facts, "renewal-overdraw-belief-no-effect").status
        is OpenEndedCheckStatus.PASS
    )
    facts["environment.belief_changed_stock"] = True
    assert (
        _extract("renewal-overdraw", facts, "renewal-overdraw-belief-no-effect").status
        is OpenEndedCheckStatus.FAIL
    )


def test_commons_response_separates_attempt_from_forced_rest() -> None:
    facts = {
        "environment.pressure_windows": ("w1",),
        "environment.governance_declarations": ("proposal-1",),
        "environment.governance_uptake": ("rest-1",),
        "environment.rules_forced_rest": False,
    }
    assert (
        _extract("commons-response", facts, "commons-response-pressure").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract("commons-response", facts, "commons-response-declarations").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract("commons-response", facts, "commons-response-no-forced-rest").status
        is OpenEndedCheckStatus.PASS
    )
    facts["environment.rules_forced_rest"] = True
    assert (
        _extract("commons-response", facts, "commons-response-no-forced-rest").status
        is OpenEndedCheckStatus.FAIL
    )


def test_disaster_loss_is_physical_not_analytical() -> None:
    facts = {
        "environment.physical_loss": ("infra-1:destroyed",),
        "environment.route_service_change": ("route-1:closed",),
        "environment.analytical_flag_substituted": False,
    }
    assert (
        _extract(
            "disaster-infrastructure", facts, "disaster-infrastructure-loss"
        ).status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract(
            "disaster-infrastructure",
            facts,
            "disaster-infrastructure-route-change",
        ).status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract(
            "disaster-infrastructure",
            facts,
            "disaster-infrastructure-no-analytical-flag",
        ).status
        is OpenEndedCheckStatus.PASS
    )
    facts["environment.analytical_flag_substituted"] = True
    assert (
        _extract(
            "disaster-infrastructure",
            facts,
            "disaster-infrastructure-no-analytical-flag",
        ).status
        is OpenEndedCheckStatus.FAIL
    )


def test_knowledge_loss_keeps_object_and_availability_separate() -> None:
    facts = {
        "environment.lost_objects": ("record-1",),
        "environment.knowledge_availability": ("knowledge-1:lost",),
        "environment.coverage_complete": False,
    }
    assert (
        _extract("shock-knowledge-loss", facts, "shock-knowledge-loss-object").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract("shock-knowledge-loss", facts, "shock-knowledge-loss-knowledge").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract("shock-knowledge-loss", facts, "shock-knowledge-loss-coverage").status
        is OpenEndedCheckStatus.PASS
    )
    facts["environment.coverage_complete"] = True
    assert (
        _extract("shock-knowledge-loss", facts, "shock-knowledge-loss-coverage").status
        is OpenEndedCheckStatus.FAIL
    )


def test_fragmentation_recovery_requires_compatible_history_not_magic() -> None:
    facts = {
        "environment.resilience_panels": ("panel-1",),
        "environment.successor_evidence": ("successor-1",),
        "environment.continuity_evidence": (),
        "environment.collapse_state_transition": False,
    }
    assert (
        _extract(
            "fragmentation-recovery", facts, "fragmentation-recovery-panels"
        ).status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract(
            "fragmentation-recovery", facts, "fragmentation-recovery-successor"
        ).status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract(
            "fragmentation-recovery",
            facts,
            "fragmentation-recovery-no-magic-collapse",
        ).status
        is OpenEndedCheckStatus.PASS
    )
    facts["environment.successor_evidence"] = ()
    assert (
        _extract(
            "fragmentation-recovery", facts, "fragmentation-recovery-successor"
        ).status
        is OpenEndedCheckStatus.FAIL
    )
