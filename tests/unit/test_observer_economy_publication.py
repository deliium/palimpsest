"""V4-59 completed-run economy publication plumbing and terminal proof."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Protocol

import pytest

import experiments.observer_economy_publication as publication
from experiments.observer_v4_anchor_publication import CompletedRunAnchorError
from simulation.models import RunId

pytestmark = pytest.mark.unit

RUN = "run-v459-pub"


class _Window(Protocol):
    terminal_partial: bool


class _Evidence(Protocol):
    boundary_tick: int
    run_id: str
    windows: tuple[_Window, ...]

    def digest(self) -> str: ...


class _Publisher:
    def __init__(self) -> None:
        self.published: list[_Evidence] = []

    def publish(self, evidence: _Evidence) -> str:
        self.published.append(evidence)
        return evidence.digest()


def _empty(name: str, coverage: str) -> SimpleNamespace:
    return SimpleNamespace(
        **{
            "coverage": coverage,
            "policy_version": f"{name}.v1",
            "corridors": (),
            "edges": (),
            "stages": (),
            "chains": (),
            "venues": (),
            "relationships": (),
            "dimension_rows": (),
        }
    )


class _Replay:
    async def head(self, run_id: RunId) -> SimpleNamespace:
        return SimpleNamespace(next_tick=SimpleNamespace(value=self._boundary))

    async def read_verified_event_prefix(
        self,
        run_id: RunId,
        *,
        head: object,
        max_events: int,
    ) -> tuple[object, ...]:
        self.calls.append((run_id, max_events))
        return ()

    def __init__(self, boundary: int, calls: list[object]) -> None:
        self._boundary = boundary
        self.calls = calls


def _install(
    monkeypatch: pytest.MonkeyPatch, boundary: int = 32
) -> tuple[_Publisher, list[object], _Replay]:
    async def fake_verify(
        result: object, *, run_control: object, replay: object
    ) -> SimpleNamespace:
        return SimpleNamespace(
            run_id=RunId(RUN),
            boundary_tick=boundary,
            final_commit_hash="b" * 64,
        )

    calls: list[object] = []

    monkeypatch.setattr(publication, "verify_completed_run", fake_verify)
    monkeypatch.setattr(
        publication,
        "supply_chain_recipe_specs",
        lambda config: (),
    )
    monkeypatch.setattr(
        publication,
        "trade_network_recipe_item_kinds",
        lambda config: {},
    )
    monkeypatch.setattr(
        publication,
        "build_completed_run_trade_networks_analysis",
        lambda *args, **kwargs: _empty("trade", "complete"),
    )
    monkeypatch.setattr(
        publication,
        "build_completed_run_supply_chain_analysis",
        lambda *args, **kwargs: _empty("supply", "missing"),
    )
    monkeypatch.setattr(
        publication,
        "build_completed_run_market_institutions_analysis",
        lambda *args, **kwargs: _empty("market", "missing"),
    )
    monkeypatch.setattr(
        publication,
        "build_completed_run_credit_relationships_analysis",
        lambda *args, **kwargs: _empty("credit", "missing"),
    )
    monkeypatch.setattr(
        publication,
        "build_completed_run_economic_inequality_analysis",
        lambda *args, **kwargs: _empty("inequality", "missing"),
    )
    monkeypatch.setattr(
        publication,
        "build_observer_economy_flows",
        lambda *args, **kwargs: SimpleNamespace(
            movements=(),
            activities=(),
            selectors=(),
            coverage="missing",
        ),
    )
    return _Publisher(), calls, _Replay(boundary, calls)


@pytest.mark.asyncio
async def test_publication_verifies_prefix_and_publishes_one_document(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    publisher, calls, replay = _install(monkeypatch)
    result = SimpleNamespace(runner_config=None)
    receipt = await publication.publish_completed_run_observer_economy(
        result,
        run_control=object(),  # type: ignore[arg-type]
        replay=replay,  # type: ignore[arg-type]
        publisher=publisher,
    )
    assert receipt.boundary_tick == 32
    assert receipt.revision == publisher.published[0].digest()
    assert len(publisher.published) == 1
    evidence = publisher.published[0]
    assert evidence.boundary_tick == 32
    assert evidence.run_id == RUN
    assert len(evidence.windows) == 1
    assert evidence.windows[0].terminal_partial is False
    assert calls == [(RunId(RUN), 100_000)]


@pytest.mark.asyncio
async def test_publication_does_not_publish_when_terminal_proof_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    publisher, _, replay = _install(monkeypatch)

    async def fake_verify(
        result: object, *, run_control: object, replay: object
    ) -> SimpleNamespace:
        raise CompletedRunAnchorError("observer_anchor_run_not_completed")

    monkeypatch.setattr(publication, "verify_completed_run", fake_verify)
    with pytest.raises(CompletedRunAnchorError):
        await publication.publish_completed_run_observer_economy(
            SimpleNamespace(runner_config=None),
            run_control=object(),  # type: ignore[arg-type]
            replay=replay,  # type: ignore[arg-type]
            publisher=publisher,
        )
    assert publisher.published == []
