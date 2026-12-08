"""Unit tests for inter-society case extractors."""

from __future__ import annotations

from collections.abc import Mapping

from experiments.open_ended_benchmark_inter_society import extractors
from experiments.open_ended_benchmark_models import (
    OpenEndedCheckReceipt,
    OpenEndedCheckStatus,
)
from tests.unit.open_ended_helpers import observation


def _extract(
    case_id: str, facts: Mapping[str, object], check_id: str
) -> OpenEndedCheckReceipt:
    return extractors()[check_id](observation(case_id, facts))


def test_diplomacy_and_treaty_retain_declarations_and_violations() -> None:
    facts = {
        "inter.diplomatic_deliveries": ("delivery-1",),
        "inter.treaty_versions": ("v1", "v2"),
        "inter.violation_observations": ("violation-1",),
        "inter.magical_enforcement": False,
        "inter.physical_rollback": False,
    }
    assert (
        _extract("diplomacy-treaty", facts, "diplomacy-treaty-declarations").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract("diplomacy-treaty", facts, "diplomacy-treaty-violation").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract(
            "diplomacy-treaty", facts, "diplomacy-treaty-no-magic-enforcement"
        ).status
        is OpenEndedCheckStatus.PASS
    )
    facts["inter.physical_rollback"] = True
    assert (
        _extract(
            "diplomacy-treaty", facts, "diplomacy-treaty-no-magic-enforcement"
        ).status
        is OpenEndedCheckStatus.FAIL
    )


def test_contested_border_keeps_claim_use_and_power_separate() -> None:
    facts = {
        "inter.territorial_claims": ("claim-a", "claim-b"),
        "inter.claims_overlap": True,
        "inter.observed_uses": ("use-1",),
        "inter.claim_granted_power": False,
    }
    assert (
        _extract("contested-border", facts, "contested-border-claims").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract("contested-border", facts, "contested-border-use").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract("contested-border", facts, "contested-border-no-world-power").status
        is OpenEndedCheckStatus.PASS
    )
    facts["inter.claim_granted_power"] = True
    assert (
        _extract("contested-border", facts, "contested-border-no-world-power").status
        is OpenEndedCheckStatus.FAIL
    )


def test_conflict_requires_actions_and_separates_ceasefire_statement() -> None:
    facts = {
        "inter.conflict_actions": ("attack-1",),
        "inter.ceasefire_declarations": ("ceasefire-1",),
        "inter.post_ceasefire_behavior": ("hold-1",),
        "inter.conflict_speech_only": False,
        "inter.forced_peace": False,
    }
    assert (
        _extract("conflict-ceasefire", facts, "conflict-ceasefire-actions").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract("conflict-ceasefire", facts, "conflict-ceasefire-ceasefire").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract(
            "conflict-ceasefire",
            facts,
            "conflict-ceasefire-no-declaration-conflict",
        ).status
        is OpenEndedCheckStatus.PASS
    )
    facts["inter.conflict_speech_only"] = True
    assert (
        _extract(
            "conflict-ceasefire",
            facts,
            "conflict-ceasefire-no-declaration-conflict",
        ).status
        is OpenEndedCheckStatus.FAIL
    )


def test_migration_contact_counts_unique_window_arrivals_and_no_auto_integration() -> (
    None
):
    facts = {
        "inter.completed_journeys": ("journey-1",),
        "inter.arrival_ids": tuple(f"agent-{i}" for i in range(8)),
        "inter.window_arrival_ids": tuple(f"agent-{i}" for i in range(8)),
        "inter.window_boundaries": 32,
        "inter.automatic_integration": False,
    }
    assert (
        _extract("migration-contact", facts, "migration-contact-journeys").status
        is OpenEndedCheckStatus.PASS
    )
    mass = _extract("migration-contact", facts, "migration-contact-mass-window")
    assert mass.status is OpenEndedCheckStatus.PASS
    assert mass.count == 8
    assert (
        _extract(
            "migration-contact",
            facts,
            "migration-contact-no-auto-integration",
        ).status
        is OpenEndedCheckStatus.PASS
    )
    facts["inter.window_arrival_ids"] = ("agent-1",) * 8
    short = _extract("migration-contact", facts, "migration-contact-mass-window")
    assert short.status is OpenEndedCheckStatus.FAIL
    assert short.count == 1
