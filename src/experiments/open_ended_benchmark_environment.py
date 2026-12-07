"""Ecology, disruption, and continuity cases for the V4-67 benchmark."""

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
    "experiments.open_ended_benchmark_environment"
)

Extractor = Callable[[OpenEndedObservation], OpenEndedCheckReceipt]


def _guard(check_id: str, extractor: Extractor) -> Extractor:
    def wrapped(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
        try:
            return extractor(observation)
        except CaseFactError:
            return unavailable(check_id, observation)

    return wrapped


def _renewal_trace(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    traces = fact_sequence(observation, "environment.stock_traces")
    stock_ids = fact_sequence(observation, "environment.stock_ids")
    passed = bool(traces) and bool(stock_ids)
    return receipt(
        "renewal-overdraw-stock-trace",
        observation,
        passed=passed,
        reason_code="exact_stock_trace" if passed else "stock_trace_missing",
        source_kind=OpenEndedSourceKind.REPLAY,
        reference_id="ecology-replay",
        count=len(traces),
        denominator=max(1, len(traces)),
    )


def _renewal_recovery(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    recovery = fact_sequence(observation, "environment.recovery_windows")
    degradation = fact_sequence(observation, "environment.degradation_windows")
    passed = bool(recovery) or bool(degradation)
    return receipt(
        "renewal-overdraw-recovery",
        observation,
        passed=passed,
        reason_code="recovery_or_degradation_measured" if passed else "window_missing",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="ecology-history",
    )


def _renewal_belief_no_effect(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    changed = fact_bool(observation, "environment.belief_changed_stock")
    return receipt(
        "renewal-overdraw-belief-no-effect",
        observation,
        passed=not changed,
        reason_code="belief_not_physics" if not changed else "belief_changed_stock",
    )


def _commons_pressure(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    pressure = fact_sequence(observation, "environment.pressure_windows")
    passed = bool(pressure)
    return receipt(
        "commons-response-pressure",
        observation,
        passed=passed,
        reason_code="native_pressure_verified" if passed else "pressure_missing",
        source_kind=OpenEndedSourceKind.REPLAY,
        reference_id="commons-stock",
    )


def _commons_declarations(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    declarations = fact_sequence(observation, "environment.governance_declarations")
    uptake = fact_sequence(observation, "environment.governance_uptake")
    passed = bool(declarations) and bool(uptake)
    return receipt(
        "commons-response-declarations",
        observation,
        passed=passed,
        reason_code="attempt_and_uptake_separate" if passed else "uptake_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="commons-governance",
    )


def _commons_no_forced_rest(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    forced = fact_bool(observation, "environment.rules_forced_rest")
    return receipt(
        "commons-response-no-forced-rest",
        observation,
        passed=not forced,
        reason_code="rules_do_not_force_rest" if not forced else "rules_forced_rest",
    )


def _disaster_loss(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    loss = fact_sequence(observation, "environment.physical_loss")
    passed = bool(loss)
    return receipt(
        "disaster-infrastructure-loss",
        observation,
        passed=passed,
        reason_code="physical_loss_replayed" if passed else "loss_missing",
        source_kind=OpenEndedSourceKind.REPLAY,
        reference_id="disaster-replay",
    )


def _disaster_route_change(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    change = fact_sequence(observation, "environment.route_service_change")
    passed = bool(change)
    return receipt(
        "disaster-infrastructure-route-change",
        observation,
        passed=passed,
        reason_code="route_change_observed" if passed else "route_change_missing",
    )


def _disaster_no_analytical(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    substituted = fact_bool(observation, "environment.analytical_flag_substituted")
    return receipt(
        "disaster-infrastructure-no-analytical-flag",
        observation,
        passed=not substituted,
        reason_code="physical_loss_only"
        if not substituted
        else "analytical_flag_substituted",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="resilience-report",
    )


def _knowledge_object_loss(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    objects = fact_sequence(observation, "environment.lost_objects")
    passed = bool(objects)
    return receipt(
        "shock-knowledge-loss-object",
        observation,
        passed=passed,
        reason_code="object_loss_replayed" if passed else "object_loss_missing",
        source_kind=OpenEndedSourceKind.REPLAY,
        reference_id="causal-boundary",
    )


def _knowledge_availability(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    availability = fact_sequence(observation, "environment.knowledge_availability")
    passed = bool(availability)
    return receipt(
        "shock-knowledge-loss-knowledge",
        observation,
        passed=passed,
        reason_code="knowledge_measured_separately" if passed else "knowledge_missing",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="knowledge-genealogy",
    )


def _knowledge_coverage(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    complete = fact_bool(observation, "environment.coverage_complete")
    passed = not complete
    return receipt(
        "shock-knowledge-loss-coverage",
        observation,
        passed=passed,
        reason_code="explicit_coverage_gap" if passed else "coverage_overclaimed",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="coverage",
    )


def _fragmentation_panels(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    panels = fact_sequence(observation, "environment.resilience_panels")
    passed = bool(panels)
    return receipt(
        "fragmentation-recovery-panels",
        observation,
        passed=passed,
        reason_code="panels_emitted" if passed else "panels_missing",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="societal-resilience",
    )


def _fragmentation_successor(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    successor = fact_sequence(observation, "environment.successor_evidence")
    continuity = fact_sequence(observation, "environment.continuity_evidence")
    passed = bool(successor) or bool(continuity)
    return receipt(
        "fragmentation-recovery-successor",
        observation,
        passed=passed,
        reason_code="successor_or_continuity_evidence"
        if passed
        else "no_compatible_history",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="collapse-recovery",
    )


def _fragmentation_no_magic(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    transition = fact_bool(observation, "environment.collapse_state_transition")
    return receipt(
        "fragmentation-recovery-no-magic-collapse",
        observation,
        passed=not transition,
        reason_code="collapse_is_analytical"
        if not transition
        else "collapse_state_transition",
    )


_EXTRACTORS: Final[dict[str, Extractor]] = {
    "renewal-overdraw-stock-trace": _guard(
        "renewal-overdraw-stock-trace", _renewal_trace
    ),
    "renewal-overdraw-recovery": _guard("renewal-overdraw-recovery", _renewal_recovery),
    "renewal-overdraw-belief-no-effect": _guard(
        "renewal-overdraw-belief-no-effect", _renewal_belief_no_effect
    ),
    "commons-response-pressure": _guard("commons-response-pressure", _commons_pressure),
    "commons-response-declarations": _guard(
        "commons-response-declarations", _commons_declarations
    ),
    "commons-response-no-forced-rest": _guard(
        "commons-response-no-forced-rest", _commons_no_forced_rest
    ),
    "disaster-infrastructure-loss": _guard(
        "disaster-infrastructure-loss", _disaster_loss
    ),
    "disaster-infrastructure-route-change": _guard(
        "disaster-infrastructure-route-change", _disaster_route_change
    ),
    "disaster-infrastructure-no-analytical-flag": _guard(
        "disaster-infrastructure-no-analytical-flag", _disaster_no_analytical
    ),
    "shock-knowledge-loss-object": _guard(
        "shock-knowledge-loss-object", _knowledge_object_loss
    ),
    "shock-knowledge-loss-knowledge": _guard(
        "shock-knowledge-loss-knowledge", _knowledge_availability
    ),
    "shock-knowledge-loss-coverage": _guard(
        "shock-knowledge-loss-coverage", _knowledge_coverage
    ),
    "fragmentation-recovery-panels": _guard(
        "fragmentation-recovery-panels", _fragmentation_panels
    ),
    "fragmentation-recovery-successor": _guard(
        "fragmentation-recovery-successor", _fragmentation_successor
    ),
    "fragmentation-recovery-no-magic-collapse": _guard(
        "fragmentation-recovery-no-magic-collapse", _fragmentation_no_magic
    ),
}


def cases() -> tuple[OpenEndedCaseSpec, ...]:
    return tuple(
        get_case(case_id)
        for case_id in (
            "renewal-overdraw",
            "commons-response",
            "disaster-infrastructure",
            "shock-knowledge-loss",
            "fragmentation-recovery",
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
