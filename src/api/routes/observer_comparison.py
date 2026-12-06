"""Authenticated read-only observer comparison route."""

from __future__ import annotations

import re
import time
from typing import Final

from fastapi import APIRouter, Depends, Request, Response

from api.dependencies import get_settings
from api.errors import bad_request, service_unavailable
from api.observer_admission import ObserverAdmission
from api.observer_comparison_service import (
    ObserverComparisonQuery,
    ObserverComparisonReadService,
)
from api.security import ApiCapability, require_http_capability
from infrastructure.logging import get_logger
from infrastructure.settings import Settings
from simulation.observer_comparison import ComparisonFamily, ComparisonView

router = APIRouter(prefix="/v1/simulations", tags=["observer-comparison"])
_LOGGER = get_logger("api.routes.observer_comparison")
_RUN_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_REVISION_RE: Final[re.Pattern[str]] = re.compile(r"^[a-f0-9]{64}$")
_STRATUM_RE: Final[re.Pattern[str]] = re.compile(
    r"^[A-Za-z0-9._:-]{1,96}/[A-Za-z0-9._:%-]{1,96}$"
)
_KEYS: Final[frozenset[str]] = frozenset(
    {
        "view",
        "revision",
        "scope",
        "family",
        "indicator",
        "start",
        "end",
        "stratum",
        "shock",
        "cursor",
    }
)


def _items(request: Request) -> dict[str, str]:
    values: dict[str, str] = {}
    for key, value in request.query_params.multi_items():
        if key not in _KEYS or key in values:
            raise bad_request(code="invalid_observer_comparison_query")
        if not key.isascii() or not value.isascii():
            raise bad_request(code="invalid_observer_comparison_query")
        values[key] = value
    return values


def _tick(values: dict[str, str], name: str) -> int:
    raw = values.get(name)
    if raw is None or not raw.isdigit():
        raise bad_request(code="invalid_observer_comparison_query")
    parsed = int(raw)
    if parsed < 0 or parsed > 2**31 - 1:
        raise bad_request(code="invalid_observer_comparison_query")
    return parsed


def _service(request: Request) -> ObserverComparisonReadService:
    service = getattr(request.app.state, "observer_comparison_service", None)
    if service is None:
        raise service_unavailable(code="observer_comparison_disabled")
    return service  # type: ignore[no-any-return]


def _admission(request: Request, settings: Settings) -> ObserverAdmission:
    admission = getattr(request.app.state, "observer_v4_admission", None)
    if admission is None:
        admission = ObserverAdmission(
            max_sessions=settings.observer_max_stream_sessions,
            max_concurrent_reads=settings.observer_max_concurrent_reads,
        )
        request.app.state.observer_v4_admission = admission
    return admission


def _query(values: dict[str, str]) -> ObserverComparisonQuery:
    try:
        view = ComparisonView(values["view"])
    except (KeyError, ValueError):
        raise bad_request(code="invalid_observer_comparison_query") from None
    revision = values.get("revision") or None
    if revision is not None and _REVISION_RE.fullmatch(revision) is None:
        raise bad_request(code="invalid_observer_comparison_query")
    cursor = values.get("cursor") or None
    if cursor is not None and len(cursor) > 4096:
        raise bad_request(code="invalid_observer_comparison_query")
    scope = values.get("scope") or None
    family_raw = values.get("family") or None
    indicator = values.get("indicator") or None
    stratum = values.get("stratum") or None
    shock = values.get("shock") or None
    series_keys = {
        "scope": scope,
        "family": family_raw,
        "indicator": indicator,
        "start": values.get("start"),
        "end": values.get("end"),
        "stratum": stratum,
        "shock": shock,
        "cursor": cursor,
    }
    if all(value is None for value in series_keys.values()):
        return ObserverComparisonQuery(view=view, revision=revision)
    if (
        scope is None
        or family_raw is None
        or indicator is None
        or values.get("start") is None
        or values.get("end") is None
    ):
        raise bad_request(code="invalid_observer_comparison_query")
    if revision is None:
        raise bad_request(code="invalid_observer_comparison_query")
    if len(scope) > 256:
        raise bad_request(code="invalid_observer_comparison_query")
    if view is ComparisonView.OBJECTIVE and not scope.startswith("run:"):
        raise bad_request(code="invalid_observer_comparison_query")
    try:
        family = ComparisonFamily(family_raw)
    except ValueError:
        raise bad_request(code="invalid_observer_comparison_query") from None
    if len(indicator) > 96:
        raise bad_request(code="invalid_observer_comparison_query")
    if stratum is not None:
        if _STRATUM_RE.fullmatch(stratum) is None:
            raise bad_request(code="invalid_observer_comparison_query")
    if shock is not None and (not shock or len(shock) > 128):
        raise bad_request(code="invalid_observer_comparison_query")
    start = _tick(values, "start")
    end = _tick(values, "end")
    if end <= start or end - start > 4_096:
        raise bad_request(code="invalid_observer_comparison_query")
    return ObserverComparisonQuery(
        view=view,
        revision=revision,
        scope=scope,
        family=family,
        indicator=indicator,
        start=start,
        end=end,
        stratum=stratum,
        shock=shock,
        cursor=cursor,
    )


@router.get("/{run_id}/observer/comparison")
async def get_observer_comparison(
    run_id: str,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> Response:
    started = time.perf_counter()
    if _RUN_RE.fullmatch(run_id) is None:
        raise bad_request(code="invalid_observer_comparison_query")
    values = _items(request)
    query = _query(values)
    capability = (
        ApiCapability.OBJECTIVE_INSPECTION
        if query.view is ComparisonView.OBJECTIVE
        else ApiCapability.SUBJECTIVE_DEBUG
    )
    require_http_capability(request, settings, capability=capability)
    service = _service(request)
    admission = _admission(request, settings)
    if not admission.try_acquire_read():
        raise bad_request(code="observer_overloaded")
    try:
        page = service.read(run_id, query)
    finally:
        admission.release_read()
    body = page.render()
    _LOGGER.info(
        "route_observer_comparison",
        route_template="GET /v1/simulations/{run_id}/observer/comparison",
        status=200,
        run_id=run_id,
        view=query.view.value,
        catalogue=query.catalogue,
        family=None if query.family is None else query.family.value,
        indicator=query.indicator,
        count=len(page.rows),
        duration_ms=round((time.perf_counter() - started) * 1000, 3),
    )
    return Response(
        content=body,
        media_type="application/json",
        headers={"Cache-Control": "no-store"},
    )
