"""REST simulation control route behavior."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import os
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import replace

import httpx
import pytest
from fastapi import FastAPI

from api.app import DisposableEngine, create_app
from api.observer_replay_context import PersistenceObserverReplayContextSource
from api.simulation_manager import SimulationManager, TickExecutionResult
from infrastructure.logging import reset_logging_for_tests
from infrastructure.settings import Settings, load_settings
from simulation.memory_run_control import InMemoryRunControlRepository
from simulation.models import RunId
from simulation.run_control import RunControlRecord
from simulation.runner import RunnerDependencyFactories, SimulationRunner
from simulation.runner_models import RunnerPersistenceSpec, SimulationRunnerConfig
from simulation.runner_serialization import decode_runner_config, encode_runner_config
from tests.typecheck.persistence_contracts import _MemoryRunRepository
from tests.unit.test_event_driven_cognition_runner import _LostCommitReply, quiet_config
from tests.unit.test_persistent_simulation_service import _FakeJournal

pytestmark = pytest.mark.unit

_PAYLOAD = b'{"schema_version":"runner-config-v2"}'
_FINGERPRINT = hashlib.sha256(_PAYLOAD).hexdigest()
_B64 = base64.b64encode(_PAYLOAD).decode("ascii")


class FakeEngine:
    async def dispose(self) -> None:
        return None


class FakeResources:
    def __init__(self) -> None:
        self.engine: DisposableEngine = FakeEngine()
        self.session_factory: object = object()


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


def _app(manager: SimulationManager, settings: Settings | None = None) -> FastAPI:
    return create_app(
        settings=settings or _settings(),
        database_factory=lambda _s: FakeResources(),
        simulation_manager=manager,
        attach_default_manager=False,
    )


@asynccontextmanager
async def running_client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            yield client


def _manager() -> SimulationManager:
    async def executor(run_id: str) -> TickExecutionResult:
        del run_id
        return TickExecutionResult(ticks_committed=1)

    return SimulationManager(
        settings=_settings(),
        run_control=InMemoryRunControlRepository(),
        tick_executor=executor,
    )


def _runner_payload(config: SimulationRunnerConfig) -> dict[str, str]:
    payload = encode_runner_config(config)
    return {
        "config_schema_version": config.wire_schema_version,
        "config_fingerprint": hashlib.sha256(payload).hexdigest(),
        "config_payload_b64": base64.b64encode(payload).decode("ascii"),
    }


def _scheduler_manager(
    control: InMemoryRunControlRepository,
    journal: _FakeJournal,
) -> tuple[SimulationManager, list[SimulationRunner]]:
    runners: list[SimulationRunner] = []

    async def build(record: RunControlRecord) -> SimulationRunner:
        assert record.config_payload is not None
        config = replace(
            decode_runner_config(record.config_payload),
            persistence=RunnerPersistenceSpec(durable=True),
        )
        runner = await SimulationRunner.from_config(
            config,
            run_id=record.run_id,
            factories=RunnerDependencyFactories(
                run_repository=_MemoryRunRepository(),
                journal=journal,
            ),
        )
        runners.append(runner)
        return runner

    return SimulationManager(
        settings=_settings(),
        run_control=control,
        runner_factory=build,
        journal=journal,
    ), runners


async def test_v65_routes_reconfigure_before_execution_and_guard_cold_ready(
    logging_sandbox: None,
) -> None:
    control = InMemoryRunControlRepository()
    journal = _FakeJournal()
    manager, runners = _scheduler_manager(control, journal)
    path = "/v1/simulations/event-driven"
    config = quiet_config()
    changed = quiet_config(idle=5)
    async with running_client(_app(manager)) as client:
        incorrect = {
            **_runner_payload(config),
            "config_schema_version": "runner-config-v4",
        }
        assert (
            await client.post(
                "/v1/simulations",
                json={"run_id": "event-driven", **incorrect},
            )
        ).status_code == 400
        response = await client.post(
            "/v1/simulations",
            json={"run_id": "event-driven", **_runner_payload(config)},
        )
        assert response.status_code == 201
        response = await client.post(
            f"{path}/configure",
            json={
                "expected_version": response.json()["lifecycle_version"],
                **_runner_payload(changed),
            },
        )
        assert response.status_code == 200
        assert (await client.post(f"{path}/start")).status_code == 200
        assert len(runners) == 2
        assert (
            runners[-1].config.event_driven_cognition == changed.event_driven_cognition
        )
        assert (await client.post(f"{path}/tick")).json()["ticks_committed"] == 1

    cold, rebuilt = _scheduler_manager(control, journal)
    async with running_client(_app(cold)) as client:
        for action in ("start", "tick", "run"):
            response = await client.post(f"{path}/{action}")
            assert response.status_code == 409
            assert response.json()["code"] == "finalization_recovery_required"
        response = await client.post(
            "/v1/simulations",
            json={"run_id": "event-driven", **_runner_payload(changed)},
        )
        assert response.status_code == 201
        assert response.json()["ticks_committed"] == 1
    stored = await control.get(RunId("event-driven"))
    assert stored is not None and stored.lease is None
    assert not rebuilt
    context = await PersistenceObserverReplayContextSource(control).read_context(
        "event-driven"
    )
    assert context is not None


async def test_v65_step_pauses_and_journal_guard_rejects_stale_zero_progress(
    logging_sandbox: None,
) -> None:
    control = InMemoryRunControlRepository()
    journal = _LostCommitReply()
    manager, _ = _scheduler_manager(control, journal)
    config = quiet_config()
    path = "/v1/simulations/event-lost"
    async with running_client(_app(manager)) as client:
        assert (
            await client.post(
                "/v1/simulations",
                json={"run_id": "event-lost", **_runner_payload(config)},
            )
        ).status_code == 201
        assert (await client.post(f"{path}/start")).status_code == 200
        response = await client.post(f"{path}/tick")
        assert response.status_code == 200
        assert response.json()["lifecycle_state"] == "paused"
        assert response.json()["ticks_committed"] == 0
        assert response.json()["stop_reason"] == "finalization_recovery_required"

    cold, _ = _scheduler_manager(control, journal)
    async with running_client(_app(cold)) as client:
        for action in ("start", "tick", "run"):
            response = await client.post(f"{path}/{action}")
            assert response.status_code == 409
            assert response.json()["code"] == "finalization_recovery_required"
        stored = await control.get(RunId("event-lost"))
        assert stored is not None and stored.lease is None
        response = await client.post(
            f"{path}/configure",
            json={
                "expected_version": stored.lifecycle_version,
                **_runner_payload(quiet_config(idle=5)),
            },
        )
        assert response.status_code == 409
    assert journal.calls == 1


async def test_v65_background_run_executes_through_cached_runner(
    logging_sandbox: None,
) -> None:
    control = InMemoryRunControlRepository()
    journal = _FakeJournal()
    manager, runners = _scheduler_manager(control, journal)
    config = quiet_config(ticks=3)
    run_id = "event-background"
    path = f"/v1/simulations/{run_id}"
    async with running_client(_app(manager)) as client:
        created = await client.post(
            "/v1/simulations", json={"run_id": run_id, **_runner_payload(config)},
        )
        assert created.status_code == 201
        assert (await client.post(f"{path}/start")).status_code == 200
        assert (await client.post(f"{path}/run")).status_code == 200
        task = (await manager._handle_for(run_id)).task
        assert task is not None
        await asyncio.wait_for(task, timeout=5)
        status = (await client.get(path)).json()
        assert status["lifecycle_state"] == "completed"
        assert status["ticks_committed"] == 3
    assert len(runners) == 1
    assert journal.calls == 3


async def test_create_start_tick_status_flow(logging_sandbox: None) -> None:
    app = _app(_manager())
    async with running_client(app) as client:
        created = await client.post(
            "/v1/simulations",
            json={
                "run_id": "run-1",
                "config_fingerprint": _FINGERPRINT,
                "config_payload_b64": _B64,
            },
        )
        assert created.status_code == 201
        assert created.json()["lifecycle_state"] == "configured"
        started = await client.post("/v1/simulations/run-1/start")
        assert started.status_code == 200
        assert started.json()["lifecycle_state"] == "ready"
        tick = await client.post("/v1/simulations/run-1/tick")
        assert tick.status_code == 200
        assert tick.json()["ticks_committed"] == 1
        status = await client.get("/v1/simulations/run-1")
        assert status.status_code == 200
        assert status.json()["run_id"] == "run-1"


async def test_auth_required_blocks_without_credential(logging_sandbox: None) -> None:
    strong = "z" * 32
    settings = _settings(
        api_auth_required=True,
        api_control_credential=strong,
        api_inspection_credential=strong,
        api_agent_visible_credential=strong,
    )
    manager = SimulationManager(
        settings=settings,
        run_control=InMemoryRunControlRepository(),
    )
    app = _app(manager, settings=settings)
    async with running_client(app) as client:
        response = await client.get("/v1/simulations")
        assert response.status_code == 401
        assert response.headers["content-type"].startswith("application/problem+json")
        assert response.json()["code"] == "missing_credential"
        ok = await client.get("/v1/simulations", headers={"x-palimpsest-token": strong})
        assert ok.status_code == 200


async def test_query_string_secret_rejected(logging_sandbox: None) -> None:
    app = _app(_manager())
    async with running_client(app) as client:
        response = await client.get("/v1/simulations?token=nope")
        assert response.status_code == 400
        assert response.json()["code"] == "query_string_secret"


# PostgreSQL replacement: tests/integration/test_api_simulation_lifecycle.py.
