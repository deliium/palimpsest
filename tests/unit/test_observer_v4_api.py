"""V4 representation HTTP contract, authorization and paging."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import cast

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from api.app import DatabaseResourcesLike, DisposableEngine, create_app
from api.observer_service import ObserverReadService
from api.observer_v4_service import ObserverV4ReadService
from api.simulation_manager import SimulationManager
from infrastructure.logging import reset_logging_for_tests
from infrastructure.settings import Settings, load_settings
from observer.v4_representations import ObserverV4Family
from simulation.memory_run_control import InMemoryRunControlRepository
from simulation.observer_evidence_anchor import (
    ObserverEvidenceAnchor,
    write_observer_evidence_anchor,
)
from tests.unit.test_observer_replay import RUN_ID, observer_replay_service

pytestmark = pytest.mark.unit

_INSPECT = "inspect-" + "a" * 40
_DEBUG = "debug-" + "b" * 40


class FakeEngine:
    async def dispose(self) -> None:
        return None


class FakeResources:
    def __init__(self) -> None:
        self.engine: DisposableEngine = FakeEngine()


def _database_factory(_settings: Settings) -> DatabaseResourcesLike:
    return cast(DatabaseResourcesLike, FakeResources())


@pytest.fixture(autouse=True)
def isolate_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in list(os.environ):
        if key.startswith("PALIMPSEST_"):
            monkeypatch.delenv(key, raising=False)


@pytest.fixture
def logging_sandbox() -> Iterator[None]:
    import logging

    root = logging.getLogger()
    original_handlers = list(root.handlers)
    original_level = root.level
    try:
        yield
    finally:
        reset_logging_for_tests(original_handlers, original_level)


def _settings(**overrides: object) -> Settings:
    return load_settings(env_file=False, **overrides)


@asynccontextmanager
async def _client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            yield client


def _macro_snapshot() -> SimpleNamespace:
    windows = (
        SimpleNamespace(
            window_index=1,
            tick_start=0,
            tick_end=0,
            candidate_ids=("msoc-1", "msoc-2"),
            overlap_person_count=2,
            known_person_count=4,
        ),
        SimpleNamespace(
            window_index=2,
            tick_start=0,
            tick_end=0,
            candidate_ids=("msoc-2",),
            overlap_person_count=1,
            known_person_count=4,
        ),
    )
    return SimpleNamespace(
        run_id=RUN_ID,
        generated_tick=1,
        publication_id="macro-pub-1",
        input_revision="a" * 64,
        windows=windows,
        coverage=SimpleNamespace(observed=4, expected=4, ratio=1.0),
    )


class CountingReader:
    def __init__(self, snapshot: SimpleNamespace) -> None:
        self.snapshot = snapshot
        self.calls = 0

    def read_snapshot(
        self, run_id: str, publication_id: str | None = None
    ) -> object:
        self.calls += 1
        if (
            publication_id is not None
            and publication_id != self.snapshot.publication_id
        ):
            raise ValueError("macro_society_publication_missing")
        return self.snapshot


def _app(
    settings: Settings,
    *,
    readers: dict[ObserverV4Family, object] | None = None,
    anchor_roots: dict[ObserverV4Family, object] | None = None,
) -> FastAPI:
    app = create_app(
        settings=settings,
        database_factory=_database_factory,
        simulation_manager=SimulationManager(
            settings=settings,
            run_control=InMemoryRunControlRepository(),
        ),
        attach_default_manager=False,
    )
    replay_service, _events = observer_replay_service()
    observer = ObserverReadService(replay_service)
    app.state.observer_service = observer
    resolved_readers: dict[ObserverV4Family, object | None] = {
        family: None for family in ObserverV4Family
    }
    resolved_readers.update(readers or {})
    app.state.observer_v4_service = ObserverV4ReadService(
        observer,
        readers=resolved_readers,
        anchor_roots=anchor_roots or {},  # type: ignore[arg-type]
        max_page_size=settings.api_max_page_size,
    )
    return app


def _url(channel: str, family: str) -> str:
    return f"/v1/simulations/{RUN_ID}/observer/representations/{channel}/{family}"


@pytest.mark.asyncio
async def test_objective_page_is_strict_and_no_store() -> None:
    app = _app(_settings())
    async with _client(app) as client:
        response = await client.get(_url("OBJECTIVE", "infrastructure"))
    assert response.status_code == 200
    body = response.json()
    assert body["family"] == "infrastructure"
    assert body["channel"] == "OBJECTIVE"
    assert body["resolved_cursor"] == {"tick": 1, "through_sequence": None}
    assert body["coverage"]["status"] == "disabled"
    assert body["coverage"]["reason"] == "feature_disabled"
    assert body["revision"] is None
    assert body["rows"] == []
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.asyncio
async def test_disease_requires_debug_and_never_falls_back_to_inspection() -> None:
    settings = _settings(
        api_inspection_credential=SecretStr(_INSPECT),
        api_debug_enabled=True,
        api_debug_credential=SecretStr(_DEBUG),
    )
    app = _app(settings)
    async with _client(app) as client:
        denied = await client.get(
            _url("OBJECTIVE", "disease-researcher-state"),
            headers={"x-palimpsest-token": _INSPECT},
        )
        allowed = await client.get(
            _url("OBJECTIVE", "disease-researcher-state"),
            headers={"x-palimpsest-token": _DEBUG},
        )
    assert denied.status_code == 401
    assert denied.json()["code"] == "invalid_credential"
    assert allowed.status_code == 200
    assert allowed.json()["coverage"]["status"] == "disabled"
    assert allowed.json()["coverage"]["reason"] == "feature_disabled"


@pytest.mark.asyncio
async def test_debug_disabled_fails_closed_before_source_reads() -> None:
    reader = CountingReader(_macro_snapshot())
    app = _app(
        _settings(api_debug_enabled=False),
        readers={ObserverV4Family.MACRO_SOCIETY_ANALYTICS: reader},
    )
    async with _client(app) as client:
        response = await client.get(
            _url("ANALYTICAL", "macro-society-analytics")
        )
    assert response.status_code == 403
    assert response.json()["code"] == "debug_disabled"
    assert reader.calls == 0


@pytest.mark.asyncio
async def test_agent_visible_capability_does_not_grant_v4_reads() -> None:
    settings = _settings(
        api_auth_required=True,
        api_control_credential=SecretStr("control-" + "d" * 40),
        api_inspection_credential=SecretStr(_INSPECT),
        api_agent_visible_credential=SecretStr("agent-" + "c" * 40),
        api_debug_enabled=True,
        api_debug_credential=SecretStr(_DEBUG),
    )
    app = _app(settings)
    async with _client(app) as client:
        response = await client.get(
            _url("ANALYTICAL", "organizations"),
            headers={"x-palimpsest-token": "agent-" + "c" * 40},
        )
    assert response.status_code == 401
    assert response.json()["code"] == "invalid_credential"


@pytest.mark.asyncio
async def test_unknown_pair_and_malformed_queries_are_closed() -> None:
    app = _app(_settings())
    async with _client(app) as client:
        unknown = await client.get(_url("OBJECTIVE", "bogus"))
        repeated = await client.get(
            _url("OBJECTIVE", "infrastructure"),
            params=[("tick", "1"), ("tick", "1")],
        )
        unexpected = await client.get(
            _url("OBJECTIVE", "infrastructure"), params={"owner": "x"}
        )
        bad_revision = await client.get(
            _url("OBJECTIVE", "infrastructure"),
            params={"revision": "a" * 64},
        )
        bad_key = await client.get(
            _url("OBJECTIVE", "infrastructure"),
            params={"revision": "a" * 64, "after_key": "x"},
        )
        too_large = await client.get(
            _url("OBJECTIVE", "infrastructure"), params={"limit": "101"}
        )
    assert unknown.status_code == 404
    assert unknown.json()["code"] == "observer_v4_representation_unknown"
    for response in (repeated, unexpected, bad_revision, bad_key, too_large):
        assert response.status_code == 400
        assert response.json()["code"] == "invalid_observer_v4_query"


@pytest.mark.asyncio
async def test_retained_page_pins_publication_and_continuation() -> None:
    snapshot = _macro_snapshot()
    settings = _settings(api_debug_enabled=True, api_debug_credential=SecretStr(_DEBUG))
    app = _app(
        settings,
        readers={ObserverV4Family.MACRO_SOCIETY_ANALYTICS: CountingReader(snapshot)},
    )
    headers = {"x-palimpsest-token": _DEBUG}
    async with _client(app) as client:
        first = await client.get(
            _url("ANALYTICAL", "macro-society-analytics"),
            params={"tick": "1", "limit": "1"},
            headers=headers,
        )
        assert first.status_code == 200
        body = first.json()
        assert body["publication_id"] == "macro-pub-1"
        assert body["coverage"]["basis"] == "retained_publication"
        assert body["next_after_key"] == "0000000001", body
        second = await client.get(
            _url("ANALYTICAL", "macro-society-analytics"),
            params={
                "tick": "1",
                "limit": "1",
                "revision": body["revision"],
                "after_key": body["next_after_key"],
                "publication_id": "macro-pub-1",
            },
            headers=headers,
        )
    assert second.status_code == 200
    assert [row["window_index"] for row in second.json()["rows"]] == [2]
    assert second.json()["next_after_key"] is None


@pytest.mark.asyncio
async def test_retained_boundary_mismatch_is_outside_coverage() -> None:
    app = _app(
        _settings(api_debug_enabled=True, api_debug_credential=SecretStr(_DEBUG)),
        readers={
            ObserverV4Family.MACRO_SOCIETY_ANALYTICS: CountingReader(
                _macro_snapshot()
            )
        },
    )
    async with _client(app) as client:
        response = await client.get(
            _url("ANALYTICAL", "macro-society-analytics"),
            params={"tick": "0"},
            headers={"x-palimpsest-token": _DEBUG},
        )
    assert response.status_code == 200
    coverage = response.json()["coverage"]
    assert coverage["status"] == "outside_coverage"
    assert coverage["reason"] == "boundary_not_retained"
    assert response.json()["rows"] == []


@pytest.mark.asyncio
async def test_trade_window_selector_requires_trade_and_tick() -> None:
    app = _app(
        _settings(api_debug_enabled=True, api_debug_credential=SecretStr(_DEBUG))
    )
    async with _client(app) as client:
        objective = await client.get(
            _url("OBJECTIVE", "infrastructure"),
            params={"tick": "64", "window_index": "0"},
        )
        missing_tick = await client.get(
            _url("ANALYTICAL", "trade"),
            params={"window_index": "0"},
            headers={"x-palimpsest-token": _DEBUG},
        )
    assert objective.status_code == 400
    assert objective.json()["code"] == "invalid_observer_v4_query"
    assert missing_tick.status_code == 400
    assert missing_tick.json()["code"] == "invalid_observer_v4_query"


@pytest.mark.asyncio
async def test_revision_mismatch_is_conflict() -> None:
    app = _app(_settings())
    async with _client(app) as client:
        response = await client.get(
            _url("OBJECTIVE", "infrastructure"),
            params={"tick": "1", "revision": "b" * 64},
        )
    assert response.status_code == 409
    assert response.json()["code"] == "observer_v4_revision_mismatch"


@pytest.mark.asyncio
async def test_trade_without_anchor_is_unprovable(tmp_path: object) -> None:
    from pathlib import Path

    root = Path(cast(Path, tmp_path))
    snapshot = SimpleNamespace(
        run_id=RUN_ID,
        digest="c" * 64,
        publication_id="trade-pub-1",
        summary=SimpleNamespace(coverage="complete"),
        corridors=(),
    )
    app = _app(
        _settings(api_debug_enabled=True, api_debug_credential=SecretStr(_DEBUG)),
        readers={ObserverV4Family.TRADE: CountingReader(snapshot)},
        anchor_roots={ObserverV4Family.TRADE: root},
    )
    async with _client(app) as client:
        missing = await client.get(
            _url("ANALYTICAL", "trade"),
            params={"tick": "1"},
            headers={"x-palimpsest-token": _DEBUG},
        )
        write_observer_evidence_anchor(
            root,
            ObserverEvidenceAnchor(
                run_id=RUN_ID,
                publication_id="trade-pub-1",
                publication_digest="c" * 64,
                boundary_tick=1,
                predecessor_commit_hash=None,
            ),
        )
        present = await client.get(
            _url("ANALYTICAL", "trade"),
            params={"tick": "1"},
            headers={"x-palimpsest-token": _DEBUG},
        )
    assert missing.status_code == 200
    assert missing.json()["coverage"]["reason"] == "unprovable_as_of"
    assert present.status_code == 200
    assert present.json()["publication_id"] == "trade-pub-1"
    assert present.json()["rows"] == []


@pytest.mark.asyncio
async def test_missing_reader_is_disabled_after_authorization() -> None:
    app = _app(
        _settings(api_debug_enabled=True, api_debug_credential=SecretStr(_DEBUG))
    )
    async with _client(app) as client:
        response = await client.get(
            _url("ANALYTICAL", "organizations"),
            headers={"x-palimpsest-token": _DEBUG},
        )
    assert response.status_code == 200
    coverage = response.json()["coverage"]
    assert coverage["status"] == "disabled"
    assert coverage["reason"] == "source_unconfigured"
    assert coverage["basis"] is None
