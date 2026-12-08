"""V4-58 route authorization, validation and no-store contract."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from api.errors import ApiError, api_error_handler
from api.observer_admission import ObserverAdmission
from api.observer_diplomacy_conflict_schemas import (
    ObserverDiplomacyConflictCoverageOut,
    ObserverDiplomacyConflictEnvelopeOut,
    ObserverDiplomacyConflictLineageOut,
    ObserverDiplomacyConflictRowOut,
)
from api.observer_diplomacy_conflict_service import ObserverDiplomacyConflictQuery
from api.routes.observer_diplomacy_conflict import router
from infrastructure.settings import Settings, load_settings
from observer.diplomacy_conflict import ObserverDiplomacyConflictFamilySpec

pytestmark = pytest.mark.unit

RUN = "run-v458"
REVISION = "a" * 64
INSPECT = "inspect-" + "c" * 40
DEBUG = "debug-" + "d" * 40


class _Service:
    def __init__(self) -> None:
        self.reads = 0
        self.lineages = 0

    async def read(
        self,
        run_id: str,
        spec: ObserverDiplomacyConflictFamilySpec,
        query: ObserverDiplomacyConflictQuery,
    ) -> ObserverDiplomacyConflictEnvelopeOut:
        self.reads += 1
        return ObserverDiplomacyConflictEnvelopeOut(
            run_id=run_id,
            family=spec.family.value,
            authority=spec.authority.value,
            tick=query.tick,
            revision=REVISION,
            coverage=ObserverDiplomacyConflictCoverageOut(
                status="available", completeness="complete", publication_boundary=5
            ),
            items=(
                ObserverDiplomacyConflictRowOut(
                    row_id="route-a",
                    kind="route_blockage",
                    status="closed",
                ),
            ),
        )

    async def read_lineage(
        self,
        run_id: str,
        spec: ObserverDiplomacyConflictFamilySpec,
        row_id: str,
        query: ObserverDiplomacyConflictQuery,
    ) -> ObserverDiplomacyConflictLineageOut:
        self.lineages += 1
        return ObserverDiplomacyConflictLineageOut(
            run_id=run_id,
            family=spec.family.value,
            authority=spec.authority.value,
            tick=query.tick,
            revision=REVISION,
            coverage=ObserverDiplomacyConflictCoverageOut(
                status="available", completeness="complete", publication_boundary=5
            ),
            row_id=row_id,
        )


def _settings(**overrides: object) -> Settings:
    return load_settings(env_file=False, **overrides)


def _app(service: _Service) -> FastAPI:
    app = FastAPI()
    app.state.settings = _settings(
        api_inspection_credential=SecretStr(INSPECT),
        api_debug_enabled=True,
        api_debug_credential=SecretStr(DEBUG),
    )
    app.state.observer_diplomacy_conflict_service = service
    app.state.observer_v4_admission = ObserverAdmission(
        max_sessions=4, max_concurrent_reads=2
    )
    # Starlette's handler signature is invariant over the exception type.
    app.add_exception_handler(ApiError, api_error_handler)  # type: ignore[arg-type]
    app.include_router(router)
    return app


@asynccontextmanager
async def _client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:
        yield client


def _url(family: str = "route_blockages") -> str:
    return f"/v1/simulations/{RUN}/observer/diplomacy-conflict"


@pytest.mark.asyncio
async def test_inspection_reads_route_blockages_and_sets_no_store() -> None:
    service = _Service()
    async with _client(_app(service)) as client:
        response = await client.get(
            _url(),
            params={"family": "route_blockages", "tick": 5},
            headers={"x-palimpsest-token": INSPECT},
        )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["family"] == "route_blockages"
    assert response.json()["items"][0]["row_id"] == "route-a"
    assert service.reads == 1


@pytest.mark.asyncio
async def test_debug_family_denies_inspection_before_reader_lookup() -> None:
    service = _Service()
    async with _client(_app(service)) as client:
        response = await client.get(
            _url("territorial_claims"),
            params={"family": "territorial_claims", "tick": 5},
            headers={"x-palimpsest-token": INSPECT},
        )
    assert response.status_code == 401
    assert service.reads == 0


@pytest.mark.asyncio
async def test_unknown_family_and_duplicate_query_fail_closed() -> None:
    service = _Service()
    async with _client(_app(service)) as client:
        unknown = await client.get(
            _url("unknown"),
            params={"family": "unknown", "tick": 5},
            headers={"x-palimpsest-token": INSPECT},
        )
        duplicate = await client.get(
            f"{_url()}?family=route_blockages&family=route_blockages&tick=5",
            headers={"x-palimpsest-token": INSPECT},
        )
    assert unknown.status_code == 404
    assert duplicate.status_code == 400
    assert service.reads == 0


@pytest.mark.asyncio
async def test_lineage_requires_revision_and_echoes_pinned_scope() -> None:
    service = _Service()
    url = (
        f"/v1/simulations/{RUN}/observer/diplomacy-conflict/"
        "treaties/treaty-1/lineage"
    )
    async with _client(_app(service)) as client:
        missing = await client.get(
            url,
            params={"tick": 5},
            headers={"x-palimpsest-token": DEBUG},
        )
        allowed = await client.get(
            url,
            params={"tick": 5, "revision": REVISION},
            headers={"x-palimpsest-token": DEBUG},
        )
    assert missing.status_code == 400
    assert allowed.status_code == 200
    assert allowed.json()["row_id"] == "treaty-1"
    assert service.lineages == 1
