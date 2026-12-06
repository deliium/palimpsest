# mypy: ignore-errors
"""Observer comparison API: authorization, paging, and view isolation."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import pytest

from api.app import create_app
from api.observer_comparison_cursor import ObserverComparisonCursorCodec
from api.observer_comparison_service import (
    ObserverComparisonQuery,
    ObserverComparisonReadService,
)
from api.presentation_static import version_payload
from experiments.observer_comparison_capture import ComparisonCaptureEvidence
from experiments.observer_comparison_publication import (
    build_observer_comparison_snapshots,
)
from infrastructure.settings import Settings, load_settings
from persistence.observer_comparison_filesystem import (
    FilesystemComparisonPublisher,
    FilesystemComparisonReader,
)
from simulation.observer_comparison import (
    ComparisonFamily,
    ComparisonPublication,
    ComparisonView,
    encode_comparison_snapshot,
)
from tests.unit.test_observer_comparison_publication import _evidence

pytestmark = pytest.mark.unit
_RUN = "run-comparison-1"
_INSPECT = "i" * 64
_DEBUG = "d" * 64
_CONTROL = "c" * 64


def _publish(tmp_path, evidence: ComparisonCaptureEvidence):
    publisher = FilesystemComparisonPublisher(tmp_path)
    bundle = build_observer_comparison_snapshots(evidence)
    for snapshot in (bundle.objective, bundle.researcher):
        publisher.publish(
            ComparisonPublication(
                snapshot=snapshot,
                payload=encode_comparison_snapshot(snapshot),
                created_at_utc="2026-12-05T00:00:00+00:00",
            )
        )
    return bundle


def _settings(**overrides: object) -> Settings:
    return load_settings(env_file=False, **overrides)


class _Engine:
    async def dispose(self) -> None:
        return None


class _Resources:
    def __init__(self) -> None:
        self.engine = _Engine()

    @property
    def session_factory(self) -> object:
        raise AttributeError("engine-only resources have no session factory")


def _app(settings: Settings) -> object:
    return create_app(settings=settings, database_factory=lambda _: _Resources())


@asynccontextmanager
async def _client(app: object) -> AsyncIterator[httpx.AsyncClient]:
    async with app.router.lifespan_context(app):  # type: ignore[attr-defined]
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            yield client


def test_catalogue_and_series_keep_view_catalogues_separate(tmp_path) -> None:
    bundle = _publish(tmp_path, _evidence())
    service = ObserverComparisonReadService(
        FilesystemComparisonReader(tmp_path),
        ObserverComparisonCursorCodec(b"k" * 32),
    )
    objective = service.read(
        _RUN, ObserverComparisonQuery(view=ComparisonView.OBJECTIVE)
    ).payload
    researcher = service.read(
        _RUN, ObserverComparisonQuery(view=ComparisonView.RESEARCHER)
    ).payload
    assert objective["revision"] == bundle.objective.revision
    assert researcher["revision"] == bundle.researcher.revision
    assert [scope["kind"] for scope in objective["scopes"]] == ["run"]
    assert "candidate" in [scope["kind"] for scope in researcher["scopes"]]
    objective_indicators = {item["indicator_id"] for item in objective["indicators"]}
    assert "owner_recognized_institution_concepts" not in objective_indicators
    assert "owner_recognized_institution_concepts" in {
        item["indicator_id"] for item in researcher["indicators"]
    }

    series = service.read(
        _RUN,
        ObserverComparisonQuery(
            view=ComparisonView.RESEARCHER,
            revision=bundle.researcher.revision,
            scope=f"run:{_RUN}",
            family=ComparisonFamily.POPULATION,
            indicator="living_bodies",
            start=0,
            end=128,
        ),
    ).payload
    assert series["unit"] == "bodies"
    assert series["coverage"] == "complete"
    assert [row["value"] for row in series["rows"]] == [4, 3]


def test_cursor_is_bound_to_scope_and_progresses(tmp_path, monkeypatch) -> None:
    _publish(tmp_path, _evidence())
    codec = ObserverComparisonCursorCodec(b"k" * 32)
    service = ObserverComparisonReadService(FilesystemComparisonReader(tmp_path), codec)
    monkeypatch.setattr("api.observer_comparison_service._MAX_ROWS", 1)
    first = service.read(
        _RUN,
        ObserverComparisonQuery(
            view=ComparisonView.RESEARCHER,
            revision=build_observer_comparison_snapshots(
                _evidence()
            ).researcher.revision,
            scope=f"run:{_RUN}",
            family=ComparisonFamily.POPULATION,
            indicator="living_bodies",
            start=0,
            end=128,
        ),
    ).payload
    cursor = first["next_cursor"]
    assert isinstance(cursor, str)
    second = service.read(
        _RUN,
        ObserverComparisonQuery(
            view=ComparisonView.RESEARCHER,
            revision=first["revision"],
            scope=f"run:{_RUN}",
            family=ComparisonFamily.POPULATION,
            indicator="living_bodies",
            start=0,
            end=128,
            cursor=cursor,
        ),
    ).payload
    assert second["rows"][0]["value"] == 3
    assert second["next_cursor"] is None
    with pytest.raises(Exception) as exc:
        codec.decode(
            cursor,
            scope={
                "run_id": _RUN,
                "view": "objective",
                "revision": first["revision"],
                "scope": f"run:{_RUN}",
                "family": "population",
                "indicator": "living_bodies",
                "stratum": None,
                "shock": None,
                "start": 0,
                "end": 128,
            },
        )
    assert getattr(exc.value, "reason_code", "") == (
        "observer_comparison_cursor_scope_mismatch"
    )


@pytest.mark.asyncio
async def test_route_authorization_and_no_store(tmp_path) -> None:
    bundle = _publish(tmp_path, _evidence())
    settings = _settings(
        api_auth_required=True,
        api_control_credential=_CONTROL,
        api_inspection_credential=_INSPECT,
        api_agent_visible_credential="a" * 64,
        api_debug_enabled=True,
        api_debug_credential=_DEBUG,
    )
    app = _app(settings)
    app.state.observer_comparison_service = ObserverComparisonReadService(
        FilesystemComparisonReader(tmp_path),
        ObserverComparisonCursorCodec(b"k" * 32),
    )
    async with _client(app) as client:
        denied = await client.get(
            f"/v1/simulations/{_RUN}/observer/comparison",
            params={"view": "objective"},
        )
        assert denied.status_code in {401, 403}
        assert denied.headers["cache-control"] == "no-store"
        allowed = await client.get(
            f"/v1/simulations/{_RUN}/observer/comparison",
            params={"view": "objective"},
            headers={"x-palimpsest-token": _INSPECT},
        )
        assert allowed.status_code == 200
        assert allowed.headers["cache-control"] == "no-store"
        assert allowed.json()["revision"] == bundle.objective.revision
        researcher_denied = await client.get(
            f"/v1/simulations/{_RUN}/observer/comparison",
            params={"view": "researcher"},
            headers={"x-palimpsest-token": _INSPECT},
        )
        assert researcher_denied.status_code in {401, 403}
        researcher = await client.get(
            f"/v1/simulations/{_RUN}/observer/comparison",
            params={"view": "researcher"},
            headers={"x-palimpsest-token": _DEBUG},
        )
        assert researcher.status_code == 200
        assert researcher.json()["revision"] == bundle.researcher.revision
        candidate = await client.get(
            f"/v1/simulations/{_RUN}/observer/comparison",
            params={
                "view": "objective",
                "revision": bundle.objective.revision,
                "scope": "candidate:run:msoc-0123456789abcdef",
                "family": "population",
                "indicator": "living_bodies",
                "start": 0,
                "end": 128,
            },
            headers={"x-palimpsest-token": _INSPECT},
        )
        assert candidate.status_code == 400


@pytest.mark.asyncio
async def test_disabled_route_and_version_discovery() -> None:
    settings = _settings(api_auth_required=False, api_debug_enabled=False)
    app = _app(settings)
    app.state.observer_comparison_service = None
    async with _client(app) as client:
        disabled = await client.get(
            f"/v1/simulations/{_RUN}/observer/comparison",
            params={"view": "objective"},
        )
        assert disabled.status_code == 503
        assert disabled.headers["cache-control"] == "no-store"
        assert disabled.headers["x-palimpsest-error-code"] == (
            "observer_comparison_disabled"
        )
        assert (await client.get("/version")).json()[
            "observer_comparison_protocol"
        ] == ""
        app.state.observer_comparison_service = object()
        assert (await client.get("/version")).json()[
            "observer_comparison_protocol"
        ] == "observer-comparison.v1"
    assert version_payload(settings)["observer_comparison_protocol"] == ""


def test_objective_catalogue_is_unchanged_when_researcher_moves(tmp_path) -> None:
    evidence = _evidence()
    _publish(tmp_path, evidence)
    service = ObserverComparisonReadService(
        FilesystemComparisonReader(tmp_path),
        ObserverComparisonCursorCodec(b"k" * 32),
    )
    before = service.read(
        _RUN, ObserverComparisonQuery(view=ComparisonView.OBJECTIVE)
    ).render()
    frames = list(evidence.frames)
    frames = [
        frame
        if frame.owner is None
        else frame.__class__(
            boundary_tick=frame.boundary_tick,
            revision=frame.revision,
            body_projection_hash=frame.body_projection_hash,
            history_length=frame.history_length,
            ecology_channel=frame.ecology_channel,
            bodies=frame.bodies,
            stocks=frame.stocks,
            owner=frame.owner.__class__(
                owners=frame.owner.owners,
                cultural_traits=(
                    *frame.owner.cultural_traits,
                    ("agent-1", "practice:extra"),
                ),
                cultural_observed_owner_ids=frame.owner.cultural_observed_owner_ids,
                culture_channel=frame.owner.culture_channel,
                forecasts=frame.owner.forecasts,
                science_observed_owner_ids=frame.owner.science_observed_owner_ids,
                science_channel=frame.owner.science_channel,
            ),
        )
        for frame in frames
    ]
    changed = ComparisonCaptureEvidence(
        run_id=evidence.run_id,
        head_boundary=evidence.head_boundary,
        predecessor_commit_hash=evidence.predecessor_commit_hash,
        frames=tuple(frames),
        batches=evidence.batches,
        seal_reason=None,
    )
    _publish(tmp_path, changed)
    after = service.read(
        _RUN, ObserverComparisonQuery(view=ComparisonView.OBJECTIVE)
    ).render()
    assert before == after


def test_objective_series_rejects_private_indicator(tmp_path) -> None:
    _publish(tmp_path, _evidence())
    service = ObserverComparisonReadService(
        FilesystemComparisonReader(tmp_path),
        ObserverComparisonCursorCodec(b"k" * 32),
    )
    with pytest.raises(Exception) as exc:
        service.read(
            _RUN,
            ObserverComparisonQuery(
                view=ComparisonView.OBJECTIVE,
                revision=build_observer_comparison_snapshots(
                    _evidence()
                ).objective.revision,
                scope=f"run:{_RUN}",
                family=ComparisonFamily.INSTITUTIONS,
                indicator="owner_recognized_institution_concepts",
                start=0,
                end=128,
            ),
        )
    assert getattr(exc.value, "code", "") == "invalid_observer_comparison_query"
