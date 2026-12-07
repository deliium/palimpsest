"""Inter-society dynamics cases for the V4-67 benchmark."""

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
    "experiments.open_ended_benchmark_inter_society"
)

Extractor = Callable[[OpenEndedObservation], OpenEndedCheckReceipt]


def _guard(check_id: str, extractor: Extractor) -> Extractor:
    def wrapped(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
        try:
            return extractor(observation)
        except CaseFactError:
            return unavailable(check_id, observation)

    return wrapped


def _diplomacy_declarations(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    deliveries = fact_sequence(observation, "inter.diplomatic_deliveries")
    versions = fact_sequence(observation, "inter.treaty_versions")
    passed = bool(deliveries) and bool(versions)
    return receipt(
        "diplomacy-treaty-declarations",
        observation,
        passed=passed,
        reason_code="delivery_and_version" if passed else "declaration_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="diplomacy-treaties",
    )


def _diplomacy_violation(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    violations = fact_sequence(observation, "inter.violation_observations")
    passed = bool(violations)
    return receipt(
        "diplomacy-treaty-violation",
        observation,
        passed=passed,
        reason_code="violation_retained" if passed else "violation_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="diplomacy-violations",
    )


def _diplomacy_no_magic(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    magical = fact_bool(observation, "inter.magical_enforcement")
    rollback = fact_bool(observation, "inter.physical_rollback")
    passed = not magical and not rollback
    return receipt(
        "diplomacy-treaty-no-magic-enforcement",
        observation,
        passed=passed,
        reason_code="social_enforcement_only" if passed else "magical_enforcement",
    )


def _border_claims(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    claims = fact_sequence(observation, "inter.territorial_claims")
    overlap = fact_bool(observation, "inter.claims_overlap")
    passed = len(claims) >= 2 and overlap
    return receipt(
        "contested-border-claims",
        observation,
        passed=passed,
        reason_code="overlapping_claims" if passed else "claims_not_overlapping",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="borders-claims",
    )


def _border_use(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    uses = fact_sequence(observation, "inter.observed_uses")
    passed = bool(uses)
    return receipt(
        "contested-border-use",
        observation,
        passed=passed,
        reason_code="use_observed" if passed else "use_missing",
    )


def _border_no_power(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    granted = fact_bool(observation, "inter.claim_granted_power")
    return receipt(
        "contested-border-no-world-power",
        observation,
        passed=not granted,
        reason_code="claim_not_permission" if not granted else "claim_granted_power",
    )


def _conflict_actions(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    actions = fact_sequence(observation, "inter.conflict_actions")
    passed = bool(actions)
    return receipt(
        "conflict-ceasefire-actions",
        observation,
        passed=passed,
        reason_code="conflict_actions_committed" if passed else "action_missing",
    )


def _conflict_ceasefire(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    declarations = fact_sequence(observation, "inter.ceasefire_declarations")
    behavior = fact_sequence(observation, "inter.post_ceasefire_behavior")
    passed = bool(declarations) and bool(behavior)
    return receipt(
        "conflict-ceasefire-ceasefire",
        observation,
        passed=passed,
        reason_code="statement_and_behavior" if passed else "behavior_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="organized-conflict-ceasefire",
    )


def _conflict_not_speech(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    speech_only = fact_bool(observation, "inter.conflict_speech_only")
    forced_peace = fact_bool(observation, "inter.forced_peace")
    passed = not speech_only and not forced_peace
    return receipt(
        "conflict-ceasefire-no-declaration-conflict",
        observation,
        passed=passed,
        reason_code="actions_required" if passed else "speech_counted_as_conflict",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="organized-conflict-analysis",
    )


def _migration_journeys(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    journeys = fact_sequence(observation, "inter.completed_journeys")
    arrivals = distinct(fact_sequence(observation, "inter.arrival_ids"))
    passed = bool(journeys) and bool(arrivals)
    return receipt(
        "migration-contact-journeys",
        observation,
        passed=passed,
        reason_code="journeys_and_arrivals" if passed else "journey_missing",
        count=len(arrivals),
        denominator=max(1, len(arrivals)),
    )


def _migration_mass(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    arrivals = distinct(fact_sequence(observation, "inter.window_arrival_ids"))
    window = fact_int(observation, "inter.window_boundaries")
    passed = len(arrivals) >= 8 and window <= 32
    return receipt(
        "migration-contact-mass-window",
        observation,
        passed=passed,
        reason_code="mass_window_met" if passed else "mass_window_short",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="migration-displacement",
        count=len(arrivals),
        denominator=max(8, len(arrivals)),
    )


def _migration_no_integration(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    integrated = fact_bool(observation, "inter.automatic_integration")
    return receipt(
        "migration-contact-no-auto-integration",
        observation,
        passed=not integrated,
        reason_code="contact_is_not_integration"
        if not integrated
        else "auto_integration_observed",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="migration-displacement",
    )


_EXTRACTORS: Final[dict[str, Extractor]] = {
    "diplomacy-treaty-declarations": _guard(
        "diplomacy-treaty-declarations", _diplomacy_declarations
    ),
    "diplomacy-treaty-violation": _guard(
        "diplomacy-treaty-violation", _diplomacy_violation
    ),
    "diplomacy-treaty-no-magic-enforcement": _guard(
        "diplomacy-treaty-no-magic-enforcement", _diplomacy_no_magic
    ),
    "contested-border-claims": _guard("contested-border-claims", _border_claims),
    "contested-border-use": _guard("contested-border-use", _border_use),
    "contested-border-no-world-power": _guard(
        "contested-border-no-world-power", _border_no_power
    ),
    "conflict-ceasefire-actions": _guard(
        "conflict-ceasefire-actions", _conflict_actions
    ),
    "conflict-ceasefire-ceasefire": _guard(
        "conflict-ceasefire-ceasefire", _conflict_ceasefire
    ),
    "conflict-ceasefire-no-declaration-conflict": _guard(
        "conflict-ceasefire-no-declaration-conflict", _conflict_not_speech
    ),
    "migration-contact-journeys": _guard(
        "migration-contact-journeys", _migration_journeys
    ),
    "migration-contact-mass-window": _guard(
        "migration-contact-mass-window", _migration_mass
    ),
    "migration-contact-no-auto-integration": _guard(
        "migration-contact-no-auto-integration", _migration_no_integration
    ),
}


def cases() -> tuple[OpenEndedCaseSpec, ...]:
    return tuple(
        get_case(case_id)
        for case_id in (
            "diplomacy-treaty",
            "contested-border",
            "conflict-ceasefire",
            "migration-contact",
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
