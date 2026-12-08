"""Economic cases and residual controls for the V4-67 benchmark."""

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
    "experiments.open_ended_benchmark_economy"
)

Extractor = Callable[[OpenEndedObservation], OpenEndedCheckReceipt]


def _guard(check_id: str, extractor: Extractor) -> Extractor:
    def wrapped(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
        try:
            return extractor(observation)
        except CaseFactError:
            return unavailable(check_id, observation)

    return wrapped


def _trade_legs(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    legs = fact_sequence(observation, "economy.transfer_legs")
    passed = len(legs) >= 2
    return receipt(
        "trade-supply-legs",
        observation,
        passed=passed,
        reason_code="both_legs_present" if passed else "transfer_leg_missing",
        count=len(legs),
        denominator=max(2, len(legs)),
    )


def _trade_persistence(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    windows = fact_sequence(observation, "economy.persistence_windows")
    adjacent = fact_bool(observation, "economy.windows_adjacent")
    passed = len(windows) >= 2 and adjacent
    return receipt(
        "trade-supply-persistence",
        observation,
        passed=passed,
        reason_code="two_adjacent_windows" if passed else "persistence_short",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="trade-networks",
        count=len(windows),
        denominator=max(2, len(windows)),
    )


def _trade_no_single(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    single = fact_bool(observation, "economy.single_exchange_treated_as_route")
    stock_only = fact_bool(observation, "economy.stock_treated_as_supply")
    passed = not single and not stock_only
    return receipt(
        "trade-supply-no-single-exchange",
        observation,
        passed=passed,
        reason_code="route_requires_repetition"
        if passed
        else "single_exchange_misclassified",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="supply-chains",
    )


def _market_gatherings(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    gatherings = fact_sequence(observation, "economy.market_gatherings")
    passed = bool(gatherings)
    return receipt(
        "market-price-gatherings",
        observation,
        passed=passed,
        reason_code="gathering_observed" if passed else "gathering_missing",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="market-institutions",
    )


def _market_prices(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    prices = fact_sequence(observation, "economy.owner_price_expectations")
    distinct_owners = distinct(
        tuple(
            str(item.get("owner_id", "")) if isinstance(item, Mapping) else str(item)
            for item in prices
        )
    )
    passed = len(distinct_owners) >= 2
    return receipt(
        "market-price-prices",
        observation,
        passed=passed,
        reason_code="subjective_prices_attributed"
        if passed
        else "price_attribution_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="emergent-prices",
        count=len(distinct_owners),
        denominator=max(2, len(distinct_owners)),
    )


def _market_no_universal(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    universal = fact_bool(observation, "economy.universal_price_assumed")
    money_required = fact_bool(observation, "economy.money_required")
    passed = not universal and not money_required
    return receipt(
        "market-price-no-universal-price",
        observation,
        passed=passed,
        reason_code="barter_is_legal" if passed else "universal_price_or_money",
    )


def _credit_promises(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    promises = fact_sequence(observation, "economy.credit_promises")
    transfers = fact_sequence(observation, "economy.executed_transfers")
    passed = bool(promises) and bool(transfers)
    return receipt(
        "credit-accounting-promises",
        observation,
        passed=passed,
        reason_code="promise_and_transfer_separate"
        if passed
        else "promise_or_transfer_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="credit-relationships",
    )


def _credit_default(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    missed = fact_sequence(observation, "economy.missed_due_windows")
    reported = fact_bool(observation, "economy.default_reported")
    passed = bool(missed) and reported
    return receipt(
        "credit-accounting-default",
        observation,
        passed=passed,
        reason_code="default_reported" if passed else "default_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="credit-relationships-default",
    )


def _credit_record_not_truth(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    inaccurate = fact_bool(observation, "economy.accounting_record_inaccurate")
    balance_created = fact_bool(observation, "economy.minted_balance")
    passed = inaccurate and not balance_created
    return receipt(
        "credit-accounting-record-not-truth",
        observation,
        passed=passed,
        reason_code="record_not_truth" if passed else "record_created_truth",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="accounting-ledgers",
    )


def _distribution_channels(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    channels = fact_sequence(observation, "economy.distribution_channels")
    passed = len(channels) >= 2
    return receipt(
        "distribution-mobility-channels",
        observation,
        passed=passed,
        reason_code="channels_separated" if passed else "channel_missing",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="economic-inequality",
        count=len(channels),
        denominator=max(2, len(channels)),
    )


def _distribution_mobility(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    links = fact_sequence(observation, "economy.eligible_cohort_links")
    ties = fact_int(observation, "economy.tie_count")
    passed = bool(links) and ties >= 0
    return receipt(
        "distribution-mobility-mobility",
        observation,
        passed=passed,
        reason_code="eligible_cohort_links" if passed else "cohort_link_missing",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="social-mobility",
        count=len(links),
        denominator=max(1, len(links)),
    )


def _distribution_no_spurious(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    spurious = fact_bool(observation, "economy.spurious_rank_change")
    return receipt(
        "distribution-mobility-no-spurious-mobility",
        observation,
        passed=not spurious,
        reason_code="denominator_stable" if not spurious else "spurious_rank_change",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="social-mobility",
    )


def _cascade_endpoint(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    endpoint = fact_sequence(observation, "economy.route_closure_endpoint")
    passed = bool(endpoint)
    return receipt(
        "economic-cascade-route-endpoint",
        observation,
        passed=passed,
        reason_code="native_endpoint_verified" if passed else "endpoint_missing",
    )


def _cascade_downstream(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    downstream = fact_sequence(observation, "economy.downstream_dependency_edges")
    passed = bool(downstream)
    return receipt(
        "economic-cascade-downstream",
        observation,
        passed=passed,
        reason_code="dependency_evidence_present" if passed else "dependency_missing",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="economic-cascades",
        count=len(downstream),
        denominator=max(1, len(downstream)),
    )


def _cascade_observed(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    hypothetical = fact_bool(observation, "economy.hypothetical_as_observed")
    cross_run = fact_bool(observation, "economy.cross_run_attribution")
    passed = not hypothetical and not cross_run
    return receipt(
        "economic-cascade-observed-vs-hypothetical",
        observation,
        passed=passed,
        reason_code="observed_and_hypothetical_separate"
        if passed
        else "cascade_overclaimed",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="economic-cascades",
    )


_EXTRACTORS: Final[dict[str, Extractor]] = {
    "trade-supply-legs": _guard("trade-supply-legs", _trade_legs),
    "trade-supply-persistence": _guard("trade-supply-persistence", _trade_persistence),
    "trade-supply-no-single-exchange": _guard(
        "trade-supply-no-single-exchange", _trade_no_single
    ),
    "market-price-gatherings": _guard("market-price-gatherings", _market_gatherings),
    "market-price-prices": _guard("market-price-prices", _market_prices),
    "market-price-no-universal-price": _guard(
        "market-price-no-universal-price", _market_no_universal
    ),
    "credit-accounting-promises": _guard(
        "credit-accounting-promises", _credit_promises
    ),
    "credit-accounting-default": _guard("credit-accounting-default", _credit_default),
    "credit-accounting-record-not-truth": _guard(
        "credit-accounting-record-not-truth", _credit_record_not_truth
    ),
    "distribution-mobility-channels": _guard(
        "distribution-mobility-channels", _distribution_channels
    ),
    "distribution-mobility-mobility": _guard(
        "distribution-mobility-mobility", _distribution_mobility
    ),
    "distribution-mobility-no-spurious-mobility": _guard(
        "distribution-mobility-no-spurious-mobility", _distribution_no_spurious
    ),
    "economic-cascade-route-endpoint": _guard(
        "economic-cascade-route-endpoint", _cascade_endpoint
    ),
    "economic-cascade-downstream": _guard(
        "economic-cascade-downstream", _cascade_downstream
    ),
    "economic-cascade-observed-vs-hypothetical": _guard(
        "economic-cascade-observed-vs-hypothetical", _cascade_observed
    ),
}


def cases() -> tuple[OpenEndedCaseSpec, ...]:
    return tuple(
        get_case(case_id)
        for case_id in (
            "trade-supply",
            "market-price",
            "credit-accounting",
            "distribution-mobility",
            "economic-cascade",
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
