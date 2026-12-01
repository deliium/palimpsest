"""Read-only civilization-analytics HTTP routes.

Analytical candidates are researcher-facing constructs. Routes never expose
raw evidence, never publish, and never touch scientific state.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from typing import Literal, cast

from fastapi import APIRouter, Depends, Request, Response

from api.civilization_analytics_cursor import (
    CivilizationAnalyticsCursorCodec,
    CivilizationAnalyticsCursorError,
)
from api.civilization_analytics_schemas import (
    CivilizationAnalyticsCandidateOut,
    CivilizationAnalyticsCandidatesOut,
    CivilizationAnalyticsCoverageOut,
    CivilizationAnalyticsHistoryOut,
    CivilizationAnalyticsPanelOut,
    CivilizationAnalyticsSourceOut,
    CivilizationAnalyticsSummaryOut,
    CivilizationAnalyticsTransitionOut,
    CivilizationAnalyticsTransitionsOut,
    CivilizationAnalyticsWindowOut,
    CivilizationAnalyticsWindowsOut,
    CivilizationAnalyticsWitnessOut,
)
from api.dependencies import get_settings
from api.errors import bad_request, gone, not_found, service_unavailable
from api.security import ApiCapability, require_http_capability
from infrastructure.logging import get_logger
from infrastructure.settings import Settings
from simulation.civilization_analytics_models import (
    CivilizationAnalyticsSnapshot,
    CivilizationAnalyticsSnapshotRef,
    CivilizationSnapshotCandidate,
    CivilizationSnapshotCoverage,
    CivilizationSnapshotTransition,
    CivilizationSnapshotWindow,
)
from simulation.civilization_analytics_ports import (
    CivilizationAnalyticsPublicationError,
    CivilizationAnalyticsReader,
)

__all__ = ["router"]

router = APIRouter(
    prefix="/v1/simulations", tags=["civilization-analytics"]
)
_LOGGER = get_logger("api.routes.civilization_analytics")
_PURPOSE_WINDOWS = "civilization_analytics_windows"
_PURPOSE_CANDIDATES = "civilization_analytics_candidates"
_PURPOSE_HISTORY = "civilization_analytics_history"
_PURPOSE_TRANSITIONS = "civilization_analytics_transitions"
_MAX_TICK = 512
_MAX_LIMIT = 50
_DEFAULT_LIMIT = 25


def _authorize(request: Request, settings: Settings) -> None:
    require_http_capability(
        request, settings, capability=ApiCapability.SUBJECTIVE_DEBUG
    )


def _codec(request: Request) -> CivilizationAnalyticsCursorCodec:
    codec = getattr(request.app.state, "civilization_analytics_cursor_codec", None)
    if not isinstance(codec, CivilizationAnalyticsCursorCodec):
        raise service_unavailable(code="civilization_analytics_disabled")
    return codec


def _reader(request: Request) -> CivilizationAnalyticsReader:
    reader = getattr(request.app.state, "civilization_analytics_reader", None)
    if reader is None:
        raise service_unavailable(code="civilization_analytics_disabled")
    return cast(CivilizationAnalyticsReader, reader)


def _selectors(
    request: Request, allowed: frozenset[str]
) -> dict[str, str]:
    seen: dict[str, str] = {}
    for key, value in request.query_params.multi_items():
        if key not in allowed:
            raise bad_request(code="civilization_analytics_query_invalid")
        if key in seen:
            raise bad_request(code="civilization_analytics_query_invalid")
        seen[key] = value
    return seen


def _snapshot_digest(raw: str | None) -> str:
    if (
        raw is None
        or len(raw) != 64
        or any(ch not in "0123456789abcdef" for ch in raw)
    ):
        raise bad_request(code="civilization_analytics_snapshot_invalid")
    return raw


def _tick(raw: str | None, *, default: int | None) -> int | None:
    if raw is None:
        return default
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 3:
        raise bad_request(code="civilization_analytics_query_invalid")
    value = int(raw)
    if value > _MAX_TICK:
        raise bad_request(code="civilization_analytics_query_invalid")
    return value


def _limit(raw: str | None) -> int:
    if raw is None:
        return _DEFAULT_LIMIT
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 2:
        raise bad_request(code="civilization_analytics_query_invalid")
    value = int(raw)
    if not 1 <= value <= _MAX_LIMIT:
        raise bad_request(code="civilization_analytics_query_invalid")
    return value


def _region(raw: str | None, snapshot: CivilizationAnalyticsSnapshot) -> str | None:
    if raw is None:
        return None
    if raw not in snapshot.region_ids:
        raise bad_request(code="civilization_analytics_region_invalid")
    return raw


def _offset(
    raw: str | None,
    *,
    codec: CivilizationAnalyticsCursorCodec,
    purpose: str,
    run_id: str,
    snapshot: CivilizationAnalyticsSnapshot,
    fingerprint: str,
    limit: int,
) -> int:
    if raw is None:
        return 0
    try:
        cursor = codec.decode(raw, purpose=purpose)
    except CivilizationAnalyticsCursorError as exc:
        if exc.reason_code == "civilization_analytics_cursor_expired":
            raise gone(code=exc.reason_code) from exc
        raise bad_request(code=exc.reason_code) from exc
    if (
        cursor.run_id != run_id
        or cursor.snapshot_digest != _digest(snapshot)
        or cursor.query_fingerprint != fingerprint
        or cursor.limit != limit
    ):
        raise bad_request(code="civilization_analytics_cursor_invalid")
    return cursor.offset


def _digest(snapshot: CivilizationAnalyticsSnapshot) -> str:
    from simulation.civilization_analytics_codec import (
        civilization_analytics_snapshot_digest,
    )

    return civilization_analytics_snapshot_digest(snapshot)


def _load(
    reader: CivilizationAnalyticsReader,
    run_id: str,
    digest: str,
) -> tuple[CivilizationAnalyticsSnapshot, str]:
    try:
        snapshot = reader.load(
            CivilizationAnalyticsSnapshotRef(run_id=run_id, digest=digest)
        )
    except CivilizationAnalyticsPublicationError as exc:
        reason = exc.reason_code
        if "unreadable" in reason or "corrupt" in reason or "oversize" in reason:
            raise service_unavailable(code=reason) from exc
        raise service_unavailable(code="civilization_analytics_store_invalid") from exc
    if snapshot is None:
        raise not_found(code="civilization_analytics_snapshot_missing")
    if snapshot.run_id != run_id:
        raise not_found(code="civilization_analytics_snapshot_missing")
    actual = _digest(snapshot)
    if actual != digest:
        raise service_unavailable(code="civilization_analytics_store_invalid")
    return snapshot, actual


def _fingerprint(*parts: object) -> str:
    payload = "|".join(str(part) for part in parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _coverage(
    row: CivilizationSnapshotCoverage,
) -> CivilizationAnalyticsCoverageOut:
    return CivilizationAnalyticsCoverageOut(
        lane=row.lane,
        status=row.status,
        expected=row.expected,
        observed=row.observed,
        reason_code=row.reason_code,
    )


def _window(row: CivilizationSnapshotWindow) -> CivilizationAnalyticsWindowOut:
    return CivilizationAnalyticsWindowOut(
        window_index=row.window_index,
        tick_start=row.tick_start,
        tick_end=row.tick_end,
        status=row.status,
        coverage=tuple(_coverage(item) for item in row.coverage),
    )


def _candidate(row: CivilizationSnapshotCandidate) -> CivilizationAnalyticsCandidateOut:
    return CivilizationAnalyticsCandidateOut(
        civilization_id=row.civilization_id,
        window_index=row.window_index,
        window_start=row.window_start,
        window_end=row.window_end,
        annotation=row.annotation,
        region_ids=row.region_ids,
        panels=tuple(
            CivilizationAnalyticsPanelOut(
                region_id=panel.region_id,
                occupant_count=panel.occupant_count,
                cohort_counts=panel.cohort_counts,
                institution_count=panel.institution_count,
                institution_owner_denominator=panel.institution_owner_denominator,
                exchange_counts=panel.exchange_counts,
                exchange_receipt_denominator=panel.exchange_receipt_denominator,
                cultural_counts=panel.cultural_counts,
                cultural_owner_denominator=panel.cultural_owner_denominator,
            )
            for panel in row.panels
        ),
        proof_witness_ids=row.proof_witness_ids,
    )


def _transition(
    row: CivilizationSnapshotTransition,
) -> CivilizationAnalyticsTransitionOut:
    return CivilizationAnalyticsTransitionOut(
        transition_id=row.transition_id,
        source_id=row.source_id,
        target_id=row.target_id,
        source_window_start=row.source_window_start,
        target_window_start=row.target_window_start,
        labels=row.labels,
        added_region_ids=row.added_region_ids,
        removed_region_ids=row.removed_region_ids,
        shared_owner_count=row.shared_owner_count,
        previous_owner_count=row.previous_owner_count,
        current_owner_count=row.current_owner_count,
        institution_witness_id=row.institution_witness_id,
        cultural_witness_id=row.cultural_witness_id,
    )


def _page(
    items: Sequence[object], offset: int, limit: int
) -> tuple[list[object], bool]:
    window = list(items[offset : offset + limit])
    return window, offset + limit < len(items)


@router.get("/{run_id}/civilization-analytics")
def civilization_analytics_summary(
    run_id: str,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    _authorize(request, settings)
    reader = _reader(request)
    selectors = _selectors(request, frozenset({"snapshot"}))
    digest = _snapshot_digest(selectors.get("snapshot"))
    snapshot, actual = _load(reader, run_id, digest)
    payload = CivilizationAnalyticsSummaryOut(
        snapshot_digest=actual,
        run_id=snapshot.run_id,
        study_id=snapshot.study_id,
        policy_version=snapshot.policy_version,
        ticks_committed=snapshot.ticks_committed,
        region_ids=snapshot.region_ids,
        window_count=len(snapshot.windows),
        candidate_count=len(snapshot.candidates),
        transition_count=len(snapshot.transitions),
        source_manifest=tuple(
            CivilizationAnalyticsSourceOut(
                lane=row.lane,
                source_kind=row.source_kind,
                source_version=row.source_version,
                covered_start=row.covered_start,
                covered_end=row.covered_end,
                status=row.status,
                digest=row.digest,
                reason_code=row.reason_code,
            )
            for row in snapshot.source_manifest
        ),
    ).model_dump()
    _LOGGER.debug(
        "civilization_analytics_api route=summary run_id=%s windows=%s",
        run_id,
        len(snapshot.windows),
    )
    return payload


@router.get("/{run_id}/civilization-analytics/windows")
def civilization_analytics_windows(
    run_id: str,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    _authorize(request, settings)
    reader = _reader(request)
    codec = _codec(request)
    selectors = _selectors(
        request, frozenset({"snapshot", "through_tick", "limit", "cursor"})
    )
    digest = _snapshot_digest(selectors.get("snapshot"))
    snapshot, actual = _load(reader, run_id, digest)
    through_tick = _tick(selectors.get("through_tick"), default=None)
    limit = _limit(selectors.get("limit"))
    if through_tick is not None and through_tick > snapshot.ticks_committed:
        raise bad_request(code="civilization_analytics_query_invalid")
    fingerprint = _fingerprint("windows", through_tick, limit)
    offset = _offset(
        selectors.get("cursor"),
        codec=codec,
        purpose=_PURPOSE_WINDOWS,
        run_id=run_id,
        snapshot=snapshot,
        fingerprint=fingerprint,
        limit=limit,
    )
    rows = [
        row
        for row in snapshot.windows
        if through_tick is None or row.tick_end <= through_tick
    ]
    page, has_next = _page(rows, offset, limit)
    next_cursor = (
        codec.encode(
            purpose=_PURPOSE_WINDOWS,
            run_id=run_id,
            snapshot_digest=actual,
            offset=offset + limit,
            limit=limit,
            query_fingerprint=fingerprint,
        )
        if has_next
        else None
    )
    return CivilizationAnalyticsWindowsOut(
        snapshot_digest=actual,
        run_id=snapshot.run_id,
        study_id=snapshot.study_id,
        ticks_committed=snapshot.ticks_committed,
        through_tick=through_tick,
        limit=limit,
        offset=offset,
        items=tuple(_window(cast(CivilizationSnapshotWindow, row)) for row in page),
        next_cursor=next_cursor,
    ).model_dump()


@router.get("/{run_id}/civilization-analytics/candidates")
def civilization_analytics_candidates(
    run_id: str,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    _authorize(request, settings)
    reader = _reader(request)
    codec = _codec(request)
    selectors = _selectors(
        request,
        frozenset({"snapshot", "as_of_tick", "region_id", "limit", "cursor"}),
    )
    digest = _snapshot_digest(selectors.get("snapshot"))
    snapshot, actual = _load(reader, run_id, digest)
    as_of_tick = _tick(
        selectors.get("as_of_tick"), default=snapshot.ticks_committed
    )
    assert as_of_tick is not None
    if as_of_tick > snapshot.ticks_committed:
        raise bad_request(code="civilization_analytics_query_invalid")
    region = _region(selectors.get("region_id"), snapshot)
    limit = _limit(selectors.get("limit"))
    fingerprint = _fingerprint("candidates", as_of_tick, region, limit)
    offset = _offset(
        selectors.get("cursor"),
        codec=codec,
        purpose=_PURPOSE_CANDIDATES,
        run_id=run_id,
        snapshot=snapshot,
        fingerprint=fingerprint,
        limit=limit,
    )
    eligible = [row for row in snapshot.windows if row.tick_end <= as_of_tick]
    if not eligible:
        status: Literal["before_first_window", "insufficient_coverage", "selected"] = (
            "before_first_window"
        )
        selected = None
        rows: list[CivilizationSnapshotCandidate] = []
    else:
        selected = eligible[-1]
        if selected.status == "insufficient_coverage":
            status = "insufficient_coverage"
            rows = []
        else:
            status = "selected"
            rows = [
                row
                for row in snapshot.candidates
                if row.window_index == selected.window_index
                and (region is None or region in row.region_ids)
            ]
    rows.sort(key=lambda row: row.civilization_id)
    page, has_next = _page(rows, offset, limit)
    next_cursor = (
        codec.encode(
            purpose=_PURPOSE_CANDIDATES,
            run_id=run_id,
            snapshot_digest=actual,
            offset=offset + limit,
            limit=limit,
            query_fingerprint=fingerprint,
        )
        if has_next
        else None
    )
    return CivilizationAnalyticsCandidatesOut(
        snapshot_digest=actual,
        run_id=snapshot.run_id,
        study_id=snapshot.study_id,
        as_of_tick=as_of_tick,
        selection_status=status,
        window_index=selected.window_index if selected else None,
        region_id=region,
        limit=limit,
        offset=offset,
        items=tuple(
            _candidate(cast(CivilizationSnapshotCandidate, row)) for row in page
        ),
        next_cursor=next_cursor,
    ).model_dump()


@router.get("/{run_id}/civilization-analytics/candidates/{civilization_id}/history")
def civilization_analytics_history(
    run_id: str,
    civilization_id: str,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    _authorize(request, settings)
    reader = _reader(request)
    codec = _codec(request)
    selectors = _selectors(
        request, frozenset({"snapshot", "through_tick", "limit", "cursor"})
    )
    digest = _snapshot_digest(selectors.get("snapshot"))
    snapshot, actual = _load(reader, run_id, digest)
    if not any(row.civilization_id == civilization_id for row in snapshot.candidates):
        raise not_found(code="civilization_analytics_candidate_missing")
    through_tick = _tick(selectors.get("through_tick"), default=None)
    limit = _limit(selectors.get("limit"))
    if through_tick is not None and through_tick > snapshot.ticks_committed:
        raise bad_request(code="civilization_analytics_query_invalid")
    fingerprint = _fingerprint("history", civilization_id, through_tick, limit)
    offset = _offset(
        selectors.get("cursor"),
        codec=codec,
        purpose=_PURPOSE_HISTORY,
        run_id=run_id,
        snapshot=snapshot,
        fingerprint=fingerprint,
        limit=limit,
    )
    rows = [
        row
        for row in snapshot.candidates
        if row.civilization_id == civilization_id
        and (through_tick is None or row.window_start <= through_tick)
    ]
    rows.sort(key=lambda row: row.window_start)
    page, has_next = _page(rows, offset, limit)
    next_cursor = (
        codec.encode(
            purpose=_PURPOSE_HISTORY,
            run_id=run_id,
            snapshot_digest=actual,
            offset=offset + limit,
            limit=limit,
            query_fingerprint=fingerprint,
        )
        if has_next
        else None
    )
    return CivilizationAnalyticsHistoryOut(
        snapshot_digest=actual,
        run_id=snapshot.run_id,
        civilization_id=civilization_id,
        through_tick=through_tick,
        limit=limit,
        offset=offset,
        items=tuple(
            _candidate(cast(CivilizationSnapshotCandidate, row)) for row in page
        ),
        next_cursor=next_cursor,
    ).model_dump()


@router.get("/{run_id}/civilization-analytics/transitions")
def civilization_analytics_transitions(
    run_id: str,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    _authorize(request, settings)
    reader = _reader(request)
    codec = _codec(request)
    selectors = _selectors(
        request,
        frozenset(
            {
                "snapshot",
                "civilization_id",
                "through_tick",
                "target_window_start",
                "limit",
                "cursor",
            }
        ),
    )
    digest = _snapshot_digest(selectors.get("snapshot"))
    snapshot, actual = _load(reader, run_id, digest)
    civilization_id = selectors.get("civilization_id")
    through_tick = _tick(selectors.get("through_tick"), default=None)
    target_window_start = _tick(
        selectors.get("target_window_start"), default=None
    )
    limit = _limit(selectors.get("limit"))
    if through_tick is not None and through_tick > snapshot.ticks_committed:
        raise bad_request(code="civilization_analytics_query_invalid")
    if target_window_start is not None:
        if (
            target_window_start % 32 != 0
            or target_window_start > snapshot.ticks_committed
            or (
                through_tick is not None
                and target_window_start > through_tick
            )
        ):
            raise bad_request(code="civilization_analytics_query_invalid")
    fingerprint_args: list[object] = [
        "transitions",
        civilization_id,
        through_tick,
        limit,
    ]
    if target_window_start is not None:
        fingerprint_args.append(target_window_start)
    fingerprint = _fingerprint(*fingerprint_args)
    offset = _offset(
        selectors.get("cursor"),
        codec=codec,
        purpose=_PURPOSE_TRANSITIONS,
        run_id=run_id,
        snapshot=snapshot,
        fingerprint=fingerprint,
        limit=limit,
    )
    rows = [
        row
        for row in snapshot.transitions
        if (through_tick is None or row.target_window_start <= through_tick)
        and (
            target_window_start is None
            or row.target_window_start == target_window_start
        )
        and (
            civilization_id is None
            or row.source_id == civilization_id
            or row.target_id == civilization_id
        )
    ]
    rows.sort(
        key=lambda row: (row.target_window_start, row.source_id, row.target_id)
    )
    page, has_next = _page(rows, offset, limit)
    next_cursor = (
        codec.encode(
            purpose=_PURPOSE_TRANSITIONS,
            run_id=run_id,
            snapshot_digest=actual,
            offset=offset + limit,
            limit=limit,
            query_fingerprint=fingerprint,
        )
        if has_next
        else None
    )
    return CivilizationAnalyticsTransitionsOut(
        snapshot_digest=actual,
        run_id=snapshot.run_id,
        civilization_id=civilization_id,
        through_tick=through_tick,
        limit=limit,
        offset=offset,
        items=tuple(
            _transition(cast(CivilizationSnapshotTransition, row)) for row in page
        ),
        next_cursor=next_cursor,
    ).model_dump()


@router.get("/{run_id}/civilization-analytics/witnesses/{witness_id}")
def civilization_analytics_witness(
    run_id: str,
    witness_id: str,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    _authorize(request, settings)
    reader = _reader(request)
    selectors = _selectors(request, frozenset({"snapshot"}))
    digest = _snapshot_digest(selectors.get("snapshot"))
    snapshot, _ = _load(reader, run_id, digest)
    for row in snapshot.witnesses:
        if row.witness_id == witness_id:
            return CivilizationAnalyticsWitnessOut(
                witness_id=row.witness_id,
                lane=row.lane,
                carrier_kind=row.carrier_kind,
                window_start=row.window_start,
                window_end=row.window_end,
                region_ids=row.region_ids,
            ).model_dump()
    raise not_found(code="civilization_analytics_witness_missing")
