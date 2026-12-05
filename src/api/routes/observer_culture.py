"""Authenticated read-only culture-and-knowledge observer route."""

from __future__ import annotations

import re
import time
from typing import Final

from fastapi import APIRouter, Depends, Request, Response

from api.dependencies import get_settings
from api.errors import bad_request, service_unavailable
from api.observer_admission import ObserverAdmission
from api.observer_culture_service import (
    ObserverCultureQuery,
    ObserverCultureReadService,
)
from api.security import ApiCapability, require_http_capability
from infrastructure.logging import get_logger
from infrastructure.settings import Settings
from simulation.observer_culture_knowledge import (
    CultureKnowledgeFamily,
    CultureKnowledgeSection,
    CultureKnowledgeView,
)

router = APIRouter(prefix="/v1/simulations", tags=["observer-culture"])
_LOGGER = get_logger("api.routes.observer_culture")
_RUN_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_REVISION_RE: Final[re.Pattern[str]] = re.compile(r"^[a-f0-9]{64}$")
_TRAIT_RE: Final[re.Pattern[str]] = re.compile(r"^trait:[a-z][a-z0-9_]*:[a-f0-9]{64}$")
_KEYS: Final[frozenset[str]] = frozenset(
    {
        "section",
        "family",
        "view",
        "owner_id",
        "boundary",
        "trait_id",
        "revision",
        "limit",
        "cursor",
    }
)


def _items(request: Request) -> dict[str, str]:
    values: dict[str, str] = {}
    for key, value in request.query_params.multi_items():
        if key not in _KEYS or key in values:
            raise bad_request(code="invalid_observer_culture_query")
        if not key.isascii() or not value.isascii():
            raise bad_request(code="invalid_observer_culture_query")
        values[key] = value
    return values


def _positive(values: dict[str, str], name: str, *, required: bool) -> int | None:
    raw = values.get(name)
    if raw is None:
        if required:
            raise bad_request(code="invalid_observer_culture_query")
        return None
    if not raw.isdigit():
        raise bad_request(code="invalid_observer_culture_query")
    parsed = int(raw)
    if parsed < 1 or parsed > 2**31 - 1:
        raise bad_request(code="invalid_observer_culture_query")
    return parsed


def _service(request: Request) -> ObserverCultureReadService:
    service = getattr(request.app.state, "observer_culture_knowledge_service", None)
    if service is None:
        raise service_unavailable(code="observer_culture_disabled")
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


def _query(values: dict[str, str]) -> ObserverCultureQuery:
    try:
        section = CultureKnowledgeSection(values["section"])
        family = CultureKnowledgeFamily(values["family"])
        view = CultureKnowledgeView(values["view"])
    except (KeyError, ValueError):
        raise bad_request(code="invalid_observer_culture_query") from None
    owner_id = values.get("owner_id") or None
    trait_id = values.get("trait_id") or None
    revision = values.get("revision") or None
    cursor = values.get("cursor") or None
    if (view is CultureKnowledgeView.AGENT) != (owner_id is not None):
        raise bad_request(code="invalid_observer_culture_query")
    if owner_id is not None and (not owner_id or len(owner_id) > 512):
        raise bad_request(code="invalid_observer_culture_query")
    if revision is not None and _REVISION_RE.fullmatch(revision) is None:
        raise bad_request(code="invalid_observer_culture_query")
    if cursor is not None:
        if len(cursor) > 4096:
            raise bad_request(code="invalid_observer_culture_query")
        if revision is None:
            raise bad_request(code="invalid_observer_culture_query")
    boundary = _positive(
        values,
        "boundary",
        required=section
        in {
            CultureKnowledgeSection.TRAITS,
            CultureKnowledgeSection.DISTRIBUTION,
            CultureKnowledgeSection.LINEAGE,
        },
    )
    if section is CultureKnowledgeSection.BOUNDARIES:
        if boundary is not None or trait_id is not None:
            raise bad_request(code="invalid_observer_culture_query")
    elif section is CultureKnowledgeSection.TRAITS:
        if trait_id is not None:
            raise bad_request(code="invalid_observer_culture_query")
    else:
        if trait_id is None or _TRAIT_RE.fullmatch(trait_id) is None:
            raise bad_request(code="invalid_observer_culture_query")
        if revision is None:
            raise bad_request(code="invalid_observer_culture_query")
    limit = _positive(values, "limit", required=False) or 25
    if limit > 25:
        raise bad_request(code="invalid_observer_culture_query")
    return ObserverCultureQuery(
        section=section,
        family=family,
        view=view,
        owner_id=owner_id,
        boundary=boundary,
        trait_id=trait_id,
        revision=revision,
        limit=limit,
        cursor=cursor,
    )


@router.get("/{run_id}/observer/culture-knowledge")
async def get_observer_culture_knowledge(
    run_id: str,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> Response:
    started = time.perf_counter()
    if _RUN_RE.fullmatch(run_id) is None:
        raise bad_request(code="invalid_observer_culture_query")
    values = _items(request)
    query = _query(values)
    capability = (
        ApiCapability.OBJECTIVE_INSPECTION
        if query.view is CultureKnowledgeView.OBJECTIVE
        else ApiCapability.SUBJECTIVE_DEBUG
    )
    require_http_capability(request, settings, capability=capability)
    service = _service(request)
    admission = _admission(request, settings)
    if not admission.try_acquire_read():
        raise bad_request(code="observer_overloaded")
    try:
        page = await service.read(run_id, query)
    finally:
        admission.release_read()
    body = page.render()
    _LOGGER.info(
        "route_observer_culture",
        route_template="GET /v1/simulations/{run_id}/observer/culture-knowledge",
        status=200,
        run_id=run_id,
        family=query.family.value,
        view=query.view.value,
        section=query.section.value,
        boundary=query.boundary,
        count=len(page.rows),
        duration_ms=round((time.perf_counter() - started) * 1000, 3),
    )
    return Response(
        content=body,
        media_type="application/json",
        headers={"Cache-Control": "no-store"},
    )
