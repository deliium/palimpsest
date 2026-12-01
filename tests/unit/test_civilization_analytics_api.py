# mypy: ignore-errors
"""Read-only civilization-analytics API tests (no PostgreSQL)."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from api.civilization_analytics_cursor import CivilizationAnalyticsCursorCodec
from api.errors import ApiError, api_error_handler
from api.routes.civilization_analytics import router
from infrastructure.settings import Settings
from persistence.civilization_analytics_filesystem import (
    create_civilization_analytics_publisher,
    create_civilization_analytics_reader,
)
from simulation.civilization_analytics_codec import (
    civilization_analytics_snapshot_digest,
)
from tests.unit.test_civilization_analytics_snapshot import _snapshot

TOKEN = "test-debug-token-0123456789abcdef"
HEADERS = {"x-palimpsest-token": TOKEN}
_RUN = "run-1"


def _settings(*, root: Path | None = None) -> Settings:
    return Settings(
        _env_file=None,
        api_debug_enabled=True,
        api_debug_credential=SecretStr(TOKEN),
        civilization_analytics_root=root,
        civilization_analytics_cursor_key=(
            SecretStr("k" * 32) if root is not None else None
        ),
    )


def _client(root: Path | None, *, clock: list[float] | None = None):
    app = FastAPI()
    async def _handler(request, exc):  # type: ignore[no-untyped-def]
        response = await api_error_handler(request, exc)
        if "/civilization-analytics" in request.url.path:
            response.headers["Cache-Control"] = "no-store"
        return response

    app.add_exception_handler(ApiError, _handler)  # type: ignore[arg-type]
    app.include_router(router)
    app.state.settings = _settings(root=root)
    reader = create_civilization_analytics_reader(root)
    app.state.civilization_analytics_reader = reader
    app.state.civilization_analytics_cursor_codec = (
        CivilizationAnalyticsCursorCodec(
            b"k" * 32, now=lambda: (clock or [1000.0])[0]
        )
        if root is not None
        else None
    )
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    )


def _seed(root: Path, *, ticks: int = 32):
    snapshot = _snapshot(ticks=ticks)
    publisher = create_civilization_analytics_publisher(root)
    assert publisher is not None
    ref = publisher.publish(snapshot)
    return snapshot, ref


@pytest.mark.asyncio
async def test_summary_requires_capability_and_is_no_store(tmp_path: Path) -> None:
    snapshot, ref = _seed(tmp_path)
    async with _client(tmp_path) as client:
        unauthorized = await client.get(
            f"/v1/simulations/{_RUN}/civilization-analytics",
            params={"snapshot": ref.digest},
        )
        ok = await client.get(
            f"/v1/simulations/{_RUN}/civilization-analytics",
            headers=HEADERS,
            params={"snapshot": ref.digest},
        )
    assert unauthorized.status_code == 401
    assert ok.status_code == 200
    assert ok.headers["cache-control"] == "no-store"
    body = ok.json()
    assert body["snapshot_digest"] == civilization_analytics_snapshot_digest(snapshot)
    assert body["candidate_count"] == 1


@pytest.mark.asyncio
async def test_disabled_and_missing(tmp_path: Path) -> None:
    async with _client(None) as client:
        disabled = await client.get(
            f"/v1/simulations/{_RUN}/civilization-analytics",
            headers=HEADERS,
            params={"snapshot": "0" * 64},
        )
    assert disabled.status_code == 503
    assert disabled.headers["cache-control"] == "no-store"
    async with _client(tmp_path) as client:
        missing = await client.get(
            f"/v1/simulations/{_RUN}/civilization-analytics",
            headers=HEADERS,
            params={"snapshot": "0" * 64},
        )
    assert missing.status_code == 404


@pytest.mark.asyncio
async def test_windows_paging_and_cursor_scope(tmp_path: Path) -> None:
    _, ref = _seed(tmp_path, ticks=64)
    async with _client(tmp_path) as client:
        response = await client.get(
            f"/v1/simulations/{_RUN}/civilization-analytics/windows",
            headers=HEADERS,
            params={"snapshot": ref.digest, "limit": 1},
        )
        first = response.json()
        assert response.status_code == 200
        assert first["items"][0]["window_index"] == 0
        assert first["next_cursor"] is not None
        tampered = await client.get(
            f"/v1/simulations/{_RUN}/civilization-analytics/windows",
            headers=HEADERS,
            params={"snapshot": ref.digest, "cursor": first["next_cursor"] + "x"},
        )
    assert tampered.status_code == 400


@pytest.mark.asyncio
async def test_candidates_history_and_witness(tmp_path: Path) -> None:
    snapshot, ref = _seed(tmp_path)
    candidate = snapshot.candidates[0]
    witness = snapshot.witnesses[0].witness_id
    async with _client(tmp_path) as client:
        candidates = await client.get(
            f"/v1/simulations/{_RUN}/civilization-analytics/candidates",
            headers=HEADERS,
            params={"snapshot": ref.digest},
        )
        history = await client.get(
            f"/v1/simulations/{_RUN}/civilization-analytics/candidates/"
            f"{candidate.civilization_id}/history",
            headers=HEADERS,
            params={"snapshot": ref.digest},
        )
        unknown = await client.get(
            f"/v1/simulations/{_RUN}/civilization-analytics/candidates/"
            f"civ-{'f' * 64}/history",
            headers=HEADERS,
            params={"snapshot": ref.digest},
        )
        found = await client.get(
            f"/v1/simulations/{_RUN}/civilization-analytics/witnesses/{witness}",
            headers=HEADERS,
            params={"snapshot": ref.digest},
        )
    assert candidates.status_code == 200
    assert candidates.json()["selection_status"] == "selected"
    assert history.status_code == 200
    assert history.json()["items"][0]["region_ids"] == ["A", "B"]
    assert unknown.status_code == 404
    assert found.status_code == 200


@pytest.mark.asyncio
async def test_authorized_malformed_selectors_are_bad_request(tmp_path: Path) -> None:
    _, ref = _seed(tmp_path, ticks=64)
    async with _client(tmp_path) as client:
        response = await client.get(
            f"/v1/simulations/{_RUN}/civilization-analytics/windows",
            headers=HEADERS,
            params={"snapshot": ref.digest, "limit": "999"},
        )
        duplicate = await client.get(
            f"/v1/simulations/{_RUN}/civilization-analytics/windows"
            f"?snapshot={ref.digest}&snapshot={ref.digest}",
            headers=HEADERS,
        )
        misaligned = await client.get(
            f"/v1/simulations/{_RUN}/civilization-analytics/transitions",
            headers=HEADERS,
            params={"snapshot": ref.digest, "target_window_start": "33"},
        )
    assert response.status_code == 400
    assert duplicate.status_code == 400
    assert misaligned.status_code == 400


def test_create_app_attaches_reader_only_with_both_settings(tmp_path: Path) -> None:
    from api.app import create_app

    paired = create_app(
        Settings(
            _env_file=None,
            api_debug_enabled=True,
            api_debug_credential=SecretStr(TOKEN),
            civilization_analytics_root=tmp_path,
            civilization_analytics_cursor_key=SecretStr("k" * 32),
        ),
        attach_default_manager=False,
    )
    assert paired.state.civilization_analytics_reader is not None
    assert paired.state.civilization_analytics_cursor_codec is not None
    disabled = create_app(
        Settings(
            _env_file=None,
            api_debug_enabled=True,
            api_debug_credential=SecretStr(TOKEN),
        ),
        attach_default_manager=False,
    )
    assert disabled.state.civilization_analytics_reader is None


@pytest.mark.asyncio
async def test_cursor_is_bound_to_digest_and_routes_are_get_only(
    tmp_path: Path,
) -> None:
    _, first = _seed(tmp_path, ticks=64)
    second_snapshot = _snapshot(ticks=96)
    publisher = create_civilization_analytics_publisher(tmp_path)
    assert publisher is not None
    second = publisher.publish(second_snapshot)
    async with _client(tmp_path) as client:
        page = await client.get(
            f"/v1/simulations/{_RUN}/civilization-analytics/windows",
            headers=HEADERS,
            params={"snapshot": first.digest, "limit": 1},
        )
        cursor = page.json()["next_cursor"]
        assert cursor is not None
        cross = await client.get(
            f"/v1/simulations/{_RUN}/civilization-analytics/windows",
            headers=HEADERS,
            params={"snapshot": second.digest, "limit": 1, "cursor": cursor},
        )
        post = await client.post(
            f"/v1/simulations/{_RUN}/civilization-analytics",
            headers=HEADERS,
        )
    assert cross.status_code == 400
    assert post.status_code == 405


@pytest.mark.asyncio
async def test_corrupt_document_is_service_unavailable(
    tmp_path: Path,
) -> None:
    _, ref = _seed(tmp_path)
    target = next(tmp_path.rglob(f"{ref.digest}.json"))  # noqa: ASYNC240
    target.write_bytes(b"corrupt")
    async with _client(tmp_path) as client:
        response = await client.get(
            f"/v1/simulations/{_RUN}/civilization-analytics",
            headers=HEADERS,
            params={"snapshot": ref.digest},
        )
    assert response.status_code == 503
    assert response.headers["cache-control"] == "no-store"
