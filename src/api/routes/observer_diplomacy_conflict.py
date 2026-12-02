"""Authenticated read-only diplomacy/conflict evidence and lineage routes."""

from __future__ import annotations

import re
import time
from typing import Final

from fastapi import APIRouter, Depends, Request, Response

from api.dependencies import get_observer_diplomacy_conflict_service, get_settings
from api.errors import bad_request, not_found
from api.observer_admission import ObserverAdmission
from api.observer_diplomacy_conflict_schemas import (
    ObserverDiplomacyConflictEnvelopeOut,
    ObserverDiplomacyConflictLineageOut,
)
from api.observer_diplomacy_conflict_service import (
    ObserverDiplomacyConflictQuery,
    ObserverDiplomacyConflictReadService,
)
from api.security import ApiCapability, require_http_capability
from infrastructure.logging import get_logger
from infrastructure.settings import Settings
from observer.diplomacy_conflict import (
    MAX_OBSERVER_DIPLOMACY_CONFLICT_ROWS,
    ObserverDiplomacyConflictFamilySpec,
    ObserverDiplomacyConflictGate,
    ObserverDiplomacyConflictLookupError,
    observer_diplomacy_conflict_family,
)

router = APIRouter(prefix="/v1/simulations", tags=["observer-diplomacy-conflict"])
_LOGGER = get_logger("api.routes.observer_diplomacy_conflict")
_RUN_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_KEY_RE: Final[re.Pattern[str]] = re.compile(r"^[\x21-\x7e]{1,128}$")
_REVISION_RE: Final[re.Pattern[str]] = re.compile(r"^[a-f0-9]{64}$")
_ALLOWED_QUERY: Final[frozenset[str]] = frozenset(
    {"family", "tick", "through_sequence", "cursor", "revision", "limit"}
)


def _query_items(request: Request) -> dict[str, str]:
    values: dict[str, str] = {}
    for key, value in request.query_params.multi_items():
        if key not in _ALLOWED_QUERY or key in values:
            raise bad_request(code="invalid_observer_diplomacy_query")
        values[key] = value
    return values


def _nonnegative_int(values: dict[str, str], name: str) -> int | None:
    raw = values.get(name)
    if raw is None:
        return None
    if not raw.isascii() or not raw.isdigit():
        raise bad_request(code="invalid_observer_diplomacy_query")
    parsed = int(raw)
    if parsed < 0 or parsed > 2**31 - 1:
        raise bad_request(code="invalid_observer_diplomacy_query")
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


def _family(family: str) -> ObserverDiplomacyConflictFamilySpec:
    try:
        return observer_diplomacy_conflict_family(family)
    except ObserverDiplomacyConflictLookupError:
        raise not_found(code="observer_diplomacy_conflict_unknown") from None


def _query(
    values: dict[str, str], *, require_revision: bool
) -> ObserverDiplomacyConflictQuery:
    tick = _nonnegative_int(values, "tick")
    if tick is None:
        raise bad_request(code="invalid_observer_diplomacy_query")
    through_sequence = _nonnegative_int(values, "through_sequence")
    limit = _nonnegative_int(values, "limit")
    if limit is None:
        limit = MAX_OBSERVER_DIPLOMACY_CONFLICT_ROWS
    if limit < 1 or limit > MAX_OBSERVER_DIPLOMACY_CONFLICT_ROWS:
        raise bad_request(code="invalid_observer_diplomacy_query")
    revision = values.get("revision")
    if revision is not None and _REVISION_RE.fullmatch(revision) is None:
        raise bad_request(code="invalid_observer_diplomacy_query")
    if require_revision and revision is None:
        raise bad_request(code="invalid_observer_diplomacy_query")
    cursor = values.get("cursor")
    if cursor is not None and not 1 <= len(cursor) <= 512:
        raise bad_request(code="invalid_observer_diplomacy_query")
    return ObserverDiplomacyConflictQuery(
        tick=tick,
        through_sequence=through_sequence,
        cursor=cursor,
        revision=revision,
        limit=limit,
    )


@router.get(
    "/{run_id}/observer/diplomacy-conflict",
    response_model=ObserverDiplomacyConflictEnvelopeOut,
)
async def get_observer_diplomacy_conflict(
    run_id: str,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
    service: ObserverDiplomacyConflictReadService = Depends(
        get_observer_diplomacy_conflict_service
    ),
) -> object:
    started = time.perf_counter()
    if _RUN_RE.fullmatch(run_id) is None:
        raise bad_request(code="invalid_observer_diplomacy_query")
    values = _query_items(request)
    family = _family(values.get("family", ""))
    capability = (
        ApiCapability.OBJECTIVE_INSPECTION
        if family.gate is ObserverDiplomacyConflictGate.OBJECTIVE_INSPECTION
        else ApiCapability.SUBJECTIVE_DEBUG
    )
    require_http_capability(request, settings, capability=capability)
    query = _query(values, require_revision=False)
    admission = _admission(request, settings)
    if not admission.try_acquire_read():
        _LOGGER.warning(
            "observer_diplomacy_conflict_overloaded route=overview family=%s",
            family.family.value,
        )
        raise bad_request(code="observer_overloaded")
    try:
        result = await service.read(run_id, family, query)
    finally:
        admission.release_read()
    response.headers["Cache-Control"] = "no-store"
    _LOGGER.info(
        "route_observer_diplomacy_conflict",
        route_template="GET /v1/simulations/{run_id}/observer/diplomacy-conflict",
        status=200,
        run_id=run_id,
        family=family.family.value,
        resolved_tick=query.tick,
        count=len(result.items),
        duration_ms=round((time.perf_counter() - started) * 1000, 3),
    )
    return result


@router.get(
    "/{run_id}/observer/diplomacy-conflict/{family}/{row_id}/lineage",
    response_model=ObserverDiplomacyConflictLineageOut,
)
async def get_observer_diplomacy_conflict_lineage(
    run_id: str,
    family: str,
    row_id: str,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
    service: ObserverDiplomacyConflictReadService = Depends(
        get_observer_diplomacy_conflict_service
    ),
) -> object:
    started = time.perf_counter()
    if _RUN_RE.fullmatch(run_id) is None or _KEY_RE.fullmatch(row_id) is None:
        raise bad_request(code="invalid_observer_diplomacy_query")
    spec = _family(family)
    capability = (
        ApiCapability.OBJECTIVE_INSPECTION
        if spec.gate is ObserverDiplomacyConflictGate.OBJECTIVE_INSPECTION
        else ApiCapability.SUBJECTIVE_DEBUG
    )
    require_http_capability(request, settings, capability=capability)
    values = _query_items(request)
    query = _query(values, require_revision=True)
    admission = _admission(request, settings)
    if not admission.try_acquire_read():
        _LOGGER.warning(
            "observer_diplomacy_conflict_overloaded route=lineage family=%s",
            spec.family.value,
        )
        raise bad_request(code="observer_overloaded")
    try:
        result = await service.read_lineage(run_id, spec, row_id, query)
    finally:
        admission.release_read()
    response.headers["Cache-Control"] = "no-store"
    _LOGGER.info(
        "route_observer_diplomacy_conflict_lineage",
        route_template=(
            "GET /v1/simulations/{run_id}/observer/diplomacy-conflict/"
            "{family}/{row_id}/lineage"
        ),
        status=200,
        run_id=run_id,
        family=spec.family.value,
        resolved_tick=query.tick,
        count=len(result.links),
        unavailable=result.unavailable_link_count,
        duration_ms=round((time.perf_counter() - started) * 1000, 3),
    )
    return result
