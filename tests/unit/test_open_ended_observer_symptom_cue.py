"""Tests for the selected-agent symptom-cue read and its authorization."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import cast

import httpx
import pytest
from fastapi import FastAPI

from api.app import DatabaseResourcesLike, create_app
from api.persistence_services import _symptom_cue_out
from api.schemas import AgentSymptomCueOut, AvailabilityOut
from api.services import InspectionService
from api.simulation_manager import SimulationManager
from infrastructure.settings import Settings, load_settings
from simulation.memory_run_control import InMemoryRunControlRepository


class _FakeEngine:
    async def dispose(self) -> None:
        return None


class _FakeResources:
    def __init__(self) -> None:
        self.engine = _FakeEngine()


def _view(
    *,
    tick: int = 4,
    cue: str | None = "unwell",
    body_id: str = "body-1",
    self_body_id: str | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        tick=tick,
        agent_id="agent-1",
        entity_id=body_id,
        observation=SimpleNamespace(
            self_body=SimpleNamespace(
                entity_id=body_id if self_body_id is None else self_body_id,
                symptom_cue=cue,
            )
        ),
    )


def test_symptom_cue_is_self_only_and_hidden_state_isolated() -> None:
    first = _symptom_cue_out(
        run_id="run-1",
        agent_id="agent-1",
        tick=4,
        view=_view(cue="unwell"),
        availability=AvailabilityOut.AVAILABLE,
    )
    second = _symptom_cue_out(
        run_id="run-1",
        agent_id="agent-1",
        tick=4,
        view=_view(cue="unwell"),
        availability=AvailabilityOut.AVAILABLE,
    )
    assert first == second
    assert first.symptom_cue == "unwell"
    assert not hasattr(first, "infected")
    empty = _symptom_cue_out(
        run_id="run-1",
        agent_id="agent-1",
        tick=4,
        view=_view(cue=None),
        availability=AvailabilityOut.AVAILABLE,
    )
    assert empty.symptom_cue is None
    assert empty.availability is AvailabilityOut.AVAILABLE


def test_stale_or_mismatched_projection_returns_no_cue() -> None:
    stale = _symptom_cue_out(
        run_id="run-1",
        agent_id="agent-1",
        tick=5,
        view=_view(tick=4, cue="unwell"),
        availability=AvailabilityOut.AVAILABLE,
    )
    assert stale.symptom_cue is None
    assert stale.reason_code == "stale_tick"
    mismatch = _symptom_cue_out(
        run_id="run-1",
        agent_id="agent-1",
        tick=4,
        view=_view(tick=4, cue="unwell", self_body_id="body-2"),
        availability=AvailabilityOut.AVAILABLE,
    )
    assert mismatch.symptom_cue is None
    assert mismatch.reason_code == "identity_mismatch"
    missing_body = SimpleNamespace(
        tick=4,
        agent_id="agent-1",
        entity_id="body-1",
        observation=SimpleNamespace(self_body=None),
    )
    absent = _symptom_cue_out(
        run_id="run-1",
        agent_id="agent-1",
        tick=4,
        view=missing_body,
        availability=AvailabilityOut.AVAILABLE,
    )
    assert absent.symptom_cue is None
    assert absent.reason_code == "self_body_unavailable"


class _StubInspection(InspectionService):
    async def agent_symptom_cue(
        self, run_id: str, agent_id: str, *, tick: int
    ) -> AgentSymptomCueOut:
        return AgentSymptomCueOut(
            run_id=run_id,
            tick=tick,
            agent_id=agent_id,
            entity_id="body-1",
            availability=AvailabilityOut.AVAILABLE,
            symptom_cue="unwell",
        )


def _settings(**overrides: object) -> Settings:
    return load_settings(env_file=False, **overrides)


def _app(settings: Settings) -> FastAPI:
    app = create_app(
        settings=settings,
        database_factory=lambda _s: cast(DatabaseResourcesLike, _FakeResources()),
        simulation_manager=SimulationManager(
            settings=settings,
            run_control=InMemoryRunControlRepository(),
        ),
        attach_default_manager=False,
    )
    app.state.inspection_service = _StubInspection()
    return app


@asynccontextmanager
async def _client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            yield client


@pytest.mark.asyncio
async def test_symptom_cue_route_requires_agent_visible_and_is_no_store() -> None:
    credential = "i" * 32
    settings = _settings(
        api_auth_required=True,
        api_control_credential="c" * 32,
        api_inspection_credential=credential,
        api_agent_visible_credential=credential,
    )
    async with _client(_app(settings)) as client:
        missing = await client.get(
            "/v1/simulations/run-1/agents/agent-1/observation/symptom-cue",
            params={"tick": 4},
        )
        assert missing.status_code == 401
        ok = await client.get(
            "/v1/simulations/run-1/agents/agent-1/observation/symptom-cue",
            params={"tick": 4},
            headers={"x-palimpsest-token": credential},
        )
        assert ok.status_code == 200
        assert ok.headers["cache-control"] == "no-store"
        assert ok.json()["symptom_cue"] == "unwell"
        assert "infected" not in ok.json()
