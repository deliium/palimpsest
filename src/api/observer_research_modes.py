"""Bounded, authorized page construction for ``observer-research-modes-v1``."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from api.errors import bad_request, conflict, service_unavailable
from api.observer_research_modes_schemas import (
    ObserverResearchEnvelopeOut,
    project_research_row,
    validate_observer_research_response,
)
from api.observer_research_science import (
    ObserverResearchScience,
    ResearchSourceIntegrityError,
)
from api.observer_service import ObserverReadService
from infrastructure.logging import get_logger
from simulation.observer_research_modes import (
    DEFAULT_RESEARCH_WINDOW_TICKS,
    MAX_RESEARCH_PAGE_BYTES,
    MAX_RESEARCH_ROWS,
    MAX_RESEARCH_WINDOW_TICKS,
    ObserverResearchAvailability,
    ObserverResearchFamily,
    compute_research_revision,
    evidence_class,
    history_families,
)

__all__ = [
    "ObserverResearchModesQuery",
    "ObserverResearchModesReadService",
]

_LOGGER: Final = get_logger("api.observer_research_modes")
_MAX_PAGE_ROWS: Final[int] = MAX_RESEARCH_ROWS


@dataclass(frozen=True, slots=True)
class ObserverResearchModesQuery:
    family: str
    boundary: int
    window_start: int | None = None
    limit: int = _MAX_PAGE_ROWS
    revision: str | None = None
    after_key: str | None = None


def _canonical(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")


def _rows_fingerprint(rows: Sequence[object]) -> str:
    payload: list[object] = []
    for row in rows:
        fields = getattr(row, "__dataclass_fields__", None)
        if fields is None:
            payload.append(str(row))
            continue
        payload.append(
            {
                "kind": type(row).__name__,
                **{name: getattr(row, name) for name in fields},
            }
        )
    return hashlib.sha256(_canonical(payload)).hexdigest()


def _offline(
    run_id: str,
    query: ObserverResearchModesQuery,
    family: ObserverResearchFamily,
    *,
    availability: ObserverResearchAvailability,
    reason: str,
) -> ObserverResearchEnvelopeOut:
    return ObserverResearchEnvelopeOut(
        family=family.value,
        run_id=run_id,
        boundary=query.boundary,
        window_start=query.window_start,
        evidence_class=evidence_class(family).value,
        availability=availability.value,
        reason=reason,
        rows=(),
        next_after_key=None,
        revision=None,
        publication_id=None,
    )


class ObserverResearchModesReadService:
    """Serve one closed research family at one exact accepted boundary."""

    __slots__ = ("_max_page_size", "_observer", "_science")

    def __init__(
        self,
        observer: ObserverReadService,
        *,
        science: ObserverResearchScience | None,
        max_page_size: int = _MAX_PAGE_ROWS,
    ) -> None:
        if not hasattr(observer, "resolve_v4_history"):
            raise TypeError("observer must expose resolve_v4_history")
        if not hasattr(observer, "project_research_mode"):
            raise TypeError("observer must expose project_research_mode")
        if type(max_page_size) is not int or max_page_size < 1:
            raise ValueError("max_page_size must be positive")
        self._observer = observer
        self._science = science
        self._max_page_size = min(max_page_size, _MAX_PAGE_ROWS)

    async def read(
        self, run_id: str, query: ObserverResearchModesQuery
    ) -> ObserverResearchEnvelopeOut:
        try:
            family = ObserverResearchFamily(query.family)
        except ValueError:
            raise bad_request(
                code="invalid_observer_research_modes_query", run_id=run_id
            ) from None
        if query.limit < 1 or query.limit > self._max_page_size:
            raise bad_request(
                code="invalid_observer_research_modes_query", run_id=run_id
            )
        if query.boundary < 0:
            raise bad_request(
                code="invalid_observer_research_modes_query", run_id=run_id
            )
        if family in history_families():
            start = (
                max(0, query.boundary - DEFAULT_RESEARCH_WINDOW_TICKS)
                if query.window_start is None
                else query.window_start
            )
            if (
                start < 0
                or start > query.boundary
                or query.boundary - start > MAX_RESEARCH_WINDOW_TICKS
            ):
                raise bad_request(
                    code="invalid_observer_research_modes_query", run_id=run_id
                )
            window_start: int | None = start
        else:
            if query.window_start is not None:
                raise bad_request(
                    code="invalid_observer_research_modes_query", run_id=run_id
                )
            window_start = None

        history = await self._observer.resolve_v4_history(
            run_id, tick=query.boundary, through_sequence=None, family=None
        )
        proof = history.v4_proof
        if proof is None:
            raise service_unavailable(code="observer_research_source_invalid")
        if proof.resolved_tick != query.boundary:
            return _offline(
                run_id,
                query,
                family,
                availability=ObserverResearchAvailability.BOUNDARY_UNAVAILABLE,
                reason="boundary_not_retained",
            )
        accepted_locations = frozenset(
            location.entity_id.value for location in history.scene.locations
        )
        if family is ObserverResearchFamily.EPIDEMIC_INFECTIONS:
            return await self._historical(
                run_id,
                query,
                family,
                window_start=0,
            )
        if family not in history_families():
            return self._retained(
                run_id,
                query,
                family,
                accepted_locations=accepted_locations,
                predecessor_commit_hash=proof.predecessor_commit_hash,
            )
        return await self._historical(
            run_id,
            query,
            family,
            window_start=window_start,
        )

    def _retained(
        self,
        run_id: str,
        query: ObserverResearchModesQuery,
        family: ObserverResearchFamily,
        *,
        accepted_locations: frozenset[str],
        predecessor_commit_hash: str | None,
    ) -> ObserverResearchEnvelopeOut:
        if self._science is None:
            return _offline(
                run_id,
                query,
                family,
                availability=ObserverResearchAvailability.DISABLED,
                reason="source_unconfigured",
            )
        try:
            projection = self._science.read(
                family,
                run_id=run_id,
                boundary=query.boundary,
                accepted_locations=accepted_locations,
                predecessor_commit_hash=predecessor_commit_hash,
            )
        except ResearchSourceIntegrityError as exc:
            _LOGGER.warning(
                "observer_research_source_invalid run_id=%s family=%s reason=%s",
                run_id,
                family.value,
                exc.code,
            )
            raise conflict(
                code="observer_research_source_invalid", run_id=run_id
            ) from None
        except (ValueError, TypeError) as exc:
            _LOGGER.warning(
                "observer_research_source_invalid run_id=%s family=%s",
                run_id,
                family.value,
            )
            raise service_unavailable(
                code="observer_research_source_invalid"
            ) from exc
        return self._projection(
            run_id,
            query,
            family,
            availability=projection.availability,
            reason=projection.reason,
            rows=projection.rows,
            publication_id=projection.publication_id,
            source_fingerprint=projection.source_digest,
        )

    async def _historical(
        self,
        run_id: str,
        query: ObserverResearchModesQuery,
        family: ObserverResearchFamily,
        *,
        window_start: int | None,
    ) -> ObserverResearchEnvelopeOut:
        assert window_start is not None
        try:
            result = await self._observer.project_research_mode(
                run_id,
                family=family,
                boundary=query.boundary,
                window_start=window_start,
            )
        except (ValueError, TypeError) as exc:
            _LOGGER.warning(
                "observer_research_history_failed run_id=%s family=%s",
                run_id,
                family.value,
            )
            raise service_unavailable(
                code="observer_research_source_invalid"
            ) from exc
        availability = getattr(result, "availability", None)
        if availability is None:
            raise service_unavailable(code="observer_research_source_invalid")
        return self._projection(
            run_id,
            query,
            family,
            availability=availability,
            reason=getattr(result, "reason", "none"),
            rows=tuple(getattr(result, "rows", ())),
            publication_id=None,
            source_fingerprint=getattr(result, "source_fingerprint", None),
        )

    def _projection(
        self,
        run_id: str,
        query: ObserverResearchModesQuery,
        family: ObserverResearchFamily,
        *,
        availability: ObserverResearchAvailability,
        reason: str,
        rows: Sequence[object],
        publication_id: str | None,
        source_fingerprint: str | None,
    ) -> ObserverResearchEnvelopeOut:
        if availability not in {
            ObserverResearchAvailability.AVAILABLE,
            ObserverResearchAvailability.PARTIAL,
        }:
            return _offline(
                run_id,
                query,
                family,
                availability=availability,
                reason=reason,
            )
        ordered = tuple(sorted(rows, key=lambda row: row.row_id))  # type: ignore[attr-defined]
        fingerprint = source_fingerprint or _rows_fingerprint(ordered)
        revision = compute_research_revision(
            run_id=run_id,
            family=family,
            boundary=query.boundary,
            window_start=query.window_start,
            limit=query.limit,
            projection_fingerprint=fingerprint,
        )
        if query.revision is not None and query.revision != revision:
            raise conflict(
                code="observer_research_revision_mismatch", run_id=run_id
            )
        keys = [row.row_id for row in ordered]  # type: ignore[attr-defined]
        start = 0
        if query.after_key is not None:
            if query.after_key not in keys:
                raise bad_request(
                    code="invalid_observer_research_modes_query", run_id=run_id
                )
            start = keys.index(query.after_key) + 1
        candidates = ordered[start:]
        selected = list(candidates[: query.limit])
        next_after_key = (
            selected[-1].row_id  # type: ignore[attr-defined]
            if len(selected) < len(candidates) and selected
            else None
        )
        response = ObserverResearchEnvelopeOut(
            family=family.value,
            run_id=run_id,
            boundary=query.boundary,
            window_start=query.window_start,
            evidence_class=evidence_class(family).value,
            availability=availability.value,  # type: ignore[arg-type]
            reason=(reason if reason != "none" else None),
            revision=revision,
            publication_id=publication_id,
            rows=tuple(project_research_row(row) for row in selected),
            next_after_key=next_after_key,
        )
        while len(response.model_dump_json().encode("utf-8")) > MAX_RESEARCH_PAGE_BYTES:
            if not response.rows:
                break
            response = response.model_copy(update={"rows": response.rows[:-1]})
        try:
            return validate_observer_research_response(response)
        except ValueError as exc:
            raise service_unavailable(
                code="observer_research_read_budget"
            ) from exc
