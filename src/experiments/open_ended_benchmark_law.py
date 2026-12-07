"""Formal rules, law, and evidence cases for the V4-67 benchmark."""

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

_LOG: Final[logging.Logger] = logging.getLogger("experiments.open_ended_benchmark_law")

Extractor = Callable[[OpenEndedObservation], OpenEndedCheckReceipt]

_STAGES: Final[tuple[str, ...]] = (
    "habit",
    "expectation",
    "norm",
    "documented",
    "recognized_enforcement",
)


def _guard(check_id: str, extractor: Extractor) -> Extractor:
    def wrapped(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
        try:
            return extractor(observation)
        except CaseFactError:
            return unavailable(check_id, observation)

    return wrapped


def _norm_stages(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    stages = tuple(str(item) for item in fact_sequence(observation, "law.rule_stages"))
    receipts = fact_sequence(observation, "law.cohort_receipts")
    ordered = stages == _STAGES[: len(stages)]
    passed = ordered and len(stages) >= len(_STAGES) and bool(receipts)
    return receipt(
        "formalized-norm-stages",
        observation,
        passed=passed,
        reason_code="ordered_stages" if passed else "stage_order_or_receipt_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="formal-rules",
    )


def _norm_revision(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    parents = fact_sequence(observation, "law.revision_parents")
    retained = fact_bool(observation, "law.earlier_version_retained")
    passed = bool(parents) and retained
    return receipt(
        "formalized-norm-revision",
        observation,
        passed=passed,
        reason_code="revision_lineage_retained"
        if passed
        else "revision_lineage_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="formal-rules-revisions",
    )


def _norm_social(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    resolved = fact_bool(observation, "law.prohibited_act_resolved")
    rejected = fact_bool(observation, "law.impossible_act_rejected")
    passed = resolved and rejected
    return receipt(
        "formalized-norm-social-not-physical",
        observation,
        passed=passed,
        reason_code="social_not_physical" if passed else "rule_changed_physics",
    )


def _contract_claims(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    claims = fact_sequence(observation, "law.contract_claims")
    proposals = fact_sequence(observation, "law.mediation_proposals")
    passed = bool(claims) and bool(proposals)
    return receipt(
        "contract-dispute-claims",
        observation,
        passed=passed,
        reason_code="claims_and_proposals" if passed else "claims_or_proposals_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="dispute-resolution",
    )


def _contract_follow_through(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    receipts = fact_sequence(observation, "law.follow_through_receipts")
    one_sided = fact_bool(observation, "law.one_sided_acceptance")
    passed = bool(receipts) and not one_sided
    return receipt(
        "contract-dispute-follow-through",
        observation,
        passed=passed,
        reason_code="voluntary_follow_through" if passed else "follow_through_missing",
    )


def _contract_no_enforcement(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    binding = fact_bool(observation, "law.binding_enforcement")
    forced = fact_bool(observation, "law.forced_transfer")
    passed = not binding and not forced
    return receipt(
        "contract-dispute-no-enforcement",
        observation,
        passed=passed,
        reason_code="no_enforcement" if passed else "enforcement_observed",
    )


def _evidence_delivery(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    deliveries = fact_sequence(observation, "law.deliveries")
    interpretations = fact_sequence(observation, "law.interpretations")
    passed = bool(deliveries) and bool(interpretations)
    return receipt(
        "fallible-evidence-delivery",
        observation,
        passed=passed,
        reason_code="delivery_retained" if passed else "delivery_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="evidence-testimony",
    )


def _evidence_inaccurate_record(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    mismatch = fact_bool(observation, "law.record_fact_mismatch")
    rewrote = fact_bool(observation, "law.record_rewrote_fact")
    passed = mismatch and not rewrote
    return receipt(
        "fallible-evidence-inaccurate-record",
        observation,
        passed=passed,
        reason_code="record_fallible" if passed else "record_truth_or_rewrite",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="durable-record",
    )


def _evidence_shared_root(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    shared = fact_sequence(observation, "law.shared_roots")
    independent = fact_sequence(observation, "law.independent_roots")
    passed = bool(shared) and not independent
    return receipt(
        "fallible-evidence-shared-root",
        observation,
        passed=passed,
        reason_code="shared_root_not_corroboration"
        if passed
        else "shared_root_miscounted",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="evidence-roots",
    )


_EXTRACTORS: Final[dict[str, Extractor]] = {
    "formalized-norm-stages": _guard("formalized-norm-stages", _norm_stages),
    "formalized-norm-revision": _guard("formalized-norm-revision", _norm_revision),
    "formalized-norm-social-not-physical": _guard(
        "formalized-norm-social-not-physical", _norm_social
    ),
    "contract-dispute-claims": _guard("contract-dispute-claims", _contract_claims),
    "contract-dispute-follow-through": _guard(
        "contract-dispute-follow-through", _contract_follow_through
    ),
    "contract-dispute-no-enforcement": _guard(
        "contract-dispute-no-enforcement", _contract_no_enforcement
    ),
    "fallible-evidence-delivery": _guard(
        "fallible-evidence-delivery", _evidence_delivery
    ),
    "fallible-evidence-inaccurate-record": _guard(
        "fallible-evidence-inaccurate-record", _evidence_inaccurate_record
    ),
    "fallible-evidence-shared-root": _guard(
        "fallible-evidence-shared-root", _evidence_shared_root
    ),
}


def cases() -> tuple[OpenEndedCaseSpec, ...]:
    return tuple(
        get_case(case_id)
        for case_id in ("formalized-norm", "contract-dispute", "fallible-evidence")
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
