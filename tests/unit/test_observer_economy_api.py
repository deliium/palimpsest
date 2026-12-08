"""V4-59 authorized economy read contract and bounded paging."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TypedDict, Unpack

import pytest

from api.errors import ApiError
from api.observer_economy_cursor import ObserverEconomyCursorCodec
from api.observer_economy_service import (
    ObserverEconomyQuery,
    ObserverEconomyReadService,
)
from simulation.models import RunId
from simulation.observer_economy_evidence import (
    ObserverEconomyCoverage,
    ObserverEconomyEvidence,
    ObserverEconomyFamily,
    ObserverEconomyLane,
    ObserverEconomyRead,
    ObserverEconomyReason,
    ObserverEconomyResourceMovementRow,
    ObserverEconomySelector,
    ObserverEconomyTradeRow,
    ObserverEconomyWindow,
    mint_economy_row_id,
    product_selector_key,
)
from simulation.run_control import RunLifecycleState

pytestmark = pytest.mark.unit

RUN = "run-v459-api"
PREDECESSOR = "a" * 64
KEY = b"k" * 32


def _evidence(boundary: int = 32) -> ObserverEconomyEvidence:
    trade_rows = tuple(
        ObserverEconomyTradeRow(
            row_id=mint_economy_row_id(
                ObserverEconomyFamily.TRADE, f"a|b|corr-{index}", 0
            ),
            window_index=0,
            coverage=ObserverEconomyCoverage.COMPLETE,
            from_location_id="loc-a",
            to_location_id="loc-b",
            corridor_id=f"corr-{index}",
            transfer_count=1,
            flow_counts=(("food", 1),),
        )
        for index in range(3)
    )
    product = product_selector_key("food", "bread")
    movement = ObserverEconomyResourceMovementRow(
        row_id=mint_economy_row_id(
            ObserverEconomyFamily.RESOURCE_FLOWS, f"loc-a|loc-b|{product}", 0
        ),
        window_index=0,
        coverage=ObserverEconomyCoverage.COMPLETE,
        selector_keys=(product,),
        origin_location_id="loc-a",
        destination_location_id="loc-b",
        observed_item_count=2,
    )
    lanes = (
        ObserverEconomyLane(
            family=ObserverEconomyFamily.TRADE,
            coverage=ObserverEconomyCoverage.COMPLETE,
            reason=ObserverEconomyReason.NONE,
            rows=trade_rows,
        ),
        ObserverEconomyLane(
            family=ObserverEconomyFamily.RESOURCE_FLOWS,
            coverage=ObserverEconomyCoverage.COMPLETE,
            reason=ObserverEconomyReason.NONE,
            rows=(movement,),
        ),
        ObserverEconomyLane(family=ObserverEconomyFamily.SUPPLY_DEPENDENCIES),
        ObserverEconomyLane(family=ObserverEconomyFamily.PRODUCTION_CHAINS),
        ObserverEconomyLane(family=ObserverEconomyFamily.MARKET_LOCATIONS),
        ObserverEconomyLane(family=ObserverEconomyFamily.CREDIT_DEBT),
        ObserverEconomyLane(family=ObserverEconomyFamily.INEQUALITY),
    )
    window = ObserverEconomyWindow(
        window_index=0,
        start_tick=0,
        end_tick=min(32, boundary),
        terminal_partial=boundary < 32,
        lanes=lanes,
        selectors=(ObserverEconomySelector(key=product, label="bread"),),
    )
    return ObserverEconomyEvidence(
        run_id=RUN,
        boundary_tick=boundary,
        predecessor_commit_hash=PREDECESSOR,
        windows=(window,),
    )


class _Reader:
    def __init__(self, evidence: ObserverEconomyEvidence | None) -> None:
        self._read = evidence

    def read(self, run_id: str) -> ObserverEconomyRead | None:
        if self._read is None:
            return None
        return ObserverEconomyRead(
            evidence=self._read, revision=self._read.digest()
        )


class _RunControl:
    def __init__(
        self,
        *,
        state: RunLifecycleState = RunLifecycleState.COMPLETED,
        lease: object | None = None,
        ticks: int = 32,
    ) -> None:
        self._record = SimpleNamespace(
            lifecycle_state=state, lease=lease, ticks_committed=ticks
        )

    async def get(self, run_id: RunId) -> SimpleNamespace:
        return self._record


class _Replay:
    def __init__(self, *, next_tick: int = 32, last_hash: str = PREDECESSOR):
        self._head = SimpleNamespace(
            next_tick=SimpleNamespace(value=next_tick),
            last_commit_hash=SimpleNamespace(value=last_hash),
        )

    async def head(self, run_id: RunId) -> SimpleNamespace:
        return self._head


def _service(
    evidence: ObserverEconomyEvidence | None = None,
    *,
    run_control: object | None = None,
    replay: object | None = None,
) -> ObserverEconomyReadService:
    return ObserverEconomyReadService(
        reader=_Reader(evidence if evidence is not None else _evidence()),
        replay=replay or _Replay(),  # type: ignore[arg-type]
        run_control=run_control or _RunControl(),  # type: ignore[arg-type]
        cursor=ObserverEconomyCursorCodec(KEY),
    )


class _QueryOverrides(TypedDict, total=False):
    family: str
    tick: int
    publication_cutoff: int
    window_index: int
    selector: str | None
    cursor: str | None
    revision: str | None
    limit: int


def _query(**overrides: Unpack[_QueryOverrides]) -> ObserverEconomyQuery:
    payload: _QueryOverrides = {
        "family": "trade",
        "tick": 32,
        "publication_cutoff": 32,
        "window_index": 0,
    }
    payload.update(overrides)
    return ObserverEconomyQuery(**payload)


@pytest.mark.asyncio
async def test_read_returns_ordered_rows_and_catalog() -> None:
    service = _service()
    envelope = await service.read(RUN, _query())
    assert envelope.coverage == "complete"
    assert len(envelope.rows) == 3
    row_ids = [str(row["row_id"]) for row in envelope.rows]
    assert row_ids == sorted(row_ids)
    catalog = await service.read(RUN, _query(family="catalog"))
    assert catalog.selectors[0].label == "bread"


@pytest.mark.asyncio
async def test_unelapsed_window_and_cutoff_are_outside_coverage() -> None:
    service = _service()
    unelapsed = await service.read(RUN, _query(tick=31))
    assert unelapsed.coverage == "outside_coverage"
    assert unelapsed.rows == [] and unelapsed.revision is None
    early = await service.read(RUN, _query(publication_cutoff=31))
    assert early.coverage == "outside_coverage"


@pytest.mark.asyncio
async def test_proof_and_revision_fail_closed() -> None:
    with pytest.raises(ApiError) as leased:
        await _service(run_control=_RunControl(lease=object())).read(RUN, _query())
    assert leased.value.code == "observer_economy_proof_mismatch"
    with pytest.raises(ApiError) as running:
        await _service(
            run_control=_RunControl(state=RunLifecycleState.RUNNING)
        ).read(RUN, _query())
    assert running.value.code == "observer_economy_proof_mismatch"
    with pytest.raises(ApiError) as revision:
        await _service().read(RUN, _query(revision="b" * 64))
    assert revision.value.code == "observer_economy_revision_mismatch"


@pytest.mark.asyncio
async def test_selector_filter_and_missing_lane_are_distinct() -> None:
    service = _service()
    product = product_selector_key("food", "bread")
    filtered = await service.read(
        RUN, _query(family="resource-flows", selector=product)
    )
    assert len(filtered.rows) == 1
    assert filtered.rows[0]["selector_keys"] == [product]
    absent = await service.read(
        RUN,
        _query(
            family="resource-flows",
            selector=product_selector_key("food", "absent"),
        ),
    )
    assert absent.coverage == "selector_unavailable"
    missing = await service.read(RUN, _query(family="credit-debt"))
    assert missing.coverage == "missing"
    assert missing.revision is not None


@pytest.mark.asyncio
async def test_paging_binds_scope_and_revision() -> None:
    service = _service()
    first = await service.read(RUN, _query(limit=2))
    assert len(first.rows) == 2 and first.next_cursor is not None
    second = await service.read(
        RUN,
        _query(limit=2, cursor=first.next_cursor, revision=first.revision),
    )
    assert len(second.rows) == 1
    assert second.rows[0]["row_id"] not in {
        row["row_id"] for row in first.rows
    }
    with pytest.raises(ApiError) as tampered:
        await service.read(
            RUN,
            _query(limit=1, cursor=first.next_cursor, revision=first.revision),
        )
    assert tampered.value.code == "observer_economy_cursor_scope"


@pytest.mark.asyncio
async def test_missing_publication_is_not_captured() -> None:
    service = ObserverEconomyReadService(
        reader=_Reader(None),
        replay=_Replay(),  # type: ignore[arg-type]
        run_control=_RunControl(),  # type: ignore[arg-type]
        cursor=ObserverEconomyCursorCodec(KEY),
    )
    envelope = await service.read(RUN, _query())
    assert envelope.coverage == "not_captured"
    assert envelope.revision is None


@pytest.mark.asyncio
async def test_route_requires_debug_and_sets_no_store(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx
    from fastapi import FastAPI
    from pydantic import SecretStr

    from api.errors import api_error_handler
    from api.observer_admission import ObserverAdmission
    from api.observer_economy_schemas import ObserverEconomyEnvelopeOut
    from api.routes.observer_economy import router
    from infrastructure.settings import load_settings

    class _RouteService:
        def __init__(self) -> None:
            self.reads = 0

        async def read(
            self, run_id: str, query: ObserverEconomyQuery
        ) -> ObserverEconomyEnvelopeOut:
            self.reads += 1
            return ObserverEconomyEnvelopeOut(
                run_id=run_id,
                family=query.family,
                authority="analytical",
                coverage="complete",
                reason="none",
                tick=query.tick,
                publication_cutoff=query.publication_cutoff,
                window_index=query.window_index,
                window_start=0,
                window_end=32,
                terminal_partial=False,
                publication_boundary=32,
                revision="a" * 64,
                rows=[{"row_id": "eco-" + "b" * 64}],
            )

    app = FastAPI()
    app.state.settings = load_settings(
        env_file=False,
        api_inspection_credential=SecretStr("inspect-" + "c" * 40),
        api_debug_enabled=True,
        api_debug_credential=SecretStr("debug-" + "d" * 40),
    )
    service = _RouteService()
    app.state.observer_economy_service = service
    app.state.observer_v4_admission = ObserverAdmission(
        max_sessions=4, max_concurrent_reads=2
    )
    app.add_exception_handler(
        ApiError, api_error_handler  # type: ignore[arg-type]
    )
    app.include_router(router)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        denied = await client.get(
            f"/v1/simulations/{RUN}/observer/economy/trade",
            params={"tick": 32, "publication_cutoff": 32, "window_index": 0},
            headers={"x-palimpsest-token": "inspect-" + "c" * 40},
        )
        assert denied.status_code == 401
        assert service.reads == 0
        allowed = await client.get(
            f"/v1/simulations/{RUN}/observer/economy/trade",
            params={"tick": 32, "publication_cutoff": 32, "window_index": 0},
            headers={"x-palimpsest-token": "debug-" + "d" * 40},
        )
    assert allowed.status_code == 200
    assert allowed.headers["cache-control"] == "no-store"
    assert allowed.json()["rows"][0]["row_id"] == "eco-" + "b" * 64
    assert service.reads == 1
