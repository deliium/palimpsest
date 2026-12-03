"""Authenticated read-only research-mode sidecar route."""

from __future__ import annotations

import re
import time
from typing import Final

from fastapi import APIRouter, Depends, Request, Response

from api.dependencies import get_observer_research_modes_service, get_settings
from api.errors import bad_request
from api.observer_admission import ObserverAdmission
from api.observer_research_modes import (
    ObserverResearchModesQuery,
    ObserverResearchModesReadService,
)
from api.observer_research_modes_schemas import ObserverResearchEnvelopeOut
from api.security import ApiCapability, require_http_capability
from infrastructure.logging import get_logger
from infrastructure.settings import Settings
from simulation.observer_research_modes import ObserverResearchFamily

router = APIRouter(prefix="/v1/simulations", tags=["observer-research-modes"])
_LOGGER = get_logger("api.routes.observer_research_modes")
_RUN_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_REVISION_RE: Final[re.Pattern[str]] = re.compile(r"^[a-f0-9]{64}$")
_KEY_RE: Final[re.Pattern[str]] = re.compile(r"^[\x21-\x7e]{1,256}$")
_ALLOWED_QUERY: Final[frozenset[str]] = frozenset(
    {"family", "boundary", "window_start", "limit", "revision", "after_key"}
)
_FAMILIES: Final[frozenset[str]] = frozenset(
    family.value for family in ObserverResearchFamily
)
_ECOLOGY: Final[frozenset[str]] = frozenset(
    {
        ObserverResearchFamily.ECOLOGY_CHANGES.value,
        ObserverResearchFamily.ECOLOGY_DISASTERS.value,
    }
)


def _query_items(request: Request) -> dict[str, str]:
    values: dict[str, str] = {}
    for key, value in request.query_params.multi_items():
        if key not in _ALLOWED_QUERY or key in values:
            raise bad_request(code="invalid_observer_research_modes_query")
        values[key] = value
    return values


def _nonnegative(values: dict[str, str], name: str, *, required: bool) -> int | None:
    raw = values.get(name)
    if raw is None:
        if required:
            raise bad_request(code="invalid_observer_research_modes_query")
        return None
    if not raw.isascii() or not raw.isdigit():
        raise bad_request(code="invalid_observer_research_modes_query")
    parsed = int(raw)
    if parsed < 0 or parsed > 2**31 - 1:
        raise bad_request(code="invalid_observer_research_modes_query")
    return parsed


def _admission(request: Request, settings: Settings) -> ObserverAdmission:
    admission = getattr(request.app.state, "observer_v4_admission", None)
    if admission is None:
        admission = ObserverAdmission(
            max_sessions=settings.observer_max_stream_sessions,
            max_concurrent_reads=settings.observer_max_concurrent_reads,
        )
        request.app.state.observer_v4_admission = admission
    return admission


def _query(values: dict[str, str]) -> ObserverResearchModesQuery:
    family = values.get("family")
    if family is None or family not in _FAMILIES:
        raise bad_request(code="invalid_observer_research_modes_query")
    boundary = _nonnegative(values, "boundary", required=True)
    window_start = _nonnegative(values, "window_start", required=False)
    limit = _nonnegative(values, "limit", required=False)
    revision = values.get("revision")
    if revision is not None and _REVISION_RE.fullmatch(revision) is None:
        raise bad_request(code="invalid_observer_research_modes_query")
    after_key = values.get("after_key")
    if after_key is not None and _KEY_RE.fullmatch(after_key) is None:
        raise bad_request(code="invalid_observer_research_modes_query")
    if after_key is not None and revision is None:
        raise bad_request(code="invalid_observer_research_modes_query")
    assert boundary is not None
    return ObserverResearchModesQuery(
        family=family,
        boundary=int(boundary),
        window_start=None if window_start is None else int(window_start),
        limit=25 if limit is None else int(limit),
        revision=revision,
        after_key=after_key,
    )


def _capability(family: str) -> ApiCapability:
    if family in _ECOLOGY:
        return ApiCapability.OBJECTIVE_INSPECTION
    return ApiCapability.SUBJECTIVE_DEBUG


@router.get(
    "/{run_id}/observer/research-modes",
    response_model=ObserverResearchEnvelopeOut,
)
async def get_observer_research_modes(
    run_id: str,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
    service: ObserverResearchModesReadService = Depends(
        get_observer_research_modes_service
    ),
) -> object:
    started = time.perf_counter()
    if _RUN_RE.fullmatch(run_id) is None:
        raise bad_request(code="invalid_observer_research_modes_query")
    values = _query_items(request)
    family = values.get("family")
    if family is None or family not in _FAMILIES:
        raise bad_request(code="invalid_observer_research_modes_query")
    require_http_capability(
        request, settings, capability=_capability(family)
    )
    query = _query(values)
    admission = _admission(request, settings)
    if not admission.try_acquire_read():
        _LOGGER.warning(
            "observer_research_modes_overloaded family=%s", query.family
        )
        raise bad_request(code="observer_overloaded")
    try:
        result = await service.read(run_id, query)
    finally:
        admission.release_read()
    response.headers["Cache-Control"] = "no-store"
    _LOGGER.info(
        "route_observer_research_modes",
        route_template="GET /v1/simulations/{run_id}/observer/research-modes",
        status=200,
        run_id=run_id,
        family=query.family,
        boundary=query.boundary,
        window_start=query.window_start,
        count=len(result.rows),
        availability=result.availability,
        duration_ms=round((time.perf_counter() - started) * 1000, 3),
    )
    return result
