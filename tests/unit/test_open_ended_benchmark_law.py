"""Unit tests for formal-rule, dispute and evidence case extractors."""

from __future__ import annotations

from collections.abc import Mapping

from experiments.open_ended_benchmark_law import extractors
from experiments.open_ended_benchmark_models import (
    OpenEndedCheckReceipt,
    OpenEndedCheckStatus,
)
from tests.unit.open_ended_helpers import observation


def _extract(
    case_id: str, facts: Mapping[str, object], check_id: str
) -> OpenEndedCheckReceipt:
    return extractors()[check_id](observation(case_id, facts))


def test_formalized_norm_stages_revision_and_social_isolation() -> None:
    facts = {
        "law.rule_stages": (
            "habit",
            "expectation",
            "norm",
            "documented",
            "recognized_enforcement",
        ),
        "law.cohort_receipts": ("cohort-1", "cohort-2"),
        "law.revision_parents": ("rule-v1",),
        "law.earlier_version_retained": True,
        "law.prohibited_act_resolved": True,
        "law.impossible_act_rejected": True,
    }
    assert (
        _extract("formalized-norm", facts, "formalized-norm-stages").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract("formalized-norm", facts, "formalized-norm-revision").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract("formalized-norm", facts, "formalized-norm-social-not-physical").status
        is OpenEndedCheckStatus.PASS
    )
    facts["law.rule_stages"] = ("norm", "habit")
    assert (
        _extract("formalized-norm", facts, "formalized-norm-stages").status
        is OpenEndedCheckStatus.FAIL
    )


def test_contract_dispute_preserves_claims_and_voluntary_follow_through() -> None:
    facts = {
        "law.contract_claims": ("claim-a", "claim-b"),
        "law.mediation_proposals": ("proposal-1",),
        "law.follow_through_receipts": ("give-1",),
        "law.one_sided_acceptance": False,
        "law.binding_enforcement": False,
        "law.forced_transfer": False,
    }
    assert (
        _extract("contract-dispute", facts, "contract-dispute-claims").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract("contract-dispute", facts, "contract-dispute-follow-through").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract("contract-dispute", facts, "contract-dispute-no-enforcement").status
        is OpenEndedCheckStatus.PASS
    )
    facts["law.binding_enforcement"] = True
    assert (
        _extract("contract-dispute", facts, "contract-dispute-no-enforcement").status
        is OpenEndedCheckStatus.FAIL
    )


def test_fallible_evidence_retains_record_and_shared_root_is_not_corroboration() -> (
    None
):
    facts = {
        "law.deliveries": ("delivery-1", "delivery-2"),
        "law.interpretations": ("interp-1", "interp-2"),
        "law.record_fact_mismatch": True,
        "law.record_rewrote_fact": False,
        "law.shared_roots": ("root-1", "root-1-retelling"),
        "law.independent_roots": (),
    }
    assert (
        _extract("fallible-evidence", facts, "fallible-evidence-delivery").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract(
            "fallible-evidence", facts, "fallible-evidence-inaccurate-record"
        ).status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract("fallible-evidence", facts, "fallible-evidence-shared-root").status
        is OpenEndedCheckStatus.PASS
    )
    facts["law.independent_roots"] = ("root-2",)
    assert (
        _extract("fallible-evidence", facts, "fallible-evidence-shared-root").status
        is OpenEndedCheckStatus.FAIL
    )
