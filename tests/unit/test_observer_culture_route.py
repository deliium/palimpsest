from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import pytest
from fastapi import FastAPI

from api.app import create_app
from api.observer_culture_service import ObserverCulturePage
from infrastructure.settings import Settings, load_settings

pytestmark = pytest.mark.unit
_RUN = "run-culture-route"
_INSPECT = "i" * 64
_DEBUG = "d" * 64
_CONTROL = "c" * 64
_AGENT = "a" * 64


class _Engine:
    async def dispose(self) -> None:
        return None


class _Resources:
    def __init__(self) -> None:
        self.engine = _Engine()

    @property
    def session_factory(self) -> object:
        raise AttributeError("engine-only resources have no session factory")


def _settings(**overrides: object) -> Settings:
    return load_settings(env_file=False, **overrides)


def _app(settings: Settings) -> FastAPI:
    return create_app(settings=settings, database_factory=lambda _: _Resources())


@asynccontextmanager
async def _client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            yield client


class _Service:
    def __init__(self) -> None:
        self.called = 0

    async def read(self, run_id: str, query: object) -> ObserverCulturePage:
        self.called += 1
        return ObserverCulturePage(
            {
                "schema": "observer-culture-page-v1",
                "run_id": run_id,
                "revision": "a" * 64,
                "family": "technology_diffusion",
                "view": "objective",
                "owner_id": None,
                "section": "boundaries",
                "boundary": None,
                "trait_id": None,
                "coverage": "complete",
                "reason": None,
                "rows": [],
                "next_cursor": None,
            }
        )


@pytest.mark.asyncio
async def test_objective_requires_inspection_and_disabled_fails_closed() -> None:
    settings = _settings(
        api_auth_required=True,
        api_control_credential=_CONTROL,
        api_inspection_credential=_INSPECT,
        api_agent_visible_credential=_AGENT,
        api_debug_enabled=True,
        api_debug_credential=_DEBUG,
    )
    app = _app(settings)
    service = _Service()
    app.state.observer_culture_knowledge_service = service
    async with _client(app) as client:
        denied = await client.get(
            f"/v1/simulations/{_RUN}/observer/culture-knowledge",
            params={
                "section": "boundaries",
                "family": "technology_diffusion",
                "view": "objective",
            },
        )
        assert denied.status_code in {401, 403}
        assert service.called == 0
        allowed = await client.get(
            f"/v1/simulations/{_RUN}/observer/culture-knowledge",
            params={
                "section": "boundaries",
                "family": "technology_diffusion",
                "view": "objective",
            },
            headers={"x-palimpsest-token": _INSPECT},
        )
        assert allowed.status_code == 200
        assert allowed.headers["cache-control"] == "no-store"
        assert service.called == 1

    disabled_app = _app(settings)
    disabled_app.state.observer_culture_knowledge_service = None
    async with _client(disabled_app) as client:
        disabled = await client.get(
            f"/v1/simulations/{_RUN}/observer/culture-knowledge",
            params={
                "section": "boundaries",
                "family": "technology_diffusion",
                "view": "objective",
            },
            headers={"x-palimpsest-token": _INSPECT},
        )
        assert disabled.status_code == 503
        assert disabled.headers["x-palimpsest-error-code"] == (
            "observer_culture_disabled"
        )


@pytest.mark.asyncio
async def test_version_discovers_culture_without_debug() -> None:
    settings = _settings(api_auth_required=False, api_debug_enabled=False)
    app = _app(settings)
    async with _client(app) as client:
        app.state.observer_culture_knowledge_service = _Service()
        body = (await client.get("/version")).json()
    assert body["observer_culture_knowledge_protocol"] == (
        "observer-culture-knowledge-v1"
    )


@pytest.mark.asyncio
async def test_researcher_and_agent_require_debug() -> None:
    settings = _settings(
        api_auth_required=True,
        api_control_credential=_CONTROL,
        api_inspection_credential=_INSPECT,
        api_agent_visible_credential=_AGENT,
        api_debug_enabled=True,
        api_debug_credential=_DEBUG,
    )
    app = _app(settings)
    service = _Service()
    app.state.observer_culture_knowledge_service = service
    async with _client(app) as client:
        for view, extra in (
            ("researcher", {}),
            ("agent", {"owner_id": "agent-a"}),
        ):
            params = {
                "section": "boundaries",
                "family": "technology_diffusion",
                "view": view,
                **extra,
            }
            denied = await client.get(
                f"/v1/simulations/{_RUN}/observer/culture-knowledge",
                params=params,
                headers={"x-palimpsest-token": _INSPECT},
            )
            assert denied.status_code in {401, 403}
            allowed = await client.get(
                f"/v1/simulations/{_RUN}/observer/culture-knowledge",
                params=params,
                headers={"x-palimpsest-token": _DEBUG},
            )
            assert allowed.status_code == 200
