"""Unit tests for organization and coordination case extractors."""

from __future__ import annotations

from collections.abc import Mapping

from experiments.open_ended_benchmark_models import (
    OpenEndedCheckReceipt,
    OpenEndedCheckStatus,
    OpenEndedEvidence,
)
from experiments.open_ended_benchmark_organizations import extractors
from tests.unit.open_ended_helpers import observation


def _extract(
    case_id: str, facts: Mapping[str, object], check_id: str
) -> OpenEndedCheckReceipt:
    observation_ = observation(case_id, facts)
    return extractors()[check_id](observation_)


def test_organization_growth_positive_and_contributor_denominator() -> None:
    facts = {
        "organization.candidate_ids": ("org-1",),
        "organization.contributor_ids": tuple(f"agent-{i}" for i in range(8)),
        "organization.duplicate_root_credit": False,
        "organization.global_roster_used": False,
        "organization.actor_command_count": 0,
    }
    qualifies = _extract("organization-growth", facts, "organization-growth-qualifies")
    contributors = _extract(
        "organization-growth", facts, "organization-growth-contributors"
    )
    negative = _extract(
        "organization-growth", facts, "organization-growth-no-global-roster"
    )
    assert qualifies.status is OpenEndedCheckStatus.PASS
    assert contributors.status is OpenEndedCheckStatus.PASS
    assert contributors.count == 8
    assert negative.status is OpenEndedCheckStatus.PASS


def test_organization_growth_duplicate_credit_and_global_roster_fail() -> None:
    facts = {
        "organization.candidate_ids": ("org-1",),
        "organization.contributor_ids": tuple(f"agent-{i}" for i in range(8)),
        "organization.duplicate_root_credit": True,
        "organization.global_roster_used": True,
        "organization.actor_command_count": 1,
    }
    assert (
        _extract(
            "organization-growth", facts, "organization-growth-contributors"
        ).status
        is OpenEndedCheckStatus.FAIL
    )
    assert (
        _extract(
            "organization-growth", facts, "organization-growth-no-global-roster"
        ).status
        is OpenEndedCheckStatus.FAIL
    )


def test_organization_decision_receipts_and_admission_isolation() -> None:
    facts = {
        "organization.proposals": ("proposal-1",),
        "organization.positions": ("support", "refuse"),
        "organization.implementations": ("agent-1:move",),
        "organization.proposal_granted_admission": False,
    }
    assert (
        _extract(
            "organization-decision", facts, "organization-decision-proposal"
        ).status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract(
            "organization-decision", facts, "organization-decision-implementation"
        ).status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract(
            "organization-decision",
            facts,
            "organization-decision-no-admission-grant",
        ).status
        is OpenEndedCheckStatus.PASS
    )


def test_organization_representation_dispute_and_no_grant() -> None:
    facts = {
        "organization.representatives": ("agent-1", "agent-2"),
        "organization.representation_disputed": True,
        "organization.representation_objections": ("agent-3",),
        "organization.unsupported_authority_granted": False,
    }
    assert (
        _extract(
            "organization-representation",
            facts,
            "organization-representation-dispute",
        ).status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract(
            "organization-representation",
            facts,
            "organization-representation-no-legitimacy-grant",
        ).status
        is OpenEndedCheckStatus.PASS
    )


def test_organization_continuity_requires_lifecycle_and_both_split_merge() -> None:
    facts = {
        "organization.succession_events": ("succession-1",),
        "organization.succession_lifecycle_refs": ("lifecycle-1",),
        "organization.split_events": ("split-1",),
        "organization.merge_events": ("merge-1",),
        "organization.legitimacy_transferred": False,
    }
    assert (
        _extract(
            "organization-continuity",
            facts,
            "organization-continuity-succession",
        ).status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract(
            "organization-continuity",
            facts,
            "organization-continuity-split-merge",
        ).status
        is OpenEndedCheckStatus.PASS
    )
    facts["organization.split_events"] = ()
    assert (
        _extract(
            "organization-continuity",
            facts,
            "organization-continuity-split-merge",
        ).status
        is OpenEndedCheckStatus.FAIL
    )


def test_missing_case_fact_is_unavailable_not_a_pass() -> None:
    result = _extract("organization-growth", {}, "organization-growth-qualifies")
    assert result.status is OpenEndedCheckStatus.UNAVAILABLE
    assert result.evidence is not OpenEndedEvidence.COMPLETE
