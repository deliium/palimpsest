"""Authenticated read-only economy evidence route."""

from __future__ import annotations

import re
import time
from typing import Final

from fastapi import APIRouter, Depends, Request, Response

from api.dependencies import get_observer_economy_service, get_settings
from api.errors import bad_request
from api.observer_admission import ObserverAdmission
from api.observer_economy_schemas import ObserverEconomyEnvelopeOut
from api.observer_economy_service import (
    ObserverEconomyQuery,
    ObserverEconomyReadService,
)
from api.security import ApiCapability, require_http_capability
from infrastructure.logging import get_logger
from infrastructure.settings import Settings
from simulation.observer_economy_evidence import ObserverEconomyFamily

router = APIRouter(prefix="/v1/simulations", tags=["observer-economy"])
_LOGGER = get_logger("api.routes.observer_economy")
_RUN_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_SELECTOR_RE: Final[re.Pattern[str]] = re.compile(
    r"^(?:product|resource):[a-f0-9]{64}$"
)
_REVISION_RE: Final[re.Pattern[str]] = re.compile(r"^[a-f0-9]{64}$")
_ALLOWED_QUERY: Final[frozenset[str]] = frozenset(
    {
        "tick", "publication_cutoff", "window_index", "selector",
        "cursor", "revision", "limit",
    }
)
_FAMILIES: Final[frozenset[str]] = frozenset(
    {family.value for family in ObserverEconomyFamily} | {"catalog"}
)


def _query_items(request: Request) -> dict[str, str]:
    values: dict[str, str] = {}
    for key, value in request.query_params.multi_items():
        if key not in _ALLOWED_QUERY or key in values:
            raise bad_request(code="invalid_observer_economy_query")
        values[key] = value
    return values


def _nonnegative(values: dict[str, str], name: str, *, required: bool) -> int | None:
    raw = values.get(name)
    if raw is None:
        if required:
            raise bad_request(code="invalid_observer_economy_query")
        return None
    if not raw.isascii() or not raw.isdigit():
        raise bad_request(code="invalid_observer_economy_query")
    parsed = int(raw)
    if parsed < 0 or parsed > 2**31 - 1:
        raise bad_request(code="invalid_observer_economy_query")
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


def _query(values: dict[str, str], family: str) -> ObserverEconomyQuery:
    tick = _nonnegative(values, "tick", required=True)
    cutoff = _nonnegative(values, "publication_cutoff", required=True)
    window_index = _nonnegative(values, "window_index", required=True)
    limit = _nonnegative(values, "limit", required=False)
    selector = values.get("selector")
    if selector is not None and _SELECTOR_RE.fullmatch(selector) is None:
        raise bad_request(code="invalid_observer_economy_query")
    revision = values.get("revision")
    if revision is not None and _REVISION_RE.fullmatch(revision) is None:
        raise bad_request(code="invalid_observer_economy_query")
    cursor = values.get("cursor")
    if cursor is not None and not 1 <= len(cursor) <= 512:
        raise bad_request(code="invalid_observer_economy_query")
    if cursor is not None and revision is None:
        raise bad_request(code="invalid_observer_economy_query")
    assert tick is not None and cutoff is not None and window_index is not None
    return ObserverEconomyQuery(
        family=family,
        tick=int(tick),
        publication_cutoff=int(cutoff),
        window_index=int(window_index),
        selector=selector,
        cursor=cursor,
        revision=revision,
        limit=25 if limit is None else int(limit),
    )


@router.get(
    "/{run_id}/observer/economy/{family}",
    response_model=ObserverEconomyEnvelopeOut,
)
async def get_observer_economy(
    run_id: str,
    family: str,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
    service: ObserverEconomyReadService = Depends(get_observer_economy_service),
) -> object:
    started = time.perf_counter()
    if _RUN_RE.fullmatch(run_id) is None or family not in _FAMILIES:
        raise bad_request(code="invalid_observer_economy_query")
    require_http_capability(
        request, settings, capability=ApiCapability.SUBJECTIVE_DEBUG
    )
    values = _query_items(request)
    query = _query(values, family)
    if query.publication_cutoff < query.tick:
        raise bad_request(code="invalid_observer_economy_query")
    admission = _admission(request, settings)
    if not admission.try_acquire_read():
        _LOGGER.warning("observer_economy_overloaded route=family family=%s", family)
        raise bad_request(code="observer_overloaded")
    try:
        result = await service.read(run_id, query)
    finally:
        admission.release_read()
    response.headers["Cache-Control"] = "no-store"
    _LOGGER.info(
        "route_observer_economy",
        route_template="GET /v1/simulations/{run_id}/observer/economy/{family}",
        status=200,
        run_id=run_id,
        family=family,
        tick=query.tick,
        window_index=query.window_index,
        count=len(result.rows) + len(result.selectors),
        coverage=result.coverage,
        duration_ms=round((time.perf_counter() - started) * 1000, 3),
    )
    return result
