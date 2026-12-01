"""Authenticated read-only V4 representation route.

The route resolves a closed channel/family pair first, authorizes the exact
gate, rejects malformed selectors without echoing them, then performs one
bounded read. It never mutates a run or opens a durable writer.
"""

from __future__ import annotations

import re
import time
from typing import Final

from fastapi import APIRouter, Depends, Request, Response

from api.dependencies import get_observer_v4_service, get_settings
from api.errors import bad_request, not_found, service_unavailable
from api.observer_admission import ObserverAdmission
from api.observer_v4_schemas import ObserverV4ResponseOut
from api.observer_v4_service import ObserverV4Query, ObserverV4ReadService
from api.security import ApiCapability, require_http_capability
from infrastructure.logging import get_logger
from infrastructure.settings import Settings
from observer.v4_representations import (
    MAX_OBSERVER_V4_ROWS,
    ObserverV4Family,
    ObserverV4Gate,
    ObserverV4Pair,
    ObserverV4RepresentationChannel,
    RepresentationLookupError,
    observer_v4_pair,
)

router = APIRouter(prefix="/v1/simulations", tags=["observer-v4"])
_LOGGER = get_logger("api.routes.observer_v4")
_RUN_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_TOKEN_RE: Final[re.Pattern[str]] = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$"
)
_REVISION_RE: Final[re.Pattern[str]] = re.compile(r"^[a-f0-9]{64}$")
_KEY_RE: Final[re.Pattern[str]] = re.compile(r"^[\x21-\x7e]{1,256}$")
_ALLOWED_QUERY: Final[frozenset[str]] = frozenset(
    {
        "tick",
        "through_sequence",
        "limit",
        "revision",
        "after_key",
        "publication_id",
        "window_index",
    }
)


def _query_items(request: Request) -> dict[str, str]:
    values: dict[str, str] = {}
    for key, value in request.query_params.multi_items():
        if key not in _ALLOWED_QUERY or key in values:
            raise bad_request(code="invalid_observer_v4_query")
        values[key] = value
    return values


def _nonnegative_int(values: dict[str, str], name: str) -> int | None:
    raw = values.get(name)
    if raw is None:
        return None
    if not raw.isascii() or not raw.isdigit():
        raise bad_request(code="invalid_observer_v4_query")
    parsed = int(raw)
    if parsed < 0 or parsed > 2**31 - 1:
        raise bad_request(code="invalid_observer_v4_query")
    return parsed


async def _authorized_pair(channel: str, family: str) -> ObserverV4Pair:
    try:
        return observer_v4_pair(channel, family)
    except RepresentationLookupError:
        raise not_found(code="observer_v4_representation_unknown") from None


def _admission(request: Request, settings: Settings) -> ObserverAdmission:
    admission = getattr(request.app.state, "observer_v4_admission", None)
    if admission is None:
        admission = ObserverAdmission(
            max_sessions=settings.observer_max_stream_sessions,
            max_concurrent_reads=settings.observer_max_concurrent_reads,
        )
        request.app.state.observer_v4_admission = admission
    return admission


@router.get(
    "/{run_id}/observer/representations/{channel}/{family}",
    response_model=ObserverV4ResponseOut,
)
async def get_observer_representation(
    run_id: str,
    channel: str,
    family: str,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
    service: ObserverV4ReadService = Depends(get_observer_v4_service),
) -> object:
    started = time.perf_counter()
    pair = await _authorized_pair(channel, family)
    if _RUN_RE.fullmatch(run_id) is None:
        raise bad_request(code="invalid_observer_v4_query")
    capability = (
        ApiCapability.OBJECTIVE_INSPECTION
        if pair.gate is ObserverV4Gate.OBJECTIVE_INSPECTION
        else ApiCapability.SUBJECTIVE_DEBUG
    )
    require_http_capability(request, settings, capability=capability)
    values = _query_items(request)
    tick = _nonnegative_int(values, "tick")
    through_sequence = _nonnegative_int(values, "through_sequence")
    if through_sequence is not None and tick is None:
        raise bad_request(code="invalid_observer_v4_query")
    max_limit = min(MAX_OBSERVER_V4_ROWS, settings.api_max_page_size)
    limit = _nonnegative_int(values, "limit")
    if limit is None:
        limit = min(50, max_limit)
    if limit < 1 or limit > max_limit:
        raise bad_request(code="invalid_observer_v4_query")
    revision = values.get("revision")
    if revision is not None:
        if tick is None or _REVISION_RE.fullmatch(revision) is None:
            raise bad_request(code="invalid_observer_v4_query")
    after_key = values.get("after_key")
    if after_key is not None and (
        revision is None or _KEY_RE.fullmatch(after_key) is None
    ):
        raise bad_request(code="invalid_observer_v4_query")
    publication_id = values.get("publication_id")
    if publication_id is not None and (
        not pair.supports_publication or _TOKEN_RE.fullmatch(publication_id) is None
    ):
        raise bad_request(code="invalid_observer_v4_query")
    window_index = _nonnegative_int(values, "window_index")
    if window_index is not None:
        if (
            pair.family is not ObserverV4Family.TRADE
            or pair.channel is not ObserverV4RepresentationChannel.ANALYTICAL
            or tick is None
            or through_sequence is not None
            or 32 * (window_index + 1) > tick
        ):
            raise bad_request(code="invalid_observer_v4_query")
    admission = _admission(request, settings)
    if not admission.try_acquire_read():
        _LOGGER.warning(
            "observer_v4_overloaded route=representations family=%s channel=%s",
            pair.family.value,
            pair.channel.value,
        )
        raise service_unavailable(code="observer_overloaded")
    try:
        result = await service.read(
            run_id,
            pair,
            ObserverV4Query(
                tick=tick,
                through_sequence=through_sequence,
                limit=limit,
                revision=revision,
                after_key=after_key,
                publication_id=publication_id,
                window_index=window_index,
            ),
        )
    finally:
        admission.release_read()
    response.headers["Cache-Control"] = "no-store"
    _LOGGER.info(
        "route_observer_v4_representation",
        route_template=(
            "GET /v1/simulations/{run_id}/observer/representations/"
            "{channel}/{family}"
        ),
        status=200,
        run_id=run_id,
        channel=pair.channel.value,
        family=pair.family.value,
        resolved_tick=tick,
        duration_ms=round((time.perf_counter() - started) * 1000, 3),
        count=len(getattr(result, "rows", ())),
    )
    return result
