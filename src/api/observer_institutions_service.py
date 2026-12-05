"""Bounded read service for the institution-explorer sidecar."""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, is_dataclass
from typing import Final

from api.errors import (
    ApiError,
    bad_request,
    conflict,
    not_found,
    service_unavailable,
)
from api.observer_institutions_cursor import (
    ObserverInstitutionsCursorCodec,
    ObserverInstitutionsCursorError,
)
from api.observer_institutions_schemas import (
    InstitutionOccurrenceTargetOut,
    ObserverInstitutionOccurrenceOut,
    ObserverInstitutionRowOut,
    ObserverInstitutionsEnvelopeOut,
)
from api.observer_service import ObserverReadService
from simulation.observer_institutions import (
    InstitutionBoundary,
    InstitutionCoverage,
    InstitutionReadPort,
    InstitutionRow,
    InstitutionsPublication,
)

__all__ = [
    "ObserverInstitutionsOccurrenceQuery",
    "ObserverInstitutionsQuery",
    "ObserverInstitutionsReadService",
]

_LOGGER: Final[logging.Logger] = logging.getLogger(
    "api.observer_institutions_service"
)
_MAX_ROWS: Final[int] = 25
_MAX_BYTES: Final[int] = 256 * 1024
_TIMELINE_LANES: Final[frozenset[str]] = frozenset(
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


@dataclass(frozen=True, slots=True)
class ObserverInstitutionsQuery:
    family: str
    boundary: int
    organization_id: str | None = None
    lane: str | None = None
    revision: str | None = None
    limit: int = _MAX_ROWS
    cursor: str | None = None


@dataclass(frozen=True, slots=True)
class ObserverInstitutionsOccurrenceQuery:
    boundary: int
    revision: str
    organization_id: str
    row_id: str


def _payload(row: InstitutionRow) -> dict[str, object]:
    data = row.data
    return (
        {
            name: getattr(data, name)
            for name in data.__dataclass_fields__
        }
        if is_dataclass(data)
        else {}
    )


def _row_out(
    row: InstitutionRow, *, display_tick: int | None = None
) -> ObserverInstitutionRowOut:
    return ObserverInstitutionRowOut(
        id=row.row_id,
        organization_id=row.organization_id,
        kind=row.kind,  # type: ignore[arg-type]
        evidence_class=row.evidence_class,
        source=row.source,
        first_tick=row.first_tick,
        last_tick=row.last_tick,
        recorded_boundary=row.recorded_boundary,
        data=_payload(row),
        display_tick=display_tick,
        family=row.family if display_tick is not None else None,
    )


def _coverage(
    publication: InstitutionsPublication, family: str
) -> InstitutionCoverage:
    for item in publication.coverage:
        if item.family == family:
            return item
    return InstitutionCoverage(family="organizations", availability="complete")


def _sort_key(row: InstitutionRow, family: str) -> tuple[object, ...]:
    if family == "organizations":
        return (row.row_id,)
    if family == "timeline":
        return (-row.last_tick, -row.recorded_boundary, row.row_id)
    return (-row.last_tick, -row.first_tick, row.row_id)


def _canonical(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
        default=str,
    ).encode("utf-8")


class ObserverInstitutionsReadService:
    """Serve one exact retained publication without falling forward."""

    __slots__ = ("_cursor", "_max_page_size", "_observer", "_reader")

    def __init__(
        self,
        reader: InstitutionReadPort,
        observer: ObserverReadService,
        cursor: ObserverInstitutionsCursorCodec,
        *,
        max_page_size: int = _MAX_ROWS,
    ) -> None:
        if not hasattr(reader, "list_boundaries") or not hasattr(reader, "read"):
            raise TypeError("reader must implement InstitutionReadPort")
        if not hasattr(observer, "resolve_v4_history"):
            raise TypeError("observer must expose resolve_v4_history")
        if type(max_page_size) is not int or max_page_size < 1:
            raise ValueError("max_page_size must be positive")
        self._reader = reader
        self._observer = observer
        self._cursor = cursor
        self._max_page_size = min(max_page_size, _MAX_ROWS)

    async def read(
        self, run_id: str, query: ObserverInstitutionsQuery
    ) -> ObserverInstitutionsEnvelopeOut:
        if query.limit < 1 or query.limit > self._max_page_size:
            raise bad_request(
                code="invalid_observer_institutions_query", run_id=run_id
            )
        if (
            query.family not in {"boundaries", "organizations"}
            and query.revision is None
        ):
            raise bad_request(
                code="invalid_observer_institutions_query", run_id=run_id
            )
        if query.family == "boundaries":
            if (
                query.organization_id is not None
                or query.boundary != 0
                or query.revision is not None
                or query.lane is not None
            ):
                raise bad_request(
                    code="invalid_observer_institutions_query", run_id=run_id
                )
            return self._boundaries(run_id, query)
        if query.family != "organizations" and query.revision is None:
            raise bad_request(
                code="invalid_observer_institutions_query", run_id=run_id
            )
        publication = self._read_publication(run_id, query.boundary)
        if publication is None:
            return ObserverInstitutionsEnvelopeOut(
                run_id=run_id,
                family=query.family,
                organization_id=query.organization_id,
                boundary=query.boundary,
                lane=query.lane,
                revision=None,
                availability="unavailable",
                reason_code="not_captured",
                rows=(),
                next_cursor=None,
            )
        if (
            query.revision is not None
            and query.revision != publication.client_revision
        ):
            raise conflict(
                code="observer_institutions_revision_mismatch", run_id=run_id
            )
        await self._verify_boundary(run_id, publication)
        candidates = {
            row.row_id for row in publication.rows if row.kind == "candidate"
        }
        if query.family == "organizations":
            if query.organization_id is not None or query.lane is not None:
                raise bad_request(
                    code="invalid_observer_institutions_query", run_id=run_id
                )
            rows = [row for row in publication.rows if row.kind == "candidate"]
            availability = "complete"
            reason = None
        else:
            if query.organization_id is None:
                raise bad_request(
                    code="invalid_observer_institutions_query", run_id=run_id
                )
            if query.organization_id not in candidates:
                raise not_found(
                    code="observer_institutions_organization_not_found",
                    run_id=run_id,
                )
            rows = [
                row
                for row in publication.rows
                if row.organization_id == query.organization_id
                and row.kind != "candidate"
                and (query.family == "timeline" or row.family == query.family)
            ]
            if query.family == "timeline":
                if query.lane is not None and query.lane not in _TIMELINE_LANES:
                    raise bad_request(
                        code="invalid_observer_institutions_query", run_id=run_id
                    )
                if query.lane is not None:
                    rows = [row for row in rows if row.family == query.lane]
            elif query.lane is not None:
                raise bad_request(
                    code="invalid_observer_institutions_query", run_id=run_id
                )
            coverage = _coverage(
                publication,
                "organizations"
                if query.family == "organizations"
                else query.family,
            )
            availability = coverage.availability
            reason = coverage.reason
        ordered = sorted(rows, key=lambda row: _sort_key(row, query.family))
        scope: dict[str, object] = {
            "run": run_id,
            "family": query.family,
            "organization": query.organization_id,
            "boundary": query.boundary,
            "lane": query.lane,
            "limit": query.limit,
            "revision": publication.client_revision,
        }
        after_key: str | None = None
        if query.cursor is not None:
            try:
                after_key = self._cursor.decode(query.cursor, scope=scope)
            except ObserverInstitutionsCursorError as exc:
                raise self._cursor_error(run_id, exc) from None
            keys = [_cursor_key(row, query.family) for row in ordered]
            if after_key not in keys:
                raise bad_request(
                    code="observer_institutions_cursor_invalid", run_id=run_id
                )
            ordered = ordered[keys.index(after_key) + 1 :]
        page = ordered[: query.limit]
        remaining = ordered[len(page) :]
        result_rows = tuple(
            _row_out(
                row,
                display_tick=row.last_tick
                if query.family == "timeline"
                else None,
            )
            for row in page
        )
        next_cursor = None
        if remaining:
            next_cursor = self._cursor.encode(
                scope, after_key=_cursor_key(page[-1], query.family)
            )
        envelope = ObserverInstitutionsEnvelopeOut(
            run_id=run_id,
            family=query.family,
            organization_id=query.organization_id,
            boundary=query.boundary,
            lane=query.lane,
            revision=publication.client_revision,
            availability=availability,  # type: ignore[arg-type]
            reason_code=reason,
            rows=result_rows,
            next_cursor=next_cursor,
        )
        return self._fit(run_id, envelope, ordered, scope, query.family)

    def _fit(
        self,
        run_id: str,
        envelope: ObserverInstitutionsEnvelopeOut,
        ordered: list[InstitutionRow],
        scope: dict[str, object],
        family: str,
    ) -> ObserverInstitutionsEnvelopeOut:
        while len(_canonical(envelope.model_dump(mode="json"))) > _MAX_BYTES:
            if len(envelope.rows) <= 1:
                raise bad_request(
                    code="observer_institutions_page_overflow", run_id=run_id
                )
            kept = envelope.rows[:-1]
            last = ordered[len(kept) - 1]
            remaining = ordered[len(kept) :]
            next_cursor = (
                self._cursor.encode(scope, after_key=_cursor_key(last, family))
                if remaining
                else None
            )
            envelope = envelope.model_copy(
                update={"rows": kept, "next_cursor": next_cursor}
            )
        return envelope

    def _boundaries(
        self, run_id: str, query: ObserverInstitutionsQuery
    ) -> ObserverInstitutionsEnvelopeOut:
        boundaries = self._list_boundaries(run_id)
        rows = []
        for item in boundaries:
            rows.append(
                {
                    "id": f"boundary-{item.boundary:010d}",
                    "organization_id": "boundaries",
                    "kind": "boundary",
                    "evidence_class": "analytical",
                    "source": "organization",
                    "first_tick": item.boundary,
                    "last_tick": item.boundary,
                    "recorded_boundary": item.boundary,
                    "data": {
                        "boundary": item.boundary,
                        "publication_revision": item.publication_revision,
                    },
                }
            )
        # Boundary rows are directory metadata rather than institution rows.
        from api.observer_institutions_schemas import (
            ObserverInstitutionRowOut as _BoundaryRow,
        )

        boundary_rows = tuple(
            _BoundaryRow(**row) for row in rows  # type: ignore[arg-type]
        )
        directory_digest = hashlib.sha256(_canonical(rows)).hexdigest()
        scope: dict[str, object] = {
            "run": run_id,
            "family": "boundaries",
            "organization": None,
            "boundary": 0,
            "lane": None,
            "limit": query.limit,
            "revision": None,
            "directory": directory_digest,
        }
        if query.cursor is not None:
            try:
                payload = self._cursor.decode_payload(query.cursor)
            except ObserverInstitutionsCursorError as exc:
                raise self._cursor_error(run_id, exc) from None
            cursor_scope = payload.get("scope")
            base = {key: value for key, value in scope.items() if key != "directory"}
            if type(cursor_scope) is not dict:
                raise bad_request(
                    code="observer_institutions_cursor_invalid", run_id=run_id
                )
            cursor_base = {
                key: value
                for key, value in cursor_scope.items()
                if key != "directory"
            }
            if cursor_base != base:
                raise bad_request(
                    code="observer_institutions_cursor_invalid", run_id=run_id
                )
            if cursor_scope.get("directory") != directory_digest:
                raise conflict(
                    code="observer_institutions_directory_changed", run_id=run_id
                )
            after_key = payload.get("after_key")
            if type(after_key) is not str or after_key not in [
                f"boundary-{item.boundary:010d}" for item in boundaries
            ]:
                raise bad_request(
                    code="observer_institutions_cursor_invalid", run_id=run_id
                )
            keys = [f"boundary-{item.boundary:010d}" for item in boundaries]
            boundary_rows = boundary_rows[keys.index(after_key) + 1 :]
        page = boundary_rows[: query.limit]
        remaining = boundary_rows[len(page) :]
        next_cursor = None
        if remaining:
            next_cursor = self._cursor.encode(scope, after_key=page[-1].id)
        return ObserverInstitutionsEnvelopeOut(
            run_id=run_id,
            family="boundaries",
            organization_id=None,
            boundary=0,
            lane=None,
            revision=None,
            availability="complete",
            reason_code=None,
            rows=page,
            next_cursor=next_cursor,
        )

    @staticmethod
    def _cursor_error(run_id: str, exc: ObserverInstitutionsCursorError) -> ApiError:
        if exc.reason_code.endswith("expired"):
            return bad_request(
                code="observer_institutions_cursor_expired", run_id=run_id
            )
        return bad_request(
            code="observer_institutions_cursor_invalid", run_id=run_id
        )

    def _list_boundaries(self, run_id: str) -> tuple[InstitutionBoundary, ...]:
        try:
            return self._reader.list_boundaries(run_id)
        except (OSError, ValueError) as exc:
            raise service_unavailable(
                code="observer_institutions_source_invalid"
            ) from exc

    def _read_publication(
        self, run_id: str, boundary: int
    ) -> InstitutionsPublication | None:
        try:
            return self._reader.read(run_id, boundary)
        except (OSError, ValueError) as exc:
            raise service_unavailable(
                code="observer_institutions_source_invalid"
            ) from exc

    async def _verify_boundary(
        self, run_id: str, publication: InstitutionsPublication
    ) -> None:
        history = await self._observer.resolve_v4_history(
            run_id,
            tick=publication.boundary,
            through_sequence=None,
            family=None,
        )
        proof = history.v4_proof
        if proof is None:
            raise service_unavailable(code="observer_institutions_source_invalid")
        if (
            proof.resolved_tick != publication.boundary
            or proof.resolved_through_sequence is not None
        ):
            raise conflict(
                code="observer_institutions_boundary_mismatch", run_id=run_id
            )
        if proof.predecessor_commit_hash != publication.predecessor_publication_hash:
            if not (
                publication.boundary == 0
                and publication.predecessor_publication_hash is None
            ):
                raise conflict(
                    code="observer_institutions_boundary_mismatch", run_id=run_id
                )

    async def read_occurrence(
        self, run_id: str, query: ObserverInstitutionsOccurrenceQuery
    ) -> ObserverInstitutionOccurrenceOut:
        publication = self._read_publication(run_id, query.boundary)
        if publication is None:
            raise not_found(
                code="observer_institutions_publication_not_found", run_id=run_id
            )
        if query.revision != publication.client_revision:
            raise conflict(
                code="observer_institutions_revision_mismatch", run_id=run_id
            )
        await self._verify_boundary(run_id, publication)
        row = next(
            (item for item in publication.rows if item.row_id == query.row_id),
            None,
        )
        if (
            row is None
            or row.organization_id != query.organization_id
            or row.kind != "dispute_rule"
        ):
            raise not_found(
                code="observer_institutions_row_not_found", run_id=run_id
            )
        occurrence = row.occurrence
        if occurrence is None:
            return self._unavailable(run_id, query)
        try:
            history = await self._observer.resolve_v4_history(
                run_id,
                tick=occurrence.tick,
                through_sequence=occurrence.sequence,
                family=None,
                require_visible_event=True,
            )
        except Exception:
            return self._unavailable(run_id, query)
        proof = history.v4_proof
        if (
            proof is None
            or proof.resolved_tick != occurrence.tick
            or proof.resolved_through_sequence != occurrence.sequence
        ):
            return self._unavailable(run_id, query)
        event = next(
            (
                item
                for item in history.events
                if getattr(item, "tick", None) == occurrence.tick
                and getattr(item, "sequence", None) == occurrence.sequence
                and getattr(getattr(item, "event_id", None), "value", None)
                == occurrence.event_id
            ),
            None,
        )
        if event is None:
            return self._unavailable(run_id, query)
        details = getattr(event, "details", None)
        event_type = type(details).__name__ if details is not None else "unknown"
        return ObserverInstitutionOccurrenceOut(
            run_id=run_id,
            organization_id=query.organization_id,
            row_id=query.row_id,
            boundary=query.boundary,
            revision=publication.client_revision,
            availability="available",
            reason_code=None,
            target=InstitutionOccurrenceTargetOut(
                tick=occurrence.tick,
                sequence=occurrence.sequence,
                event_type=event_type,
                after_boundary=occurrence.tick + 1,
            ),
        )

    def _unavailable(
        self, run_id: str, query: ObserverInstitutionsOccurrenceQuery
    ) -> ObserverInstitutionOccurrenceOut:
        return ObserverInstitutionOccurrenceOut(
            run_id=run_id,
            organization_id=query.organization_id,
            row_id=query.row_id,
            boundary=query.boundary,
            revision=query.revision,
            availability="unavailable",
            reason_code="no_visible_occurrence",
            target=None,
        )


def _cursor_key(row: InstitutionRow, family: str) -> str:
    if family == "timeline":
        return f"{row.last_tick:010d}:{row.recorded_boundary:010d}:{row.row_id}"
    if family == "organizations":
        return row.row_id
    return f"{row.last_tick:010d}:{row.first_tick:010d}:{row.row_id}"
