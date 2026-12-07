"""Organization and coordination cases for the V4-67 benchmark."""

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
    OpenEndedDomain,
    OpenEndedSourceKind,
)
from experiments.open_ended_benchmark_suite import get_case

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.open_ended_benchmark_organizations"
)

Extractor = Callable[[OpenEndedObservation], OpenEndedCheckReceipt]


def _guard(check_id: str, extractor: Extractor) -> Extractor:
    def wrapped(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
        try:
            return extractor(observation)
        except CaseFactError:
            return unavailable(check_id, observation)

    return wrapped


def _growth_qualifies(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    candidates = fact_sequence(observation, "organization.candidate_ids")
    contributors = distinct(fact_sequence(observation, "organization.contributor_ids"))
    passed = bool(candidates) and len(contributors) >= 2
    return receipt(
        "organization-growth-qualifies",
        observation,
        passed=passed,
        reason_code="candidate_qualified" if passed else "candidate_missing",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="organization-candidates",
        count=len(candidates),
        denominator=max(1, len(candidates)),
    )


def _growth_contributors(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    contributors = distinct(fact_sequence(observation, "organization.contributor_ids"))
    duplicate = fact_bool(observation, "organization.duplicate_root_credit")
    passed = len(contributors) >= 8 and not duplicate
    return receipt(
        "organization-growth-contributors",
        observation,
        passed=passed,
        reason_code=(
            "contributor_denominator_met" if passed else "contributor_denominator_short"
        ),
        source_kind=OpenEndedSourceKind.CAPTURE,
        reference_id="organization-contributors",
        count=len(contributors),
        denominator=max(8, len(contributors)),
    )


def _growth_no_roster(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    roster = fact_bool(observation, "organization.global_roster_used")
    actor_commands = fact_int(observation, "organization.actor_command_count")
    passed = not roster and actor_commands == 0
    return receipt(
        "organization-growth-no-global-roster",
        observation,
        passed=passed,
        reason_code="no_global_roster" if passed else "global_roster_used",
    )


def _decision_proposal(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    proposals = fact_sequence(observation, "organization.proposals")
    positions = fact_sequence(observation, "organization.positions")
    passed = bool(proposals) and bool(positions)
    return receipt(
        "organization-decision-proposal",
        observation,
        passed=passed,
        reason_code="proposal_retained" if passed else "proposal_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="organization-agency",
    )


def _decision_implementation(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    implementations = fact_sequence(observation, "organization.implementations")
    passed = bool(implementations)
    return receipt(
        "organization-decision-implementation",
        observation,
        passed=passed,
        reason_code="implementation_retained" if passed else "implementation_missing",
    )


def _decision_no_admission(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    granted = fact_bool(observation, "organization.proposal_granted_admission")
    return receipt(
        "organization-decision-no-admission-grant",
        observation,
        passed=not granted,
        reason_code="admission_unchanged"
        if not granted
        else "proposal_granted_admission",
    )


def _representation_dispute(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    rows = fact_sequence(observation, "organization.representatives")
    contested = fact_bool(observation, "organization.representation_disputed")
    passed = contested or len(rows) >= 2
    return receipt(
        "organization-representation-dispute",
        observation,
        passed=passed,
        reason_code="dispute_retained" if passed else "no_dispute",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="delegation-representation",
    )


def _representation_objection(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    objections = fact_sequence(observation, "organization.representation_objections")
    passed = bool(objections)
    return receipt(
        "organization-representation-objection",
        observation,
        passed=passed,
        reason_code="objection_retained" if passed else "objection_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="delegation-representation-objections",
    )


def _representation_no_grant(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    granted = fact_bool(observation, "organization.unsupported_authority_granted")
    return receipt(
        "organization-representation-no-legitimacy-grant",
        observation,
        passed=not granted,
        reason_code="authority_unchanged"
        if not granted
        else "unsupported_authority_granted",
    )


def _continuity_succession(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    succession = fact_sequence(observation, "organization.succession_events")
    lifecycle = fact_sequence(observation, "organization.succession_lifecycle_refs")
    passed = bool(succession) and bool(lifecycle)
    return receipt(
        "organization-continuity-succession",
        observation,
        passed=passed,
        reason_code="succession_bound" if passed else "succession_unbound",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="organization-lineage",
    )


def _continuity_split_merge(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    splits = fact_sequence(observation, "organization.split_events")
    merges = fact_sequence(observation, "organization.merge_events")
    passed = bool(splits) and bool(merges)
    return receipt(
        "organization-continuity-split-merge",
        observation,
        passed=passed,
        reason_code="split_merge_retained" if passed else "split_merge_incomplete",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="organization-lineage",
    )


def _continuity_no_legacy(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    transferred = fact_bool(observation, "organization.legitimacy_transferred")
    return receipt(
        "organization-continuity-no-legacy-transfer",
        observation,
        passed=not transferred,
        reason_code="no_legacy_transfer"
        if not transferred
        else "legacy_transfer_observed",
    )


_EXTRACTORS: Final[dict[str, Extractor]] = {
    "organization-growth-qualifies": _guard(
        "organization-growth-qualifies", _growth_qualifies
    ),
    "organization-growth-contributors": _guard(
        "organization-growth-contributors", _growth_contributors
    ),
    "organization-growth-no-global-roster": _guard(
        "organization-growth-no-global-roster", _growth_no_roster
    ),
    "organization-decision-proposal": _guard(
        "organization-decision-proposal", _decision_proposal
    ),
    "organization-decision-implementation": _guard(
        "organization-decision-implementation", _decision_implementation
    ),
    "organization-decision-no-admission-grant": _guard(
        "organization-decision-no-admission-grant", _decision_no_admission
    ),
    "organization-representation-dispute": _guard(
        "organization-representation-dispute", _representation_dispute
    ),
    "organization-representation-objection": _guard(
        "organization-representation-objection", _representation_objection
    ),
    "organization-representation-no-legitimacy-grant": _guard(
        "organization-representation-no-legitimacy-grant", _representation_no_grant
    ),
    "organization-continuity-succession": _guard(
        "organization-continuity-succession", _continuity_succession
    ),
    "organization-continuity-split-merge": _guard(
        "organization-continuity-split-merge", _continuity_split_merge
    ),
    "organization-continuity-no-legacy-transfer": _guard(
        "organization-continuity-no-legacy-transfer", _continuity_no_legacy
    ),
}


def cases() -> tuple[OpenEndedCaseSpec, ...]:
    return tuple(
        case
        for case in (
            get_case(case_id)
            for case_id in (
                "organization-growth",
                "organization-decision",
                "organization-representation",
                "organization-continuity",
            )
        )
        if case.domain is OpenEndedDomain.ORGANIZATIONS
    )


def extractors() -> Mapping[str, Extractor]:
    return dict(_EXTRACTORS)


def fixture_builders() -> Mapping[str, str]:
    """Fixture IDs backed by this module (generic native resolver fallback)."""
    return {
        variant.fixture_id: variant.config_builder_id
        for case in cases()
        for variant in case.variants
    }


__all__ = ["cases", "extractors", "fixture_builders"]
