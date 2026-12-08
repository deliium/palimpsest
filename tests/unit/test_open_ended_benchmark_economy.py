"""Unit tests for economic case extractors."""

from __future__ import annotations

from collections.abc import Mapping

from experiments.open_ended_benchmark_economy import extractors
from experiments.open_ended_benchmark_models import (
    OpenEndedCheckReceipt,
    OpenEndedCheckStatus,
)
from tests.unit.open_ended_helpers import observation


def _extract(
    case_id: str, facts: Mapping[str, object], check_id: str
) -> OpenEndedCheckReceipt:
    return extractors()[check_id](observation(case_id, facts))


def test_trade_route_requires_two_legs_and_adjacent_windows() -> None:
    facts = {
        "economy.transfer_legs": ("leg-1", "leg-2"),
        "economy.persistence_windows": ("w1", "w2"),
        "economy.windows_adjacent": True,
        "economy.single_exchange_treated_as_route": False,
        "economy.stock_treated_as_supply": False,
    }
    assert (
        _extract("trade-supply", facts, "trade-supply-legs").status
        is OpenEndedCheckStatus.PASS
    )
    persistence = _extract("trade-supply", facts, "trade-supply-persistence")
    assert persistence.status is OpenEndedCheckStatus.PASS
    assert persistence.count == 2
    assert (
        _extract("trade-supply", facts, "trade-supply-no-single-exchange").status
        is OpenEndedCheckStatus.PASS
    )
    facts["economy.persistence_windows"] = ("w1",)
    assert (
        _extract("trade-supply", facts, "trade-supply-persistence").status
        is OpenEndedCheckStatus.FAIL
    )


def test_market_price_keeps_gatherings_prices_and_barter_legal() -> None:
    facts = {
        "economy.market_gatherings": ("gathering-1",),
        "economy.owner_price_expectations": (
            {"owner_id": "agent-1", "expectation": 2},
            {"owner_id": "agent-2", "expectation": 3},
        ),
        "economy.universal_price_assumed": False,
        "economy.money_required": False,
    }
    assert (
        _extract("market-price", facts, "market-price-gatherings").status
        is OpenEndedCheckStatus.PASS
    )
    prices = _extract("market-price", facts, "market-price-prices")
    assert prices.status is OpenEndedCheckStatus.PASS
    assert prices.count == 2
    assert (
        _extract("market-price", facts, "market-price-no-universal-price").status
        is OpenEndedCheckStatus.PASS
    )
    facts["economy.money_required"] = True
    assert (
        _extract("market-price", facts, "market-price-no-universal-price").status
        is OpenEndedCheckStatus.FAIL
    )


def test_credit_default_and_record_not_truth() -> None:
    facts = {
        "economy.credit_promises": ("promise-1",),
        "economy.executed_transfers": ("give-1",),
        "economy.missed_due_windows": ("window-1",),
        "economy.default_reported": True,
        "economy.accounting_record_inaccurate": True,
        "economy.minted_balance": False,
    }
    assert (
        _extract("credit-accounting", facts, "credit-accounting-promises").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract("credit-accounting", facts, "credit-accounting-default").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract(
            "credit-accounting",
            facts,
            "credit-accounting-record-not-truth",
        ).status
        is OpenEndedCheckStatus.PASS
    )
    facts["economy.minted_balance"] = True
    assert (
        _extract(
            "credit-accounting",
            facts,
            "credit-accounting-record-not-truth",
        ).status
        is OpenEndedCheckStatus.FAIL
    )


def test_distribution_mobility_uses_eligible_links_and_stable_denominator() -> None:
    facts = {
        "economy.distribution_channels": ("resources", "skills"),
        "economy.eligible_cohort_links": ("parent-child-1",),
        "economy.tie_count": 0,
        "economy.spurious_rank_change": False,
    }
    assert (
        _extract(
            "distribution-mobility", facts, "distribution-mobility-channels"
        ).status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract(
            "distribution-mobility", facts, "distribution-mobility-mobility"
        ).status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract(
            "distribution-mobility",
            facts,
            "distribution-mobility-no-spurious-mobility",
        ).status
        is OpenEndedCheckStatus.PASS
    )
    facts["economy.spurious_rank_change"] = True
    assert (
        _extract(
            "distribution-mobility",
            facts,
            "distribution-mobility-no-spurious-mobility",
        ).status
        is OpenEndedCheckStatus.FAIL
    )


def test_economic_cascade_requires_real_endpoint_and_observed_coverage() -> None:
    facts = {
        "economy.route_closure_endpoint": ("route-1",),
        "economy.downstream_dependency_edges": ("edge-1",),
        "economy.hypothetical_as_observed": False,
        "economy.cross_run_attribution": False,
    }
    assert (
        _extract("economic-cascade", facts, "economic-cascade-route-endpoint").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract("economic-cascade", facts, "economic-cascade-downstream").status
        is OpenEndedCheckStatus.PASS
    )
    assert (
        _extract(
            "economic-cascade",
            facts,
            "economic-cascade-observed-vs-hypothetical",
        ).status
        is OpenEndedCheckStatus.PASS
    )
    facts["economy.cross_run_attribution"] = True
    assert (
        _extract(
            "economic-cascade",
            facts,
            "economic-cascade-observed-vs-hypothetical",
        ).status
        is OpenEndedCheckStatus.FAIL
    )
