"""Authenticated read-only institution-explorer routes."""

from __future__ import annotations

import re
import time
from typing import Final

from fastapi import APIRouter, Depends, Request, Response

from api.dependencies import get_settings
from api.errors import bad_request, service_unavailable
from api.observer_admission import ObserverAdmission
from api.observer_institutions_service import (
    ObserverInstitutionsOccurrenceQuery,
    ObserverInstitutionsQuery,
    ObserverInstitutionsReadService,
)
from api.security import ApiCapability, require_http_capability
from infrastructure.logging import get_logger
from infrastructure.settings import Settings

router = APIRouter(prefix="/v1/simulations", tags=["observer-institutions"])
_LOGGER = get_logger("api.routes.observer_institutions")
_RUN_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_REVISION_RE: Final[re.Pattern[str]] = re.compile(r"^[a-f0-9]{64}$")
_ROW_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_FAMILIES: Final[frozenset[str]] = frozenset(
    {
        "boundaries",
        "organizations",
        "membership",
        "roles",
        "resources",
        "procedures",
        "decisions",
        "lineage",
        "disputes_rules",
        "agreements",
        "timeline",
    }
)
_LANES: Final[frozenset[str]] = frozenset(
    {
        "membership",
        "roles",
        "resources",
        "procedures",
        "decisions",
        "lineage",
        "disputes_rules",
        "agreements",
    }
)
_PAGE_KEYS: Final[frozenset[str]] = frozenset(
    {"family", "boundary", "organization_id", "lane", "revision", "limit", "cursor"}
)
_OCCURRENCE_KEYS: Final[frozenset[str]] = frozenset({"boundary", "revision"})


def _items(request: Request, allowed: frozenset[str]) -> dict[str, str]:
    values: dict[str, str] = {}
    for key, value in request.query_params.multi_items():
        if key not in allowed or key in values:
            raise bad_request(code="invalid_observer_institutions_query")
        values[key] = value
    return values


def _nonnegative(
    values: dict[str, str], name: str, *, required: bool
) -> int | None:
    raw = values.get(name)
    if raw is None:
        if required:
            raise bad_request(code="invalid_observer_institutions_query")
        return None
    if not raw.isascii() or not raw.isdigit():
        raise bad_request(code="invalid_observer_institutions_query")
    parsed = int(raw)
    if parsed < 0 or parsed > 2**31 - 1:
        raise bad_request(code="invalid_observer_institutions_query")
    return parsed


def _service(request: Request) -> ObserverInstitutionsReadService:
    service = getattr(request.app.state, "observer_institutions_service", None)
    if service is None:
        raise service_unavailable(code="observer_institutions_disabled")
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


def _page_query(values: dict[str, str]) -> ObserverInstitutionsQuery:
    family = values.get("family")
    if family is None or family not in _FAMILIES:
        raise bad_request(code="invalid_observer_institutions_query")
    organization_id = values.get("organization_id")
    lane = values.get("lane")
    revision = values.get("revision")
    cursor = values.get("cursor")
    if revision is not None and _REVISION_RE.fullmatch(revision) is None:
        raise bad_request(code="invalid_observer_institutions_query")
    if cursor is not None and (not cursor.isascii() or len(cursor) > 4096):
        raise bad_request(code="invalid_observer_institutions_query")
    if lane is not None and lane not in _LANES:
        raise bad_request(code="invalid_observer_institutions_query")
    boundary = _nonnegative(values, "boundary", required=family != "boundaries")
    limit = _nonnegative(values, "limit", required=False)
    if family == "boundaries":
        if (
            organization_id is not None
            or lane is not None
            or revision is not None
        ):
            raise bad_request(code="invalid_observer_institutions_query")
        boundary = 0
    elif family == "organizations":
        if organization_id is not None or lane is not None:
            raise bad_request(code="invalid_observer_institutions_query")
    else:
        if organization_id is None or _ROW_RE.fullmatch(organization_id) is None:
            raise bad_request(code="invalid_observer_institutions_query")
        if revision is None:
            raise bad_request(code="invalid_observer_institutions_query")
        if family != "timeline" and lane is not None:
            raise bad_request(code="invalid_observer_institutions_query")
    assert boundary is not None
    return ObserverInstitutionsQuery(
        family=family,
        boundary=int(boundary),
        organization_id=organization_id,
        lane=lane,
        revision=revision,
        limit=25 if limit is None else int(limit),
        cursor=cursor,
    )


@router.get("/{run_id}/observer/institutions")
async def get_observer_institutions(
    run_id: str,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> object:
    started = time.perf_counter()
    if _RUN_RE.fullmatch(run_id) is None:
        raise bad_request(code="invalid_observer_institutions_query")
    require_http_capability(
        request, settings, capability=ApiCapability.SUBJECTIVE_DEBUG
    )
    service = _service(request)
    query = _page_query(_items(request, _PAGE_KEYS))
    admission = _admission(request, settings)
    if not admission.try_acquire_read():
        raise bad_request(code="observer_overloaded")
    try:
        result = await service.read(run_id, query)
    finally:
        admission.release_read()
    response.headers["Cache-Control"] = "no-store"
    _LOGGER.info(
        "route_observer_institutions",
        route_template="GET /v1/simulations/{run_id}/observer/institutions",
        status=200,
        run_id=run_id,
        family=query.family,
        boundary=query.boundary,
        organization=query.organization_id is not None,
        count=len(result.rows),
        availability=result.availability,
        duration_ms=round((time.perf_counter() - started) * 1000, 3),
    )
    return result


@router.get(
    "/{run_id}/observer/institutions/{organization_id}/occurrences/{row_id}"
)
async def get_observer_institution_occurrence(
    run_id: str,
    organization_id: str,
    row_id: str,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> object:
    started = time.perf_counter()
    if (
        _RUN_RE.fullmatch(run_id) is None
        or _ROW_RE.fullmatch(organization_id) is None
        or _ROW_RE.fullmatch(row_id) is None
    ):
        raise bad_request(code="invalid_observer_institutions_query")
    require_http_capability(
        request, settings, capability=ApiCapability.SUBJECTIVE_DEBUG
    )
    service = _service(request)
    values = _items(request, _OCCURRENCE_KEYS)
    boundary = _nonnegative(values, "boundary", required=True)
    revision = values.get("revision")
    if revision is None or _REVISION_RE.fullmatch(revision) is None:
        raise bad_request(code="invalid_observer_institutions_query")
    assert boundary is not None
    admission = _admission(request, settings)
    if not admission.try_acquire_read():
        raise bad_request(code="observer_overloaded")
    try:
        result = await service.read_occurrence(
            run_id,
            ObserverInstitutionsOccurrenceQuery(
                boundary=int(boundary),
                revision=revision,
                organization_id=organization_id,
                row_id=row_id,
            ),
        )
    finally:
        admission.release_read()
    response.headers["Cache-Control"] = "no-store"
    _LOGGER.info(
        "route_observer_institution_occurrence",
        route_template=(
            "GET /v1/simulations/{run_id}/observer/institutions/"
            "{organization_id}/occurrences/{row_id}"
        ),
        status=200,
        run_id=run_id,
        availability=result.availability,
        duration_ms=round((time.perf_counter() - started) * 1000, 3),
    )
    return result
