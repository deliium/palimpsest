"""Verified, bounded, revision-pinned reads for ``observer-economy-v1``."""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from dataclasses import dataclass
from typing import Final

from api.errors import bad_request, conflict, service_unavailable
from api.observer_economy_cursor import (
    ObserverEconomyCursorCodec,
    ObserverEconomyCursorError,
)
from api.observer_economy_schemas import (
    ObserverEconomyCatalogEntryOut,
    ObserverEconomyEnvelopeOut,
)
from infrastructure.logging import get_logger
from simulation.models import RunId
from simulation.observer_economy_evidence import (
    ObserverEconomyCoverage,
    ObserverEconomyEvidence,
    ObserverEconomyFamily,
    ObserverEconomyRead,
)
from simulation.persistence import RunControlRepository
from simulation.replay import ReplayService
from simulation.run_control import RunLifecycleState

__all__ = ["ObserverEconomyQuery", "ObserverEconomyReadService"]

_LOGGER: Final = get_logger("api.observer_economy_service")
_MAX_PAGE_ROWS: Final[int] = 25
_MAX_PAGE_BYTES: Final[int] = 256 * 1024

_FAMILY_AUTHORITY: Final[dict[ObserverEconomyFamily, str]] = {
    family: ("subjective" if family is ObserverEconomyFamily.CREDIT_DEBT else "analytical")
    for family in ObserverEconomyFamily
}


@dataclass(frozen=True, slots=True)
class ObserverEconomyQuery:
    family: str
    tick: int
    publication_cutoff: int
    window_index: int
    selector: str | None = None
    cursor: str | None = None
    revision: str | None = None
    limit: int = _MAX_PAGE_ROWS


def _canonical(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")


def _offline(
    run_id: str,
    query: ObserverEconomyQuery,
    *,
    coverage: str,
    reason: str,
) -> ObserverEconomyEnvelopeOut:
    family = (
        query.family if query.family == "catalog" else query.family
    )
    authority = (
        "analytical"
        if query.family == "catalog"
        else _FAMILY_AUTHORITY[ObserverEconomyFamily(query.family)]
    )
    return ObserverEconomyEnvelopeOut(
        run_id=run_id,
        family=family,
        authority=authority,
        coverage=coverage,
        reason=reason,
        tick=query.tick,
        publication_cutoff=query.publication_cutoff,
        window_index=None,
        selector=query.selector,
        rows=(),
        selectors=(),
        next_cursor=None,
    )


class ObserverEconomyReadService:
    def __init__(
        self,
        *,
        reader: object,
        replay: ReplayService,
        run_control: RunControlRepository,
        cursor: ObserverEconomyCursorCodec,
        max_page_size: int = _MAX_PAGE_ROWS,
    ) -> None:
        self._reader = reader
        self._replay = replay
        self._run_control = run_control
        self._cursor = cursor
        self._max_page_size = min(max_page_size, _MAX_PAGE_ROWS)

    async def read(
        self, run_id: str, query: ObserverEconomyQuery
    ) -> ObserverEconomyEnvelopeOut:
        started = time.perf_counter()
        if query.limit < 1 or query.limit > self._max_page_size:
            raise bad_request(code="invalid_observer_economy_query", run_id=run_id)
        family = (
            None
            if query.family == "catalog"
            else ObserverEconomyFamily(query.family)
        )
        if self._reader is None:
            return _offline(
                run_id, query, coverage="disabled", reason="source_unconfigured"
            )
        read = await asyncio.to_thread(self._reader.read, run_id)  # type: ignore[attr-defined]
        if read is None:
            return _offline(
                run_id, query, coverage="not_captured", reason="source_missing"
            )
        if type(read) is not ObserverEconomyRead:
            raise service_unavailable(code="observer_economy_source_invalid")
        await self._prove(run_id, read.evidence)
        evidence = read.evidence
        revision = read.revision
        if query.revision is not None and query.revision != revision:
            raise conflict(code="observer_economy_revision_mismatch", run_id=run_id)
        if evidence.boundary_tick > query.publication_cutoff:
            return _offline(
                run_id,
                query,
                coverage="outside_coverage",
                reason="cutoff_before_publication",
            )
        if query.window_index >= len(evidence.windows):
            return _offline(
                run_id,
                query,
                coverage="outside_coverage",
                reason="window_unavailable",
            )
        window = evidence.windows[query.window_index]
        if window.end_tick > query.tick:
            return _offline(
                run_id,
                query,
                coverage="outside_coverage",
                reason="window_not_elapsed",
            )
        if family is None:
            return self._catalog(run_id, query, evidence, window)
        lane = window.lane(family)
        if lane.coverage is ObserverEconomyCoverage.MISSING:
            return self._envelope(
                run_id,
                query,
                evidence,
                read.revision,
                coverage="missing",
                reason=lane.reason.value,
                window=window,
                rows=(),
                selectors=(),
                next_cursor=None,
            )
        rows = list(lane.rows)
        if query.selector is not None:
            rows = [
                row
                for row in rows
                if query.selector
                in (
                    *getattr(row, "selector_keys", ()),
                    *getattr(row, "filter_keys", ()),
                )
            ]
            if not rows:
                return self._envelope(
                    run_id,
                    query,
                    evidence,
                    read.revision,
                    coverage="selector_unavailable",
                    reason="selector_not_observed",
                    window=window,
                    rows=(),
                    selectors=(),
                    next_cursor=None,
                )
        rows.sort(key=lambda row: row.row_id)
        selected, next_cursor = self._page(
            run_id, query, evidence, read.revision, window, rows
        )
        return self._envelope(
            run_id,
            query,
            evidence,
            read.revision,
            coverage=lane.coverage.value,
            reason=lane.reason.value,
            window=window,
            rows=selected,
            selectors=(),
            next_cursor=next_cursor,
        )

    async def _prove(self, run_id: str, evidence: ObserverEconomyEvidence) -> None:
        record = await self._run_control.get(RunId(run_id))
        if (
            record is None
            or record.lifecycle_state is not RunLifecycleState.COMPLETED
            or record.lease is not None
            or record.ticks_committed != evidence.boundary_tick
        ):
            raise conflict(code="observer_economy_proof_mismatch", run_id=run_id)
        head = await self._replay.head(RunId(run_id))
        if (
            head.next_tick.value != evidence.boundary_tick
            or head.last_commit_hash is None
            or head.last_commit_hash.value != evidence.predecessor_commit_hash
        ):
            raise conflict(code="observer_economy_proof_mismatch", run_id=run_id)

    def _catalog(
        self,
        run_id: str,
        query: ObserverEconomyQuery,
        evidence: ObserverEconomyEvidence,
        window: object,
    ) -> ObserverEconomyEnvelopeOut:
        selectors = list(getattr(window, "selectors", ()))
        selectors.sort(key=lambda item: item.sort_key())
        start, next_cursor = self._page_indices(
            run_id, query, evidence, window, len(selectors)
        )
        selected = selectors[start : start + query.limit]
        next_cursor = None
        if start + len(selected) < len(selectors) and selected:
            next_cursor = self._cursor.encode(
                run_id=run_id,
                family="catalog",
                tick=query.tick,
                publication_cutoff=query.publication_cutoff,
                window_index=query.window_index,
                selector=query.selector,
                limit=query.limit,
                revision=evidence.digest(),
                after_key=selected[-1].key,
            )
        return self._envelope(
            run_id,
            query,
            evidence,
            evidence.digest(),
            coverage=(
                "complete" if selectors else "partial"
            ),
            reason="none" if selectors else "source_partial",
            window=window,
            rows=(),
            selectors=tuple(
                ObserverEconomyCatalogEntryOut(
                    selector_key=item.key, label=item.label
                )
                for item in selected
            ),
            next_cursor=next_cursor,
        )

    def _page_indices(
        self,
        run_id: str,
        query: ObserverEconomyQuery,
        evidence: ObserverEconomyEvidence,
        window: object,
        total: int,
    ) -> tuple[int, str | None]:
        after_key = None
        if query.cursor is not None:
            try:
                payload = self._cursor.decode(query.cursor)
            except ObserverEconomyCursorError as exc:
                raise bad_request(
                    code=exc.reason_code, run_id=run_id
                ) from None
            if (
                payload.get("run_id") != run_id
                or payload.get("family") != query.family
                or payload.get("tick") != query.tick
                or payload.get("cutoff") != query.publication_cutoff
                or payload.get("window_index") != query.window_index
                or payload.get("selector") != query.selector
                or payload.get("limit") != query.limit
                or payload.get("revision") != evidence.digest()
            ):
                raise conflict(code="observer_economy_cursor_scope", run_id=run_id)
            after_key = payload.get("after_key")
        start = 0
        if after_key is not None:
            keys = [
                item.key for item in getattr(window, "selectors", ())
            ]
            if after_key not in keys:
                raise bad_request(
                    code="observer_economy_cursor_scope", run_id=run_id
                )
            start = keys.index(after_key) + 1
        return start, None

    def _page(
        self,
        run_id: str,
        query: ObserverEconomyQuery,
        evidence: ObserverEconomyEvidence,
        revision: str,
        window: object,
        rows: list[object],
    ) -> tuple[tuple[object, ...], str | None]:
        start = 0
        if query.cursor is not None:
            try:
                payload = self._cursor.decode(query.cursor)
            except ObserverEconomyCursorError as exc:
                raise bad_request(code=exc.reason_code, run_id=run_id) from None
            if (
                payload.get("run_id") != run_id
                or payload.get("family") != query.family
                or payload.get("tick") != query.tick
                or payload.get("cutoff") != query.publication_cutoff
                or payload.get("window_index") != query.window_index
                or payload.get("selector") != query.selector
                or payload.get("limit") != query.limit
                or payload.get("revision") != revision
            ):
                raise conflict(code="observer_economy_cursor_scope", run_id=run_id)
            after_key = payload.get("after_key")
            if after_key is not None:
                keys = [row.row_id for row in rows]
                if after_key not in keys:
                    raise bad_request(
                        code="observer_economy_cursor_scope", run_id=run_id
                    )
                start = keys.index(after_key) + 1
        selected = list(rows[start : start + query.limit])
        next_cursor = None
        if start + len(selected) < len(rows) and selected:
            next_cursor = self._cursor.encode(
                run_id=run_id,
                family=query.family,
                tick=query.tick,
                publication_cutoff=query.publication_cutoff,
                window_index=query.window_index,
                selector=query.selector,
                limit=query.limit,
                revision=revision,
                after_key=selected[-1].row_id,
            )
        return tuple(selected), next_cursor

    def _envelope(
        self,
        run_id: str,
        query: ObserverEconomyQuery,
        evidence: ObserverEconomyEvidence,
        revision: str,
        *,
        coverage: str,
        reason: str,
        window: object | None,
        rows: tuple[object, ...],
        selectors: tuple[ObserverEconomyCatalogEntryOut, ...],
        next_cursor: str | None,
    ) -> ObserverEconomyEnvelopeOut:
        authority = (
            "analytical"
            if query.family == "catalog"
            else _FAMILY_AUTHORITY[ObserverEconomyFamily(query.family)]
        )
        envelope = ObserverEconomyEnvelopeOut(
            run_id=run_id,
            family=query.family,
            authority=authority,
            coverage=coverage,
            reason=reason,
            tick=query.tick,
            publication_cutoff=query.publication_cutoff,
            window_index=query.window_index if window is not None else None,
            selector=query.selector,
            window_start=(
                None if window is None else getattr(window, "start_tick", None)
            ),
            window_end=(
                None if window is None else getattr(window, "end_tick", None)
            ),
            terminal_partial=(
                None if window is None else getattr(window, "terminal_partial", None)
            ),
            publication_boundary=evidence.boundary_tick,
            revision=revision,
            rows=[
                row.payload() for row in rows
            ],
            selectors=list(selectors),
            next_cursor=next_cursor,
        )
        while len(envelope.model_dump_json().encode("utf-8")) > _MAX_PAGE_BYTES:
            if not envelope.rows:
                break
            envelope = envelope.model_copy(update={"rows": envelope.rows[:-1]})
        return envelope
