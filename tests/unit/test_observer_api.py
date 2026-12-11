"""Read-only observer HTTP routes."""

from __future__ import annotations

import logging
import os
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import cast

import httpx
import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute

from agents.models import AgentId
from api.app import DatabaseResourcesLike, DisposableEngine, create_app
from api.observer_service import ObserverReadService
from api.simulation_manager import SimulationManager
from experiments.reference_scenario import LOC_CAMP, LOC_SPRING, _build_locations
from infrastructure.logging import reset_logging_for_tests
from infrastructure.settings import Settings, load_settings
from simulation.bootstrap import AgentRegistration
from simulation.clock import Tick
from simulation.journal import (
    compute_commit_hash,
    hash_snapshot,
    hash_tick_events,
    hash_tick_payload,
)
from simulation.memory_run_control import InMemoryRunControlRepository
from simulation.models import DERIVATION_VERSION, RunId, SimulationRunConfig
from simulation.persistence import (
    EVENT_SCHEMA_VERSION,
    PERSISTENCE_CODEC_VERSION,
    PROJECTOR_VERSION,
    PayloadHash,
    SnapshotId,
    TickAppendRequest,
    TickCommit,
    WorldSnapshot,
)
from simulation.replay import ReplayService
from tests.simulation_helpers import alive_body, weather_for_locations
from tests.unit.test_observer_replay import (
    BODY_ID,
    RUN_ID,
    WORLD_ID,
    FakeJournal,
    FakeRuns,
    FakeSnapshots,
    _manifest,
    observer_replay_service,
)
from world.effects import ActionCause, DeathCause, SystemCause, SystemEffectFamily
from world.events import (
    Attacked,
    Died,
    Helped,
    Waited,
    build_occurrence_context,
    make_physical_replayable_event,
)
from world.identifiers import EntityId, EventId, RequestId, WorldId, WorldRevision

pytestmark = pytest.mark.unit

_PRIVATE = {
    "relationship",
    "memory",
    "belief",
    "goal",
    "emotion",
    "utterance",
    "private_recipient",
    "seed",
}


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
    root = logging.getLogger()
    original_handlers = list(root.handlers)
    original_level = root.level
    try:
        yield
    finally:
        reset_logging_for_tests(original_handlers, original_level)


def _settings(**overrides: object) -> Settings:
    return load_settings(env_file=False, **overrides)


def _keys(payload: object) -> set[str]:
    found: set[str] = set()
    if isinstance(payload, dict):
        found.update(payload)
        for value in payload.values():
            found.update(_keys(value))
    elif isinstance(payload, list):
        for item in payload:
            found.update(_keys(item))
    return found


@asynccontextmanager
async def _client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            yield client


def _app() -> FastAPI:
    settings = _settings()
    app = create_app(
        settings=settings,
        database_factory=_database_factory,
        simulation_manager=SimulationManager(
            settings=settings,
            run_control=InMemoryRunControlRepository(),
        ),
        attach_default_manager=False,
    )
    service, _events = observer_replay_service()
    app.state.observer_service = ObserverReadService(service)
    return app


def test_observer_routes_are_get_only() -> None:
    from pathlib import Path

    from api.routes.observer import router

    methods = {
        method
        for route in router.routes
        if isinstance(route, APIRoute) and route.methods is not None
        for method in route.methods
    }
    assert methods == {"GET"}
    source = Path("src/api/routes/observer.py").read_text(encoding="utf-8")
    assert "WorldEngine" not in source


@pytest.mark.asyncio
async def test_observer_ticks_rejects_range_above_api_max_page_size() -> None:
    settings = _settings(api_max_page_size=10, observer_catchup_page_size=10)
    app = create_app(
        settings=settings,
        database_factory=_database_factory,
        simulation_manager=SimulationManager(
            settings=settings,
            run_control=InMemoryRunControlRepository(),
        ),
        attach_default_manager=False,
    )
    service, _events = observer_replay_service()
    app.state.observer_service = ObserverReadService(service)
    async with _client(app) as client:
        oversized = await client.get(
            f"/v1/simulations/{RUN_ID}/observer/ticks",
            params={"from_tick": 0, "to_tick": 10},
        )
        ok = await client.get(
            f"/v1/simulations/{RUN_ID}/observer/ticks",
            params={"from_tick": 0, "to_tick": 9},
        )
    assert oversized.status_code == 400
    assert oversized.json()["code"] == "tick_range_exceeds_maximum"
    assert ok.status_code == 200


OTHER_ID = "body-other"
OTHER_AGENT = "agent-other"


def _two_body_snapshot() -> WorldSnapshot:
    locations = _build_locations()
    draft = WorldSnapshot(
        snapshot_id=SnapshotId("snap-agent-focus"),
        run_id=RunId(RUN_ID),
        world_id=WorldId(WORLD_ID),
        seed=7,
        config=SimulationRunConfig(seed=7),
        registrations=(
            AgentRegistration(AgentId("agent-mira"), EntityId(BODY_ID)),
            AgentRegistration(AgentId(OTHER_AGENT), EntityId(OTHER_ID)),
        ),
        locations=locations,
        bodies=(
            alive_body(BODY_ID, location_id=LOC_CAMP),
            alive_body(OTHER_ID, location_id=LOC_CAMP),
        ),
        items=(),
        resources=(),
        weather=weather_for_locations(locations),
        next_tick=Tick(0),
        revision=WorldRevision(0),
        event_schema_version=EVENT_SCHEMA_VERSION,
        projector_version=PROJECTOR_VERSION,
        persistence_codec_version=PERSISTENCE_CODEC_VERSION,
        derivation_version=DERIVATION_VERSION,
        integrity_hash=PayloadHash("a" * 64),
        predecessor_commit_hash=None,
    )
    return WorldSnapshot(
        snapshot_id=draft.snapshot_id,
        run_id=draft.run_id,
        world_id=draft.world_id,
        seed=draft.seed,
        config=draft.config,
        registrations=draft.registrations,
        locations=draft.locations,
        bodies=draft.bodies,
        items=draft.items,
        resources=draft.resources,
        weather=draft.weather,
        next_tick=draft.next_tick,
        revision=draft.revision,
        event_schema_version=draft.event_schema_version,
        projector_version=draft.projector_version,
        persistence_codec_version=draft.persistence_codec_version,
        derivation_version=draft.derivation_version,
        integrity_hash=hash_snapshot(draft),
        predecessor_commit_hash=draft.predecessor_commit_hash,
    )


def _agent_focus_replay_service() -> ReplayService:
    """Alice attacks, is helped, then dies; unrelated other wait must not match."""
    attack = make_physical_replayable_event(
        event_id=EventId("evt-attack"),
        run_id=RUN_ID,
        world_id=WorldId(WORLD_ID),
        tick=0,
        sequence=0,
        cause=ActionCause(RequestId("req-attack"), EntityId(BODY_ID)),
        resulting_revision=WorldRevision(1),
        details=Attacked(
            EntityId(OTHER_ID),
            hit=True,
            damage=4,
            resulting_target_health=96.0,
        ),
        occurrence=build_occurrence_context(
            Attacked(
                EntityId(OTHER_ID),
                hit=True,
                damage=4,
                resulting_target_health=96.0,
            ),
            origin_location_id=EntityId(LOC_CAMP),
        ),
    )
    helped = make_physical_replayable_event(
        event_id=EventId("evt-help"),
        run_id=RUN_ID,
        world_id=WorldId(WORLD_ID),
        tick=0,
        sequence=1,
        cause=ActionCause(RequestId("req-help"), EntityId(OTHER_ID)),
        resulting_revision=WorldRevision(1),
        details=Helped(
            EntityId(BODY_ID),
            health_delta=2.0,
            resulting_target_health=100.0,
            helper_fatigue_delta=1.0,
            resulting_helper_fatigue=1.0,
        ),
        occurrence=build_occurrence_context(
            Helped(
                EntityId(BODY_ID),
                health_delta=2.0,
                resulting_target_health=100.0,
                helper_fatigue_delta=1.0,
                resulting_helper_fatigue=1.0,
            ),
            origin_location_id=EntityId(LOC_CAMP),
        ),
    )
    died = make_physical_replayable_event(
        event_id=EventId("evt-died-alice"),
        run_id=RUN_ID,
        world_id=WorldId(WORLD_ID),
        tick=0,
        sequence=2,
        cause=SystemCause(
            RequestId("sys-died"),
            SystemEffectFamily.COMBINED_NEEDS,
            EntityId(BODY_ID),
            0,
        ),
        resulting_revision=WorldRevision(1),
        details=Died(EntityId(BODY_ID), DeathCause.COMBINED_NEEDS),
        occurrence=build_occurrence_context(
            Died(EntityId(BODY_ID), DeathCause.COMBINED_NEEDS),
            origin_location_id=EntityId(LOC_SPRING),
        ),
    )
    other_wait = make_physical_replayable_event(
        event_id=EventId("evt-other-wait"),
        run_id=RUN_ID,
        world_id=WorldId(WORLD_ID),
        tick=0,
        sequence=3,
        cause=ActionCause(RequestId("req-other-wait"), EntityId(OTHER_ID)),
        resulting_revision=WorldRevision(1),
        details=Waited(),
        occurrence=build_occurrence_context(
            Waited(), origin_location_id=EntityId(LOC_CAMP)
        ),
    )
    events = (attack, helped, died, other_wait)
    request = TickAppendRequest(
        run_id=RunId(RUN_ID),
        tick=Tick(0),
        expected_base_revision=WorldRevision(0),
        expected_predecessor_commit_hash=None,
        idempotency_key="idem-agent-focus",
        events=events,
    )
    payload = hash_tick_payload(request.events)
    event_hashes = hash_tick_events(request.events)
    commit_hash = compute_commit_hash(
        predecessor_commit_hash=None,
        run_id=request.run_id,
        tick=request.tick,
        base_revision=request.expected_base_revision,
        resulting_revision=WorldRevision(1),
        event_hashes=event_hashes,
        payload_hash=payload,
    )
    commit = TickCommit(
        run_id=request.run_id,
        tick=request.tick,
        resulting_tick=Tick(1),
        base_revision=request.expected_base_revision,
        resulting_revision=WorldRevision(1),
        predecessor_commit_hash=None,
        commit_hash=commit_hash,
        idempotency_key=request.idempotency_key,
        event_count=len(request.events),
        payload_hash=payload,
        snapshot_id=None,
    )
    return ReplayService(
        FakeRuns(_manifest()),
        FakeJournal(commit, events),
        FakeSnapshots(_two_body_snapshot()),
    )


@pytest.mark.asyncio
async def test_observer_events_filter_and_catch_up(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = _app()
    with caplog.at_level(logging.DEBUG):
        async with _client(app) as client:
            moved = await client.get(
                f"/v1/simulations/{RUN_ID}/observer/events",
                params={
                    "event_type": "AGENT_MOVED",
                    "limit": 10,
                },
            )
            by_agent = await client.get(
                f"/v1/simulations/{RUN_ID}/observer/events",
                params={
                    "agent_id": BODY_ID,
                    "limit": 10,
                },
            )
            catch_up = await client.get(
                f"/v1/simulations/{RUN_ID}/observer/events",
                params={
                    "after_tick": 0,
                    "after_sequence": 0,
                    "catch_up": "true",
                    "limit": 10,
                },
            )
    assert moved.status_code == 200
    assert moved.json()["count"] >= 1
    assert all(item["type"] == "AGENT_MOVED" for item in moved.json()["events"])
    assert by_agent.status_code == 200
    assert by_agent.json()["count"] >= 1
    assert catch_up.status_code == 200
    assert "reconnect_catchup" in caplog.text
    assert "events_filtered" in caplog.text


@pytest.mark.asyncio
async def test_observer_events_agent_id_matches_actor_or_target(
    caplog: pytest.LogCaptureFixture,
) -> None:
    settings = _settings()
    app = create_app(
        settings=settings,
        database_factory=_database_factory,
        simulation_manager=SimulationManager(
            settings=settings,
            run_control=InMemoryRunControlRepository(),
        ),
        attach_default_manager=False,
    )
    app.state.observer_service = ObserverReadService(_agent_focus_replay_service())
    with caplog.at_level(logging.DEBUG):
        async with _client(app) as client:
            unfiltered = await client.get(
                f"/v1/simulations/{RUN_ID}/observer/events",
                params={"limit": 20},
            )
            alice = await client.get(
                f"/v1/simulations/{RUN_ID}/observer/events",
                params={"agent_id": BODY_ID, "limit": 20},
            )
    assert unfiltered.status_code == 200
    assert unfiltered.json()["count"] == 4
    assert alice.status_code == 200
    types = {item["type"] for item in alice.json()["events"]}
    assert types == {"AGENT_ATTACKED", "AGENT_HELPED", "AGENT_DIED"}
    assert alice.json()["count"] == 3
    assert all(
        BODY_ID in {item.get("actor_id"), item.get("target_id")}
        for item in alice.json()["events"]
    )
    assert "agent_match_mode=actor_or_target" in caplog.text
    assert "filter_codes=agent_id" in caplog.text


@pytest.mark.asyncio
async def test_observer_reads_and_rejects_bad_cursors(
    logging_sandbox: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    del logging_sandbox
    app = _app()
    with caplog.at_level(logging.INFO):
        async with _client(app) as client:
            manifest = await client.get(f"/v1/simulations/{RUN_ID}/observer/manifest")
            live = await client.get(f"/v1/simulations/{RUN_ID}/observer/state")
            earlier = await client.get(
                f"/v1/simulations/{RUN_ID}/observer/state", params={"tick": 0}
            )
            events = await client.get(
                f"/v1/simulations/{RUN_ID}/observer/events",
                params={"after_tick": 0, "after_sequence": 0},
            )
            ticks = await client.get(
                f"/v1/simulations/{RUN_ID}/observer/ticks",
                params={"from_tick": 0, "to_tick": 0},
            )
            detail = await client.get(
                f"/v1/simulations/{RUN_ID}/observer/events/evt-move"
            )
            missing = await client.get(
                f"/v1/simulations/{RUN_ID}/observer/events/evt-missing"
            )
            run = await client.get(f"/v1/simulations/{RUN_ID}/observer/run")
            incomplete = await client.get(
                f"/v1/simulations/{RUN_ID}/observer/events",
                params={"after_tick": 0},
            )
            ahead = await client.get(
                f"/v1/simulations/{RUN_ID}/observer/events",
                params={"after_tick": 9, "after_sequence": 0},
            )
            posted = await client.post(f"/v1/simulations/{RUN_ID}/observer/state")
            debug = await client.get(
                f"/v1/simulations/{RUN_ID}/observer/agents/{BODY_ID}/relationships"
            )
    assert manifest.status_code == 200
    assert manifest.json()["layout_id"] == "reference-v1"
    for response in (manifest, live, earlier, events, ticks, detail, run):
        assert response.headers["cache-control"] == "no-store"
    assert live.status_code == 200
    agents = {item["entity_id"]: item for item in live.json()["world"]["agents"]}
    assert agents[BODY_ID]["location_id"] == LOC_SPRING
    assert earlier.status_code == 200
    earlier_agents = {
        item["entity_id"]: item for item in earlier.json()["world"]["agents"]
    }
    assert earlier_agents[BODY_ID]["location_id"] == LOC_CAMP
    assert events.status_code == 200
    assert [item["event_id"] for item in events.json()["events"]] == ["evt-wait"]
    assert ticks.status_code == 200
    assert ticks.json()["ticks"][0]["event_count"] == 2
    assert detail.status_code == 200
    assert detail.json()["type"] == "AGENT_MOVED"
    assert missing.status_code == 404
    assert missing.json()["code"] == "observer_event_not_found"
    assert run.status_code == 200
    assert _PRIVATE.isdisjoint(_keys(run.json()))
    assert _PRIVATE.isdisjoint(_keys(live.json()))
    assert _PRIVATE.isdisjoint(_keys(detail.json()))
    assert incomplete.status_code == 400
    assert incomplete.json()["code"] == "incomplete_event_cursor"
    assert ahead.status_code == 409
    assert ahead.json()["code"] == "cursor_ahead_of_high_water"
    assert posted.status_code == 405
    assert debug.status_code == 403
    assert debug.json()["code"] == "debug_disabled"
    assert "route_observer_state" in caplog.text
    assert "route_observer_events" in caplog.text


@pytest.mark.asyncio
async def test_state_event_cursor_is_optional_and_read_only(
    logging_sandbox: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    del logging_sandbox
    app = _app()
    with caplog.at_level(logging.DEBUG):
        async with _client(app) as client:
            tick_only = await client.get(
                f"/v1/simulations/{RUN_ID}/observer/state", params={"tick": 0}
            )
            first = await client.get(
                f"/v1/simulations/{RUN_ID}/observer/state",
                params={"tick": 0, "through_sequence": 0},
            )
            second = await client.get(
                f"/v1/simulations/{RUN_ID}/observer/state",
                params={"tick": 0, "through_sequence": 1},
            )
            finished = await client.get(
                f"/v1/simulations/{RUN_ID}/observer/state", params={"tick": 1}
            )
            backward = await client.get(
                f"/v1/simulations/{RUN_ID}/observer/state",
                params={"tick": 0, "through_sequence": 0},
            )
            missing_tick = await client.get(
                f"/v1/simulations/{RUN_ID}/observer/state",
                params={"through_sequence": 0},
            )
            missing_event = await client.get(
                f"/v1/simulations/{RUN_ID}/observer/state",
                params={"tick": 0, "through_sequence": 9},
            )
            ahead = await client.get(
                f"/v1/simulations/{RUN_ID}/observer/state",
                params={"tick": 9, "through_sequence": 0},
            )
    assert tick_only.status_code == 200
    tick_agents = {
        item["entity_id"]: item for item in tick_only.json()["world"]["agents"]
    }
    assert tick_agents[BODY_ID]["location_id"] == LOC_CAMP
    assert tick_only.json()["cursor"]["mode"] == "replay"
    assert first.status_code == 200
    first_agents = {item["entity_id"]: item for item in first.json()["world"]["agents"]}
    assert first_agents[BODY_ID]["location_id"] == LOC_SPRING
    assert first.json()["world"]["tick"] == 0
    assert first.json()["cursor"]["after_sequence"] == 0
    assert second.status_code == 200
    assert second.json()["world"] == finished.json()["world"]
    assert second.json()["world"]["tick"] == 1
    assert backward.json()["world"] == first.json()["world"]
    types = [item["type"] for item in backward.json()["events"]]
    assert types == ["AGENT_MOVED"]
    assert missing_tick.status_code == 400
    assert missing_tick.json()["code"] == "incomplete_event_cursor"
    assert missing_event.status_code == 404
    assert missing_event.json()["code"] == "observer_event_not_found"
    assert ahead.status_code == 409
    assert ahead.json()["code"] == "cursor_ahead_of_high_water"
    assert "route_observer_state_cursor" in caplog.text
    assert "observer_event_fold" in caplog.text
    assert "through_sequence=" in caplog.text
    assert "observer_replay_loaded" in caplog.text


@pytest.mark.asyncio
async def test_observer_events_scan_cursor_is_opt_in_and_lossless() -> None:
    app = _app()
    async with _client(app) as client:
        legacy = await client.get(
            f"/v1/simulations/{RUN_ID}/observer/events",
            params={
                "event_type": "AGENT_MOVED",
                "catch_up": "true",
                "limit": 1,
            },
        )
        opted = await client.get(
            f"/v1/simulations/{RUN_ID}/observer/events",
            params={
                "event_type": "AGENT_MOVED",
                "catch_up": "true",
                "limit": 1,
                "include_scan_cursor": "true",
            },
        )
    assert legacy.status_code == 200
    assert opted.status_code == 200
    assert "scan_cursor" not in legacy.json()
    payload = opted.json()
    assert payload["scan_cursor"] is not None
    assert payload["scan_cursor"]["after_tick"] >= 0
    assert payload["scan_cursor"]["after_sequence"] >= 0
    delivered = payload["events"][-1] if payload["events"] else None
    if delivered is not None:
        assert (
            payload["scan_cursor"]["after_tick"],
            payload["scan_cursor"]["after_sequence"],
        ) >= (delivered["tick"], delivered["sequence"])


@pytest.mark.asyncio
async def test_observer_event_window_is_paired_and_echoed() -> None:
    app = _app()
    async with _client(app) as client:
        window = await client.get(
            f"/v1/simulations/{RUN_ID}/observer/events",
            params={"from_tick": 0, "to_tick": 0, "limit": 50},
        )
        unpaired = await client.get(
            f"/v1/simulations/{RUN_ID}/observer/events",
            params={"from_tick": 0},
        )
        too_wide = await client.get(
            f"/v1/simulations/{RUN_ID}/observer/events",
            params={"from_tick": 0, "to_tick": 32},
        )
        filtered = await client.get(
            f"/v1/simulations/{RUN_ID}/observer/events",
            params={"from_tick": 0, "to_tick": 0, "catch_up": "true"},
        )
        experiment = await client.get(
            f"/v1/simulations/{RUN_ID}/observer/events",
            params={
                "from_tick": 0,
                "to_tick": 0,
                "event_type": "experiment_resolved",
            },
        )
        other_kind = await client.get(
            f"/v1/simulations/{RUN_ID}/observer/events",
            params={
                "from_tick": 0,
                "to_tick": 0,
                "event_type": "talk",
            },
        )
    assert window.status_code == 200
    assert window.json()["event_window"] == {"from_tick": 0, "to_tick": 0}
    for response in (unpaired, too_wide, filtered, other_kind):
        assert response.status_code == 400
        assert response.json()["code"] == "observer_event_window_invalid"
    assert experiment.status_code == 200
    assert experiment.json()["event_window"] == {"from_tick": 0, "to_tick": 0}


@pytest.mark.asyncio
async def test_observer_event_window_scan_cursor_pages_within_bounds() -> None:
    app = _app()
    async with _client(app) as client:
        first = await client.get(
            f"/v1/simulations/{RUN_ID}/observer/events",
            params={
                "from_tick": 0,
                "to_tick": 0,
                "limit": 1,
                "include_scan_cursor": "true",
            },
        )
        assert first.status_code == 200
        first_payload = first.json()
        assert first_payload["event_window"] == {"from_tick": 0, "to_tick": 0}
        assert len(first_payload["events"]) == 1
        assert first_payload["scan_cursor"] == {
            "after_tick": 0,
            "after_sequence": 0,
        }
        second = await client.get(
            f"/v1/simulations/{RUN_ID}/observer/events",
            params={
                "from_tick": 0,
                "to_tick": 0,
                "limit": 1,
                "include_scan_cursor": "true",
                "after_tick": 0,
                "after_sequence": 0,
            },
        )
    assert second.status_code == 200
    second_payload = second.json()
    assert second_payload["event_window"] == {"from_tick": 0, "to_tick": 0}
    assert len(second_payload["events"]) == 1
    assert "scan_cursor" not in second_payload


@pytest.mark.asyncio
async def test_observer_events_saturation_returns_observer_overloaded() -> None:
    from api.observer_admission import ObserverAdmission

    app = _app()
    admission = ObserverAdmission(max_sessions=2, max_concurrent_reads=1)
    app.state.observer_admission = admission
    assert admission.try_acquire_read()
    async with _client(app) as client:
        saturated = await client.get(
            f"/v1/simulations/{RUN_ID}/observer/events",
            params={"limit": 1},
        )
        admission.release_read()
        recovered = await client.get(
            f"/v1/simulations/{RUN_ID}/observer/events",
            params={"limit": 1},
        )
    assert saturated.status_code == 503
    assert saturated.json()["code"] == "observer_overloaded"
    assert recovered.status_code == 200


@pytest.mark.asyncio
async def test_observer_head_tick_matches_frame_state() -> None:
    from observer.version import DEFAULT_LAYOUT_ID

    app = _app()
    service = app.state.observer_service
    frame = await service.state(RUN_ID, tick=None, layout_id=DEFAULT_LAYOUT_ID)
    assert await service.head_tick(RUN_ID) == frame.world.tick


@pytest.mark.filterwarnings("ignore::Warning")
def test_observer_stream_session_capacity_is_released_and_reusable() -> None:
    from concurrent.futures import CancelledError

    from starlette.testclient import TestClient, WebSocketDenialResponse
    from starlette.websockets import WebSocketDisconnect

    from api.observer_admission import ObserverAdmission

    app = _app()
    admission = ObserverAdmission(max_sessions=1, max_concurrent_reads=1)
    app.state.observer_admission = admission
    url = f"/v1/simulations/{RUN_ID}/observer/stream"
    with TestClient(app) as client:
        assert admission.try_acquire_session()
        with pytest.raises((WebSocketDisconnect, WebSocketDenialResponse)):
            with client.websocket_connect(url) as websocket:
                websocket.receive_json()
        admission.release_session()
        # Under full-suite load Starlette's TestClient can cancel the prior
        # websocket future; retry the reusable session connect.
        hello = None
        last_error: BaseException | None = None
        for _ in range(3):
            try:
                with client.websocket_connect(url) as websocket:
                    hello = websocket.receive_json()
                break
            except CancelledError as exc:
                last_error = exc
        else:
            raise AssertionError("reusable observer session connect cancelled") from (
                last_error
            )
        assert hello is not None
        assert hello["kind"] == "hello"
        assert admission.active_sessions == 0


@pytest.mark.filterwarnings("ignore::Warning")
def test_observer_stream_read_saturation_closes_after_upgrade() -> None:
    from starlette.testclient import TestClient
    from starlette.websockets import WebSocketDisconnect

    class _DenyReadsAfterSetup:
        def __init__(self) -> None:
            self.reads = 0

        def try_acquire_session(self) -> bool:
            return True

        def release_session(self) -> None:
            return None

        def try_acquire_read(self) -> bool:
            self.reads += 1
            return self.reads <= 2

        def release_read(self) -> None:
            return None

    app = _app()
    app.state.observer_admission = _DenyReadsAfterSetup()
    url = f"/v1/simulations/{RUN_ID}/observer/stream"
    with TestClient(app) as client:
        with client.websocket_connect(url) as websocket:
            assert websocket.receive_json()["kind"] == "hello"
            with pytest.raises(WebSocketDisconnect) as exc_info:
                websocket.receive_json()
        assert exc_info.value.code == 1013
