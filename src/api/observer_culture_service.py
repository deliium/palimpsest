"""Bounded, revision-pinned reads for the culture-and-knowledge sidecar."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Final

from api.errors import bad_request, conflict, not_found, service_unavailable
from api.observer_culture_cursor import (
    ObserverCultureCursorCodec,
    ObserverCultureCursorError,
)
from api.observer_service import ObserverReadService
from persistence.observer_culture_knowledge_filesystem import (
    CultureKnowledgeFilesystemError,
)
from simulation.observer_culture_knowledge import (
    CULTURE_KNOWLEDGE_API_PAGE_BYTES,
    CULTURE_KNOWLEDGE_API_PAGE_ROWS,
    OBSERVER_CULTURE_PAGE_SCHEMA,
    CultureBoundaryRow,
    CultureDistributionRow,
    CultureKnowledgeCoverage,
    CultureKnowledgeFamily,
    CultureKnowledgeProjection,
    CultureKnowledgeReadPort,
    CultureKnowledgeReason,
    CultureKnowledgeSection,
    CultureKnowledgeView,
    CultureLineageRow,
    CultureTechnologyDescriptor,
    CultureTraitRow,
    CultureVocabularyDescriptor,
    ScientificModelDescriptor,
)

__all__ = [
    "ObserverCulturePage",
    "ObserverCultureQuery",
    "ObserverCultureReadService",
]

_LOG: Final[logging.Logger] = logging.getLogger("api.observer_culture_service")
_MAX_ROWS: Final[int] = CULTURE_KNOWLEDGE_API_PAGE_ROWS
_MAX_BYTES: Final[int] = CULTURE_KNOWLEDGE_API_PAGE_BYTES


@dataclass(frozen=True, slots=True)
class ObserverCultureQuery:
    section: CultureKnowledgeSection
    family: CultureKnowledgeFamily
    view: CultureKnowledgeView
    owner_id: str | None = None
    boundary: int | None = None
    trait_id: str | None = None
    revision: str | None = None
    limit: int = _MAX_ROWS
    cursor: str | None = None


@dataclass(frozen=True, slots=True)
class ObserverCulturePage:
    payload: dict[str, object]

    def render(self) -> bytes:
        return (
            json.dumps(
                self.payload,
                ensure_ascii=False,
                allow_nan=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\n"
        ).encode("utf-8")

    @property
    def rows(self) -> tuple[object, ...]:
        value = self.payload.get("rows")
        return tuple(value) if isinstance(value, list) else ()


def _projection_family(
    projection: CultureKnowledgeProjection,
) -> CultureKnowledgeFamily | None:
    for row in (
        tuple(projection.traits)
        + tuple(projection.distribution)
        + tuple(projection.lineage)
        + tuple(projection.boundaries)
    ):
        parts = row.id.split(":", 2)
        if len(parts) == 3:
            try:
                return CultureKnowledgeFamily(parts[1])
            except ValueError:
                return None
    return None


def _coverage(
    projection: CultureKnowledgeProjection, boundary: int | None
) -> tuple[CultureKnowledgeCoverage, CultureKnowledgeReason | None]:
    if boundary is None:
        return CultureKnowledgeCoverage.COMPLETE, None
    for row in projection.boundaries:
        if row.boundary == boundary:
            return row.coverage, row.reason
    return CultureKnowledgeCoverage.UNAVAILABLE, CultureKnowledgeReason.CAPTURE_GAP


def _boundary_payload(row: CultureBoundaryRow) -> dict[str, object]:
    return {
        "id": row.id,
        "evidence_class": row.evidence_class.value,
        "boundary": row.boundary,
        "window_start": row.window_start,
        "coverage": row.coverage.value,
        "reason": None if row.reason is None else row.reason.value,
    }


def _trait_payload(row: CultureTraitRow) -> dict[str, object]:
    descriptor = row.descriptor
    if descriptor is None:
        descriptor_payload = None
    elif isinstance(descriptor, CultureTechnologyDescriptor):
        descriptor_payload = {
            "type": "technology",
            "process_code": descriptor.process_code,
        }
    elif isinstance(descriptor, ScientificModelDescriptor):
        descriptor_payload = {
            "type": "scientific_model",
            "target_kind": descriptor.target_kind,
            "lifecycle": descriptor.lifecycle,
        }
    elif isinstance(descriptor, CultureVocabularyDescriptor):
        descriptor_payload = {
            "type": "vocabulary",
            "lexeme": descriptor.lexeme,
        }
    else:
        descriptor_payload = None
    return {
        "id": row.id,
        "evidence_class": row.evidence_class.value,
        "label": row.label,
        "first_boundary": row.first_boundary,
        "descriptor": descriptor_payload,
    }


def _distribution_payload(row: CultureDistributionRow) -> dict[str, object]:
    return {
        "id": row.id,
        "evidence_class": row.evidence_class.value,
        "trait_id": row.trait_id,
        "axis": row.axis.value,
        "anchor_kind": None if row.anchor_kind is None else row.anchor_kind.value,
        "anchor_id": row.anchor_id,
        "count": row.count,
        "eligible": row.eligible,
        "relation": row.relation.value,
    }


def _lineage_payload(row: CultureLineageRow) -> dict[str, object]:
    return {
        "id": row.id,
        "evidence_class": row.evidence_class.value,
        "trait_id": row.trait_id,
        "source_id": row.source_id,
        "source_label": row.source_label,
        "target_id": row.target_id,
        "target_label": row.target_label,
        "relation": row.relation.value,
        "observed_boundary": row.observed_boundary,
        "window_start": row.window_start,
        "native_tick": row.native_tick,
    }


def _key(row: object, section: CultureKnowledgeSection) -> tuple[object, ...]:
    if section is CultureKnowledgeSection.BOUNDARIES:
        return (row.boundary, row.id)  # type: ignore[attr-defined]
    if section is CultureKnowledgeSection.TRAITS:
        return (row.first_boundary, row.id)  # type: ignore[attr-defined]
    if section is CultureKnowledgeSection.DISTRIBUTION:
        return (row.axis.value, row.id)  # type: ignore[attr-defined]
    return (row.observed_boundary, row.id)  # type: ignore[attr-defined]


def _key_text(value: tuple[object, ...]) -> str:
    return json.dumps(list(value), separators=(",", ":"))


def _after(value: tuple[object, ...], cursor_key: str | None) -> bool:
    if cursor_key is None:
        return True
    try:
        decoded = tuple(json.loads(cursor_key))
    except (TypeError, ValueError):
        raise bad_request(code="invalid_observer_culture_query") from None
    return value > decoded


class ObserverCultureReadService:
    __slots__ = ("_cursor", "_observer", "_reader")

    def __init__(
        self,
        reader: CultureKnowledgeReadPort,
        observer: ObserverReadService,
        cursor: ObserverCultureCursorCodec,
    ) -> None:
        if not hasattr(reader, "list_scopes") or not hasattr(reader, "read"):
            raise TypeError("reader must implement CultureKnowledgeReadPort")
        if not hasattr(observer, "resolve_v4_history"):
            raise TypeError("observer must expose resolve_v4_history")
        self._reader = reader
        self._observer = observer
        self._cursor = cursor

    async def _verify(
        self, run_id: str, projection: CultureKnowledgeProjection, boundary: int
    ) -> None:
        history = await self._observer.resolve_v4_history(
            run_id, tick=boundary, through_sequence=None, family=None
        )
        proof = getattr(history, "v4_proof", None)
        if proof is None:
            raise service_unavailable(code="observer_culture_source_invalid")
        if (
            proof.resolved_tick != boundary
            or proof.resolved_through_sequence is not None
        ):
            raise conflict(code="observer_culture_boundary_mismatch", run_id=run_id)
        expected = next(
            (anchor for anchor in projection.anchors if anchor.boundary == boundary),
            None,
        )
        if expected is None or proof.predecessor_commit_hash != (
            expected.predecessor_commit_hash
        ):
            raise conflict(code="observer_culture_boundary_mismatch", run_id=run_id)

    def _select_scope(
        self, run_id: str, query: ObserverCultureQuery
    ) -> tuple[str, CultureKnowledgeProjection]:
        scopes = self._reader.list_scopes(run_id)
        ref = next(
            (
                item
                for item in scopes
                if item.family is query.family
                and item.view is query.view
                and item.owner_id == query.owner_id
            ),
            None,
        )
        if ref is None:
            raise not_found(code="observer_culture_scope_unavailable", run_id=run_id)
        revision = ref.revision if query.revision is None else query.revision
        try:
            stored = self._reader.read(
                run_id,
                query.family,
                query.view,
                query.owner_id,
                revision,
            )
        except CultureKnowledgeFilesystemError as exc:
            if exc.code == "culture_knowledge_revision_changed":
                raise conflict(
                    code="observer_culture_revision_changed", run_id=run_id
                ) from None
            raise service_unavailable(code="observer_culture_source_invalid") from None
        if stored is None:
            raise not_found(code="observer_culture_scope_unavailable", run_id=run_id)
        return stored.ref.revision, stored.projection

    async def read(
        self, run_id: str, query: ObserverCultureQuery
    ) -> ObserverCulturePage:
        if query.limit < 1 or query.limit > _MAX_ROWS:
            raise bad_request(code="invalid_observer_culture_query", run_id=run_id)
        revision, projection = self._select_scope(run_id, query)
        if query.boundary is None:
            boundary = (
                projection.boundaries[-1].boundary if projection.boundaries else None
            )
        else:
            boundary = query.boundary
        if boundary is None:
            raise not_found(code="observer_culture_scope_unavailable", run_id=run_id)
        await self._verify(run_id, projection, boundary)
        coverage, reason = _coverage(projection, boundary)
        rows: list[object] = []
        trait_id = query.trait_id
        if query.section is CultureKnowledgeSection.BOUNDARIES:
            if query.trait_id is not None or query.boundary is not None:
                raise bad_request(code="invalid_observer_culture_query", run_id=run_id)
            rows = list(projection.boundaries)
            coverage, reason = CultureKnowledgeCoverage.COMPLETE, None
        elif query.section is CultureKnowledgeSection.TRAITS:
            if boundary is None:
                raise bad_request(code="invalid_observer_culture_query", run_id=run_id)
            if coverage is not CultureKnowledgeCoverage.UNAVAILABLE:
                rows = [
                    row for row in projection.traits if row.first_boundary <= boundary
                ]
        else:
            if trait_id is None:
                raise bad_request(code="invalid_observer_culture_query", run_id=run_id)
            trait = next((row for row in projection.traits if row.id == trait_id), None)
            if trait is None:
                raise not_found(
                    code="observer_culture_scope_unavailable", run_id=run_id
                )
            if trait.first_boundary > boundary:
                coverage = CultureKnowledgeCoverage.UNAVAILABLE
                reason = CultureKnowledgeReason.TRAIT_NOT_YET_OBSERVED
            elif coverage is not CultureKnowledgeCoverage.UNAVAILABLE:
                if query.section is CultureKnowledgeSection.DISTRIBUTION:
                    rows = [
                        row
                        for row in projection.distribution
                        if row.trait_id == trait_id
                    ]
                else:
                    rows = [
                        row
                        for row in projection.lineage
                        if row.trait_id == trait_id
                        and row.observed_boundary <= boundary
                    ]
        scope: dict[str, object] = {
            "run_id": run_id,
            "revision": revision,
            "section": query.section.value,
            "family": query.family.value,
            "view": query.view.value,
            "owner_id": query.owner_id,
            "boundary": boundary,
            "trait_id": trait_id,
            "limit": query.limit,
        }
        cursor_key = None
        if query.cursor is not None:
            try:
                cursor_key = self._cursor.decode(query.cursor, scope=scope)
            except ObserverCultureCursorError:
                raise bad_request(
                    code="invalid_observer_culture_query", run_id=run_id
                ) from None
        ordered = sorted(rows, key=lambda row: _key(row, query.section))
        filtered = [
            row for row in ordered if _after(_key(row, query.section), cursor_key)
        ]
        selected: list[object] = []
        next_cursor = None
        for index, row in enumerate(filtered):
            candidate = [*selected, row]
            payload = _envelope(
                run_id=run_id,
                revision=revision,
                query=query,
                boundary=boundary,
                trait_id=trait_id,
                coverage=coverage,
                reason=reason,
                rows=candidate,
                next_cursor=None,
            )
            if len(json.dumps(payload, separators=(",", ":")).encode()) > _MAX_BYTES:
                if not selected:
                    raise bad_request(
                        code="invalid_observer_culture_query", run_id=run_id
                    )
                next_cursor = self._cursor.encode(
                    scope,
                    after_key=_key_text(_key(selected[-1], query.section)),
                )
                break
            selected = candidate
            if index + 1 >= query.limit:
                if index + 1 < len(filtered):
                    next_cursor = self._cursor.encode(
                        scope, after_key=_key_text(_key(row, query.section))
                    )
                break
        return ObserverCulturePage(
            _envelope(
                run_id=run_id,
                revision=revision,
                query=query,
                boundary=boundary,
                trait_id=trait_id,
                coverage=coverage,
                reason=reason,
                rows=selected,
                next_cursor=next_cursor,
            )
        )


def _row_payload(row: object, section: CultureKnowledgeSection) -> dict[str, object]:
    if section is CultureKnowledgeSection.BOUNDARIES:
        return _boundary_payload(row)  # type: ignore[arg-type]
    if section is CultureKnowledgeSection.TRAITS:
        return _trait_payload(row)  # type: ignore[arg-type]
    if section is CultureKnowledgeSection.DISTRIBUTION:
        return _distribution_payload(row)  # type: ignore[arg-type]
    return _lineage_payload(row)  # type: ignore[arg-type]


def _envelope(
    *,
    run_id: str,
    revision: str,
    query: ObserverCultureQuery,
    boundary: int,
    trait_id: str | None,
    coverage: CultureKnowledgeCoverage,
    reason: CultureKnowledgeReason | None,
    rows: list[object],
    next_cursor: str | None,
) -> dict[str, object]:
    return {
        "schema": OBSERVER_CULTURE_PAGE_SCHEMA,
        "run_id": run_id,
        "revision": revision,
        "family": query.family.value,
        "view": query.view.value,
        "owner_id": query.owner_id,
        "section": query.section.value,
        "boundary": None
        if query.section is CultureKnowledgeSection.BOUNDARIES
        else boundary,
        "trait_id": trait_id,
        "coverage": coverage.value,
        "reason": None if reason is None else reason.value,
        "rows": [_row_payload(row, query.section) for row in rows],
        "next_cursor": next_cursor,
    }
