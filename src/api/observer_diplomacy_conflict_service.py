"""Compose native retained sources and exact evidence into bounded pages."""

from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import dataclass
from typing import Final, Literal

from api.errors import bad_request, conflict, not_found, service_unavailable
from api.observer_diplomacy_conflict_cursor import (
    ObserverDiplomacyConflictCursorCodec,
    ObserverDiplomacyConflictCursorError,
)
from api.observer_diplomacy_conflict_schemas import (
    ObserverDiplomacyConflictAnchorOut,
    ObserverDiplomacyConflictCoverageOut,
    ObserverDiplomacyConflictEnvelopeOut,
    ObserverDiplomacyConflictEventOut,
    ObserverDiplomacyConflictLineageLinkOut,
    ObserverDiplomacyConflictLineageOut,
    ObserverDiplomacyConflictRowOut,
)
from api.observer_service import ObserverReadService
from infrastructure.logging import get_logger
from observer.diplomacy_conflict import (
    MAX_OBSERVER_DIPLOMACY_CONFLICT_BYTES,
    MAX_OBSERVER_DIPLOMACY_CONFLICT_LINKS,
    MAX_OBSERVER_DIPLOMACY_CONFLICT_ROWS,
    ObserverDiplomacyConflictFamily,
    ObserverDiplomacyConflictFamilySpec,
)
from simulation.observer_diplomacy_conflict_evidence import (
    ObserverDiplomacyConflictEvidence,
    ObserverDiplomacyConflictEvidenceReadPort,
    ObserverDiplomacyConflictOccurrence,
)
from simulation.observer_v4_facts import (
    ObserverV4FactAvailability,
    ObserverV4FactFamily,
    ObserverV4Facts,
    ObserverV4RouteRow,
)

__all__ = [
    "ObserverDiplomacyConflictQuery",
    "ObserverDiplomacyConflictReadService",
]

_LOGGER = get_logger("api.observer_diplomacy_conflict_service")
_REVISION_VERSION: Final[str] = "observer-diplomacy-conflict-revision-v1"
_DIPLOMACY_FAMILIES: Final[frozenset[ObserverDiplomacyConflictFamily]] = frozenset(
    {
        ObserverDiplomacyConflictFamily.REPRESENTATIVES,
        ObserverDiplomacyConflictFamily.DIPLOMATIC_COMMUNICATION,
        ObserverDiplomacyConflictFamily.DIPLOMATIC_AGREEMENTS,
        ObserverDiplomacyConflictFamily.TREATIES,
        ObserverDiplomacyConflictFamily.CEASEFIRES,
    }
)
_BORDERS_FAMILIES: Final[frozenset[ObserverDiplomacyConflictFamily]] = frozenset(
    {
        ObserverDiplomacyConflictFamily.TERRITORIAL_CLAIMS,
        ObserverDiplomacyConflictFamily.DISPUTED_CLAIMS,
        ObserverDiplomacyConflictFamily.BORDER_AGREEMENTS,
        ObserverDiplomacyConflictFamily.PHYSICAL_CONTROL,
        ObserverDiplomacyConflictFamily.ANALYTICAL_SOCIETY_BOUNDARY,
    }
)
_PROOF_REQUIRED: Final[frozenset[ObserverDiplomacyConflictFamily]] = frozenset(
    {
        *_BORDERS_FAMILIES,
        ObserverDiplomacyConflictFamily.ORGANIZED_CONFLICT,
        ObserverDiplomacyConflictFamily.MOVEMENT_GROUPS,
    }
)
_NATIVE_TREATY_FAMILIES: Final[frozenset[ObserverDiplomacyConflictFamily]] = frozenset(
    {
        ObserverDiplomacyConflictFamily.TREATIES,
        ObserverDiplomacyConflictFamily.CEASEFIRES,
        ObserverDiplomacyConflictFamily.DIPLOMATIC_AGREEMENTS,
    }
)
_SELECTABLE: Final[frozenset[ObserverDiplomacyConflictFamily]] = frozenset(
    {
        ObserverDiplomacyConflictFamily.BORDER_AGREEMENTS,
        ObserverDiplomacyConflictFamily.DIPLOMATIC_AGREEMENTS,
        ObserverDiplomacyConflictFamily.TREATIES,
        ObserverDiplomacyConflictFamily.CEASEFIRES,
        ObserverDiplomacyConflictFamily.ORGANIZED_CONFLICT,
    }
)


@dataclass(frozen=True, slots=True)
class ObserverDiplomacyConflictQuery:
    tick: int
    through_sequence: int | None = None
    cursor: str | None = None
    revision: str | None = None
    limit: int = MAX_OBSERVER_DIPLOMACY_CONFLICT_ROWS


@dataclass(frozen=True, slots=True)
class _Boundary:
    tick: int
    through_sequence: int | None
    predecessor_commit_hash: str


@dataclass(frozen=True, slots=True)
class _Snapshot:
    value: object | None
    error: str | None = None


def _canonical(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")


def _digest64(value: object) -> str | None:
    for name in ("digest", "snapshot_digest", "input_revision"):
        candidate = getattr(value, name, None)
        if isinstance(candidate, str) and len(candidate) == 64:
            return candidate
    return None


def _publication_id(value: object) -> str | None:
    candidate = getattr(value, "publication_id", None)
    return candidate if isinstance(candidate, str) and candidate else None


def _rows_revision(
    run_id: str,
    spec: ObserverDiplomacyConflictFamilySpec,
    boundary: _Boundary,
    rows: tuple[ObserverDiplomacyConflictRowOut, ...],
    source_fingerprint: str,
    evidence_digest: str | None,
) -> str:
    payload = {
        "v": _REVISION_VERSION,
        "run_id": run_id,
        "family": spec.family.value,
        "authority": spec.authority.value,
        "boundary": {
            "tick": boundary.tick,
            "through_sequence": boundary.through_sequence,
        },
        "source": source_fingerprint,
        "evidence": evidence_digest,
        "rows": [row.model_dump(mode="json") for row in rows],
    }
    return hashlib.sha256(_canonical(payload)).hexdigest()


def _anchor_token(
    kind: Literal["border_location_token", "migration_location_token"], token: str
) -> ObserverDiplomacyConflictAnchorOut:
    return ObserverDiplomacyConflictAnchorOut(anchor_type=kind, token=token)


def _anchor_location(
    kind: Literal["location_id"], location_id: str
) -> ObserverDiplomacyConflictAnchorOut:
    return ObserverDiplomacyConflictAnchorOut(anchor_type=kind, location_id=location_id)


def _anchor_route(
    route_key: str, origin: str, destination: str
) -> ObserverDiplomacyConflictAnchorOut:
    return ObserverDiplomacyConflictAnchorOut(
        anchor_type="route_edge",
        route_key=route_key,
        origin_id=origin,
        destination_id=destination,
    )


def _row(
    row_id: str,
    *,
    kind: str,
    status: str,
    start_tick: int | None = None,
    end_tick: int | None = None,
    attribution: tuple[str, ...] = (),
    anchors: tuple[ObserverDiplomacyConflictAnchorOut, ...] = (),
    truncated: bool = False,
) -> ObserverDiplomacyConflictRowOut:
    return ObserverDiplomacyConflictRowOut(
        row_id=row_id[:128],
        kind=kind,
        status=status,
        start_tick=start_tick,
        end_tick=end_tick,
        attribution=tuple(item[:128] for item in attribution[:8]),
        anchors=tuple(anchors[:8]),
        truncated=truncated,
    )


class ObserverDiplomacyConflictReadService:
    """Read-only bounded service for the additive diplomacy/conflict GETs."""

    __slots__ = (
        "_borders_reader",
        "_cursor",
        "_diplomacy",
        "_evidence",
        "_max_page_size",
        "_migration_reader",
        "_observer",
        "_organized_conflict",
        "_representation",
    )

    def __init__(
        self,
        observer: ObserverReadService,
        *,
        borders_reader: object | None,
        diplomacy_reader: object | None,
        organized_conflict_reader: object | None,
        migration_reader: object | None,
        representation_reader: object | None,
        evidence_reader: ObserverDiplomacyConflictEvidenceReadPort | None,
        cursor_codec: ObserverDiplomacyConflictCursorCodec | None,
        max_page_size: int,
    ) -> None:
        if not hasattr(observer, "resolve_v4_history"):
            raise TypeError("service requires a V4 history resolver")
        if type(max_page_size) is not int or max_page_size < 1:
            raise ValueError("max_page_size must be positive")
        self._observer = observer
        self._borders_reader = borders_reader
        self._diplomacy = diplomacy_reader
        self._organized_conflict = organized_conflict_reader
        self._migration_reader = migration_reader
        self._representation = representation_reader
        self._evidence = evidence_reader
        self._cursor = cursor_codec
        self._max_page_size = max_page_size

    async def read(
        self,
        run_id: str,
        spec: ObserverDiplomacyConflictFamilySpec,
        query: ObserverDiplomacyConflictQuery,
    ) -> ObserverDiplomacyConflictEnvelopeOut:
        if query.limit < 1 or query.limit > min(
            MAX_OBSERVER_DIPLOMACY_CONFLICT_ROWS, self._max_page_size
        ):
            raise bad_request(code="invalid_observer_diplomacy_query", run_id=run_id)
        boundary, history = await self._scope(run_id, spec, query)
        evidence = await self._evidence_for(run_id, boundary)
        rows, coverage, fingerprint = await self._project(
            run_id, spec, boundary, history, evidence
        )
        revision = _rows_revision(
            run_id,
            spec,
            boundary,
            rows,
            fingerprint,
            None if evidence is None else evidence.digest(),
        )
        if query.revision is not None and query.revision != revision:
            raise conflict(code="observer_diplomacy_revision_mismatch", run_id=run_id)
        if coverage.status not in {"available", "partial", "empty"}:
            return self._envelope(
                run_id,
                spec,
                boundary,
                coverage=coverage,
                revision=None,
                rows=(),
                next_cursor=None,
            )
        after_key, cursor_boundary, cursor_revision = self._decode_cursor(
            run_id, spec, query, "overview", None
        )
        if cursor_boundary is not None and (
            cursor_boundary != (boundary.tick, boundary.through_sequence)
            or cursor_revision != revision
        ):
            raise conflict(code="observer_diplomacy_cursor_scope", run_id=run_id)
        ordered = tuple(sorted(rows, key=lambda item: item.row_id))
        start = 0
        if after_key is not None:
            keys = [item.row_id for item in ordered]
            if after_key not in keys:
                raise bad_request(
                    code="invalid_observer_diplomacy_query", run_id=run_id
                )
            start = keys.index(after_key) + 1
        selected = list(ordered[start : start + query.limit])
        next_cursor = None
        if start + len(selected) < len(ordered) and selected:
            next_cursor = self._encode_cursor(
                run_id,
                spec,
                boundary,
                revision,
                "overview",
                None,
                selected[-1].row_id,
            )
        selected_tuple = tuple(selected)
        # Trim to the hard byte cap without dropping validated metadata.
        while selected_tuple:
            envelope = self._envelope(
                run_id,
                spec,
                boundary,
                coverage=coverage,
                revision=revision,
                rows=selected_tuple,
                next_cursor=next_cursor,
            )
            encoded = envelope.model_dump_json().encode("utf-8")
            if len(encoded) <= MAX_OBSERVER_DIPLOMACY_CONFLICT_BYTES:
                return envelope
            selected_tuple = selected_tuple[:-1]
        return self._envelope(
            run_id,
            spec,
            boundary,
            coverage=coverage,
            revision=revision,
            rows=(),
            next_cursor=None,
        )

    async def read_lineage(
        self,
        run_id: str,
        spec: ObserverDiplomacyConflictFamilySpec,
        row_id: str,
        query: ObserverDiplomacyConflictQuery,
    ) -> ObserverDiplomacyConflictLineageOut:
        if not spec.selectable or spec.family not in _SELECTABLE:
            raise not_found(code="observer_diplomacy_lineage_unknown", run_id=run_id)
        if query.limit < 1 or query.limit > min(
            MAX_OBSERVER_DIPLOMACY_CONFLICT_ROWS, self._max_page_size
        ):
            raise bad_request(code="invalid_observer_diplomacy_query", run_id=run_id)
        boundary, history = await self._scope(run_id, spec, query)
        evidence = await self._evidence_for(run_id, boundary)
        rows, coverage, fingerprint = await self._project(
            run_id, spec, boundary, history, evidence
        )
        revision = _rows_revision(
            run_id,
            spec,
            boundary,
            rows,
            fingerprint,
            None if evidence is None else evidence.digest(),
        )
        if query.revision is not None and query.revision != revision:
            raise conflict(code="observer_diplomacy_revision_mismatch", run_id=run_id)
        if coverage.status not in {"available", "partial", "empty"}:
            raise conflict(code="observer_diplomacy_lineage_unavailable", run_id=run_id)
        if row_id not in {item.row_id for item in rows}:
            raise not_found(code="observer_diplomacy_row_unknown", run_id=run_id)
        after_key, cursor_boundary, cursor_revision = self._decode_cursor(
            run_id, spec, query, "lineage", row_id
        )
        if cursor_boundary is not None and (
            cursor_boundary != (boundary.tick, boundary.through_sequence)
            or cursor_revision != revision
        ):
            raise conflict(code="observer_diplomacy_cursor_scope", run_id=run_id)
        links, unavailable = await self._lineage_links(
            run_id, spec, row_id, evidence, history
        )
        start = 0
        if after_key is not None:
            keys = [self._link_key(item) for item in links]
            if after_key not in keys:
                raise bad_request(
                    code="invalid_observer_diplomacy_query", run_id=run_id
                )
            start = keys.index(after_key) + 1
        selected = list(links[start : start + query.limit])
        next_cursor = None
        if start + len(selected) < len(links) and selected:
            next_cursor = self._encode_cursor(
                run_id,
                spec,
                boundary,
                revision,
                "lineage",
                row_id,
                self._link_key(selected[-1]),
            )
        return ObserverDiplomacyConflictLineageOut(
            run_id=run_id,
            family=spec.family.value,
            authority=spec.authority.value,
            tick=boundary.tick,
            through_sequence=boundary.through_sequence,
            publication_boundary=(
                boundary.tick if boundary.through_sequence is None else None
            ),
            revision=revision,
            coverage=coverage,
            row_id=row_id,
            items=(),
            links=tuple(selected),
            unavailable_link_count=unavailable,
            next_cursor=next_cursor,
        )

    async def _scope(
        self,
        run_id: str,
        spec: ObserverDiplomacyConflictFamilySpec,
        query: ObserverDiplomacyConflictQuery,
    ) -> tuple[_Boundary, object]:
        if query.through_sequence is not None and query.tick is None:
            raise bad_request(code="incomplete_event_cursor", run_id=run_id)
        objective_family = (
            ObserverV4FactFamily.ROUTES
            if spec.family is ObserverDiplomacyConflictFamily.ROUTE_BLOCKAGES
            else None
        )
        history = await self._observer.resolve_v4_history(
            run_id,
            tick=query.tick,
            through_sequence=query.through_sequence,
            family=objective_family,
            require_visible_event=query.through_sequence is not None,
        )
        proof = history.v4_proof
        if proof is None:
            raise service_unavailable(code="observer_diplomacy_source_invalid")
        resolved_tick = proof.resolved_tick
        resolved_sequence = proof.resolved_through_sequence
        if query.through_sequence is not None and resolved_sequence is not None:
            if (
                query.tick != resolved_tick
                or query.through_sequence != resolved_sequence
            ):
                raise conflict(code="observer_diplomacy_scope_mismatch", run_id=run_id)
        if query.through_sequence is not None and resolved_sequence is None:
            expected = query.tick + 1
            if resolved_tick != expected:
                raise conflict(code="observer_diplomacy_scope_mismatch", run_id=run_id)
        boundary = _Boundary(
            tick=resolved_tick,
            through_sequence=resolved_sequence,
            predecessor_commit_hash=proof.predecessor_commit_hash or "0" * 64,
        )
        return boundary, history

    async def _evidence_for(
        self, run_id: str, boundary: _Boundary
    ) -> ObserverDiplomacyConflictEvidence | None:
        if self._evidence is None:
            return None
        if boundary.through_sequence is not None:
            return None
        try:
            evidence = await asyncio.to_thread(
                self._evidence.read, run_id, boundary.tick
            )
        except ValueError as exc:
            raise service_unavailable(code="observer_diplomacy_source_invalid") from exc
        _LOGGER.info(
            "observer_diplomacy_evidence_read",
            run_id=run_id,
            boundary_tick=boundary.tick,
            found=evidence is not None,
        )
        return evidence

    async def _project(
        self,
        run_id: str,
        spec: ObserverDiplomacyConflictFamilySpec,
        boundary: _Boundary,
        history: object,
        evidence: ObserverDiplomacyConflictEvidence | None,
    ) -> tuple[
        tuple[ObserverDiplomacyConflictRowOut, ...],
        ObserverDiplomacyConflictCoverageOut,
        str,
    ]:
        family = spec.family
        if family is ObserverDiplomacyConflictFamily.ROUTE_BLOCKAGES:
            return self._routes(history, boundary)
        if boundary.through_sequence is not None:
            if family is ObserverDiplomacyConflictFamily.DIPLOMATIC_COMMUNICATION:
                return self._deliveries(evidence, boundary)
            return (
                (),
                self._coverage_unavailable("outside_coverage", "boundary_not_retained"),
                "prefix",
            )
        if family in _DIPLOMACY_FAMILIES:
            return await self._diplomacy_family(run_id, spec, boundary, evidence)
        if evidence is None:
            reader = self._reader_for(family)
            return (
                (),
                self._coverage_unavailable(
                    "disabled" if reader is None else "not_captured",
                    "source_unconfigured" if reader is None else "source_missing",
                ),
                "missing",
            )
        anchor = evidence.source(self._source_family(family))
        if anchor is None:
            return (
                (),
                self._coverage_unavailable("not_captured", "source_missing"),
                "missing",
            )
        snapshot = await self._read_native(family, run_id)
        if snapshot.value is None:
            return (
                (),
                self._coverage_unavailable(
                    "not_captured", snapshot.error or "source_missing"
                ),
                "missing",
            )
        if _digest64(snapshot.value) != anchor.digest:
            return (
                (),
                self._coverage_unavailable("outside_coverage", "unprovable_as_of"),
                "mismatch",
            )
        if family in _BORDERS_FAMILIES:
            return self._borders(snapshot.value, spec, evidence)
        if family is ObserverDiplomacyConflictFamily.ORGANIZED_CONFLICT:
            return self._conflict(snapshot.value, evidence)
        if family is ObserverDiplomacyConflictFamily.MOVEMENT_GROUPS:
            return self._migration(snapshot.value, evidence)
        raise service_unavailable(code="observer_diplomacy_source_invalid")

    async def _diplomacy_family(
        self,
        run_id: str,
        spec: ObserverDiplomacyConflictFamilySpec,
        boundary: _Boundary,
        evidence: ObserverDiplomacyConflictEvidence | None,
    ) -> tuple[
        tuple[ObserverDiplomacyConflictRowOut, ...],
        ObserverDiplomacyConflictCoverageOut,
        str,
    ]:
        family = spec.family
        if family is ObserverDiplomacyConflictFamily.REPRESENTATIVES:
            if self._representation is None:
                return (
                    (),
                    self._coverage_unavailable("disabled", "source_unconfigured"),
                    "missing",
                )
            snapshot = await self._read_native(family, run_id)
            if snapshot.value is None:
                return (
                    (),
                    self._coverage_unavailable(
                        "not_captured", snapshot.error or "source_missing"
                    ),
                    "missing",
                )
            if int(getattr(snapshot.value, "generated_tick", -1)) != boundary.tick:
                return (
                    (),
                    self._coverage_unavailable(
                        "outside_coverage", "boundary_not_retained"
                    ),
                    "boundary",
                )
            return self._representatives(snapshot.value)
        if family is ObserverDiplomacyConflictFamily.DIPLOMATIC_COMMUNICATION:
            return self._deliveries(evidence, boundary)
        if self._diplomacy is None:
            return (
                (),
                self._coverage_unavailable("disabled", "source_unconfigured"),
                "missing",
            )
        snapshot = await self._read_native(family, run_id)
        if snapshot.value is None:
            return (
                (),
                self._coverage_unavailable(
                    "not_captured", snapshot.error or "source_missing"
                ),
                "missing",
            )
        if int(getattr(snapshot.value, "window_end", -1)) != boundary.tick:
            return (
                (),
                self._coverage_unavailable("outside_coverage", "boundary_not_retained"),
                "boundary",
            )
        return self._diplomacy_rows(snapshot.value, family)

    def _routes(
        self, history: object, boundary: _Boundary
    ) -> tuple[
        tuple[ObserverDiplomacyConflictRowOut, ...],
        ObserverDiplomacyConflictCoverageOut,
        str,
    ]:
        facts = getattr(history, "v4_facts", None)
        if type(facts) is not ObserverV4Facts:
            raise service_unavailable(code="observer_diplomacy_source_invalid")
        if facts.availability is ObserverV4FactAvailability.FEATURE_DISABLED:
            return (
                (),
                self._coverage_unavailable("disabled", "feature_disabled"),
                "disabled",
            )
        rows = tuple(
            _row(
                row.key,
                kind="route_blockage",
                status="closed",
                attribution=(row.blockage_cause,),
                anchors=(_anchor_route(row.key, row.origin_id, row.destination_id),),
            )
            for row in facts.rows
            if type(row) is ObserverV4RouteRow and row.status == "closed"
        )
        coverage = self._coverage_available(
            "partial" if boundary.through_sequence is not None else "complete",
            boundary,
        )
        fingerprint = hashlib.sha256(
            _canonical([row.model_dump(mode="json") for row in rows])
        ).hexdigest()
        return rows, coverage, fingerprint

    def _representatives(
        self, snapshot: object
    ) -> tuple[
        tuple[ObserverDiplomacyConflictRowOut, ...],
        ObserverDiplomacyConflictCoverageOut,
        str,
    ]:
        mandates = tuple(getattr(snapshot, "mandates", ()) or ())
        rows = tuple(
            _row(
                str(row.mandate_id),
                kind="representative",
                status=str(row.status),
                attribution=tuple(
                    item
                    for item in (
                        getattr(row, "owner_token", None),
                        getattr(row, "representative_token", None),
                    )
                    if isinstance(item, str) and item
                ),
            )
            for row in sorted(mandates, key=lambda item: str(item.mandate_id))
        )
        coverage = self._coverage_available(
            "complete"
            if str(getattr(snapshot, "coverage", "")) == "complete"
            else "partial",
            _Boundary(
                int(getattr(snapshot, "generated_tick", 0)),
                None,
                _digest64(snapshot) or "0" * 64,
            ),
        )
        return rows, coverage, _digest64(snapshot) or "representatives"

    def _diplomacy_rows(
        self,
        snapshot: object,
        family: ObserverDiplomacyConflictFamily,
    ) -> tuple[
        tuple[ObserverDiplomacyConflictRowOut, ...],
        ObserverDiplomacyConflictCoverageOut,
        str,
    ]:
        rows: list[ObserverDiplomacyConflictRowOut] = []
        if family is ObserverDiplomacyConflictFamily.DIPLOMATIC_AGREEMENTS:
            for item in sorted(
                (
                    row
                    for row in getattr(snapshot, "instruments", ()) or ()
                    if getattr(row, "instrument_kind", None) == "agreement"
                ),
                key=lambda row: str(row.instrument_id),
            ):
                rows.append(
                    _row(
                        str(item.instrument_id),
                        kind="diplomatic_agreement",
                        status="ended"
                        if getattr(item, "end_tick", None) is not None
                        else "open",
                        start_tick=int(getattr(item, "opened_tick", 0)),
                        end_tick=getattr(item, "end_tick", None),
                        attribution=self._party_attribution(item),
                    )
                )
        else:
            subject = (
                "ceasefire"
                if family is ObserverDiplomacyConflictFamily.CEASEFIRES
                else None
            )
            for item in sorted(
                getattr(snapshot, "treaties", ()) or (),
                key=lambda row: str(row.treaty_id),
            ):
                is_ceasefire = getattr(item, "subject_kind", None) == "ceasefire"
                if subject == "ceasefire" and not is_ceasefire:
                    continue
                if subject is None and is_ceasefire:
                    continue
                rows.append(
                    _row(
                        str(item.treaty_id),
                        kind="ceasefire" if is_ceasefire else "treaty",
                        status=str(getattr(item, "status", "unknown")),
                        start_tick=int(getattr(item, "opened_tick", 0)),
                        end_tick=int(getattr(item, "last_tick", 0)),
                        attribution=self._party_attribution(item),
                    )
                )
        coverage = self._coverage_available(
            "complete"
            if str(getattr(snapshot, "coverage", "")) == "complete"
            else "partial",
            _Boundary(
                int(getattr(snapshot, "window_end", 0)),
                None,
                _digest64(snapshot) or "0" * 64,
            ),
        )
        return tuple(rows), coverage, _digest64(snapshot) or family.value

    def _deliveries(
        self,
        evidence: ObserverDiplomacyConflictEvidence | None,
        boundary: _Boundary,
    ) -> tuple[
        tuple[ObserverDiplomacyConflictRowOut, ...],
        ObserverDiplomacyConflictCoverageOut,
        str,
    ]:
        if evidence is None:
            return (
                (),
                self._coverage_unavailable("not_captured", "source_missing"),
                "missing",
            )
        complete = evidence.complete
        rows = tuple(
            _row(
                item.row_id,
                kind=item.act,
                status="delivered" if item.complete else "partial",
                start_tick=item.tick,
                end_tick=item.tick,
                attribution=(item.sender_token, item.recipient_token),
                anchors=(
                    ()
                    if item.location_token is None
                    else (_anchor_token("border_location_token", item.location_token),)
                ),
                truncated=not item.complete,
            )
            for item in evidence.deliveries
            if boundary.through_sequence is None
            or (item.tick, item.sequence)
            <= (
                boundary.tick,
                boundary.through_sequence,
            )
        )
        coverage = self._coverage_available(
            "complete" if complete else "partial", boundary
        )
        return rows, coverage, evidence.digest()

    def _borders(
        self,
        snapshot: object,
        spec: ObserverDiplomacyConflictFamilySpec,
        evidence: ObserverDiplomacyConflictEvidence,
    ) -> tuple[
        tuple[ObserverDiplomacyConflictRowOut, ...],
        ObserverDiplomacyConflictCoverageOut,
        str,
    ]:
        family = spec.family
        rows: list[ObserverDiplomacyConflictRowOut] = []
        if family in {
            ObserverDiplomacyConflictFamily.TERRITORIAL_CLAIMS,
            ObserverDiplomacyConflictFamily.BORDER_AGREEMENTS,
        }:
            witness = self._domain_witnesses(snapshot)
        if family is ObserverDiplomacyConflictFamily.TERRITORIAL_CLAIMS:
            for item in sorted(
                getattr(snapshot, "claims", ()) or (),
                key=lambda row: str(row.claim_token),
            ):
                rows.append(
                    _row(
                        str(item.claim_token),
                        kind="claim",
                        status=str(item.status),
                        attribution=(str(item.owner_token),),
                        anchors=tuple(
                            _anchor_token("border_location_token", token)
                            for token in getattr(item, "location_tokens", ())
                        ),
                    )
                )
        elif family is ObserverDiplomacyConflictFamily.DISPUTED_CLAIMS:
            for item in sorted(
                getattr(snapshot, "disputes", ()) or (),
                key=lambda row: str(row.dispute_token),
            ):
                rows.append(
                    _row(
                        str(item.dispute_token),
                        kind="dispute",
                        status=str(item.status),
                        attribution=(
                            str(item.domain_token),
                            str(item.counterparty_token),
                        ),
                        anchors=tuple(
                            _anchor_token("border_location_token", token)
                            for token in getattr(item, "contested_location_tokens", ())
                        ),
                    )
                )
        elif family is ObserverDiplomacyConflictFamily.BORDER_AGREEMENTS:
            for item in sorted(
                getattr(snapshot, "agreements", ()) or (),
                key=lambda row: str(row.agreement_token),
            ):
                place = witness.get(str(getattr(item, "domain_token", "")))
                rows.append(
                    _row(
                        str(item.agreement_token),
                        kind="border_agreement",
                        status=str(item.status),
                        start_tick=getattr(item, "effective_tick", None),
                        end_tick=getattr(item, "expiry_tick", None),
                        attribution=(
                            str(item.domain_token),
                            str(item.counterparty_token),
                        ),
                        anchors=(
                            ()
                            if place is None
                            else (_anchor_token("border_location_token", place),)
                        ),
                    )
                )
        elif family is ObserverDiplomacyConflictFamily.PHYSICAL_CONTROL:
            for index, item in enumerate(
                sorted(
                    getattr(snapshot, "physical", ()) or (),
                    key=lambda row: (
                        int(getattr(row, "window_start", 0)),
                        str(getattr(row, "location_token", "")),
                    ),
                )
            ):
                rows.append(
                    _row(
                        (
                            f"physical:"
                            f"{int(getattr(item, 'window_start', 0)):010d}:"
                            f"{index:06d}"
                        ),
                        kind="physical_control",
                        status=str(getattr(item, "classification", "unknown")),
                        start_tick=int(getattr(item, "window_start", 0)),
                        end_tick=int(getattr(item, "window_end", 0)),
                        anchors=(
                            _anchor_token(
                                "border_location_token", str(item.location_token)
                            ),
                        ),
                    )
                )
        elif family is ObserverDiplomacyConflictFamily.ANALYTICAL_SOCIETY_BOUNDARY:
            for item in sorted(
                getattr(snapshot, "patterns", ()) or (),
                key=lambda row: str(row.pattern_token),
            ):
                rows.append(
                    _row(
                        str(item.pattern_token),
                        kind="analytical_society_boundary",
                        status=str(item.pattern),
                        attribution=(str(item.domain_token),),
                        anchors=tuple(
                            _anchor_token("border_location_token", token)
                            for token in getattr(item, "location_tokens", ())
                        ),
                    )
                )
        coverage = self._coverage_available(
            "complete"
            if str(getattr(getattr(snapshot, "summary", None), "coverage", ""))
            == "complete"
            else "partial",
            _Boundary(
                evidence.boundary_tick,
                None,
                evidence.predecessor_commit_hash,
            ),
        )
        return tuple(rows), coverage, _digest64(snapshot) or evidence.digest()

    def _conflict(
        self,
        snapshot: object,
        evidence: ObserverDiplomacyConflictEvidence,
    ) -> tuple[
        tuple[ObserverDiplomacyConflictRowOut, ...],
        ObserverDiplomacyConflictCoverageOut,
        str,
    ]:
        rows = tuple(
            _row(
                str(item.episode_id),
                kind="organized_conflict",
                status=str(item.classification),
                start_tick=int(item.start_tick),
                end_tick=int(item.end_tick),
                attribution=tuple(getattr(item, "participant_tokens", ()) or ()),
            )
            for item in sorted(
                getattr(snapshot, "episodes", ()) or (),
                key=lambda row: str(row.episode_id),
            )
            if getattr(item, "classification", None)
            in {"coordinated_conflict", "persistent_inter_group_conflict"}
        )
        coverage = self._coverage_available(
            "complete"
            if str(getattr(snapshot, "coverage", "")) == "complete"
            else "partial",
            _Boundary(evidence.boundary_tick, None, evidence.predecessor_commit_hash),
        )
        return rows, coverage, _digest64(snapshot) or evidence.digest()

    def _migration(
        self,
        snapshot: object,
        evidence: ObserverDiplomacyConflictEvidence,
    ) -> tuple[
        tuple[ObserverDiplomacyConflictRowOut, ...],
        ObserverDiplomacyConflictCoverageOut,
        str,
    ]:
        rows = tuple(
            _row(
                str(item.wave_token),
                kind="movement_group",
                status="analytical",
                start_tick=int(item.start_tick),
                end_tick=int(item.end_tick),
                attribution=tuple(getattr(item, "participant_tokens", ()) or ()),
                anchors=tuple(
                    [
                        _anchor_token(
                            "migration_location_token", str(item.origin_token)
                        ),
                        _anchor_token(
                            "migration_location_token", str(item.destination_token)
                        ),
                    ]
                ),
            )
            for item in sorted(
                getattr(snapshot, "waves", ()) or (),
                key=lambda row: str(row.wave_token),
            )
        )
        summary = getattr(snapshot, "summary", None)
        coverage_status = (
            str(getattr(summary, "coverage", "")) if summary is not None else "partial"
        )
        coverage = self._coverage_available(
            "complete" if coverage_status == "complete" else "partial",
            _Boundary(evidence.boundary_tick, None, evidence.predecessor_commit_hash),
        )
        return rows, coverage, _digest64(snapshot) or "migration"

    async def _lineage_links(
        self,
        run_id: str,
        spec: ObserverDiplomacyConflictFamilySpec,
        row_id: str,
        evidence: ObserverDiplomacyConflictEvidence | None,
        history: object,
    ) -> tuple[tuple[ObserverDiplomacyConflictLineageLinkOut, ...], int]:
        links: list[ObserverDiplomacyConflictLineageLinkOut] = []
        unavailable = 0
        if evidence is not None:
            for item in evidence.links_for(row_id):
                event = None
                if item.occurrence is not None:
                    event = await self._resolve_occurrence(run_id, item.occurrence)
                    if event is None:
                        if item.from_version_id and item.to_version_id:
                            links.append(
                                ObserverDiplomacyConflictLineageLinkOut(
                                    relation=item.link_kind,  # type: ignore[arg-type]
                                    from_version_id=item.from_version_id,
                                    to_version_id=item.to_version_id,
                                    episode_id=item.episode_id,
                                )
                            )
                        unavailable += 1
                        continue
                links.append(
                    ObserverDiplomacyConflictLineageLinkOut(
                        relation=item.link_kind,  # type: ignore[arg-type]
                        from_version_id=item.from_version_id,
                        to_version_id=item.to_version_id,
                        episode_id=item.episode_id,
                        event=event,
                    )
                )
        elif spec.family in _NATIVE_TREATY_FAMILIES:
            native = await self._read_native(spec.family, run_id)
            if native.value is not None:
                for version in getattr(native.value, "treaty_versions", ()) or ():
                    for parent in getattr(version, "parent_version_ids", ()) or ():
                        links.append(
                            ObserverDiplomacyConflictLineageLinkOut(
                                relation="predecessor_version",
                                from_version_id=str(parent),
                                to_version_id=str(version.version_id),
                            )
                        )
        links.sort(
            key=lambda item: (
                0 if item.relation == "predecessor_version" else 1,
                (item.from_version_id or "", item.to_version_id or ""),
                -1 if item.event is None else item.event.tick,
                -1 if item.event is None else item.event.sequence,
                item.relation,
            )
        )
        return tuple(links[:MAX_OBSERVER_DIPLOMACY_CONFLICT_LINKS]), unavailable

    async def _resolve_occurrence(
        self, run_id: str, occurrence: ObserverDiplomacyConflictOccurrence
    ) -> ObserverDiplomacyConflictEventOut | None:
        try:
            history = await self._observer.resolve_v4_history(
                run_id,
                tick=occurrence.tick,
                through_sequence=occurrence.sequence,
                family=None,
                require_visible_event=True,
            )
        except Exception:
            return None
        for event in getattr(history, "events", ()):
            if (
                str(getattr(getattr(event, "event_id", None), "value", ""))
                != occurrence.event_id
            ):
                continue
            if int(getattr(event, "tick", -1)) != occurrence.tick:
                continue
            if int(getattr(event, "sequence", -1)) != occurrence.sequence:
                continue
            details = getattr(event, "details", None)
            event_type = getattr(details, "kind", None)
            if not isinstance(event_type, str) or not event_type:
                return None
            return ObserverDiplomacyConflictEventOut(
                tick=occurrence.tick,
                sequence=occurrence.sequence,
                event_type=event_type,
                display_code=event_type,
            )
        return None

    async def _read_native(
        self, family: ObserverDiplomacyConflictFamily, run_id: str
    ) -> _Snapshot:
        reader = self._reader_for(family)
        if reader is None:
            return _Snapshot(None, "source_unconfigured")
        method = getattr(reader, "read_snapshot", None) or getattr(
            reader, "snapshot", None
        )
        if method is None:
            return _Snapshot(None, "source_unconfigured")
        try:
            value = await asyncio.to_thread(method, run_id)
        except TypeError:
            try:
                value = await asyncio.to_thread(method, run_id, None)
            except Exception:  # pragma: no cover - defensive
                _LOGGER.warning(
                    "observer_diplomacy_native_read_failed family=%s code=read_error",
                    family.value,
                )
                return _Snapshot(None, "source_missing")
            else:
                return _Snapshot(value)
        except ValueError:
            return _Snapshot(None, "source_missing")
        except Exception:
            _LOGGER.warning(
                "observer_diplomacy_native_read_failed family=%s code=read_error",
                family.value,
            )
            return _Snapshot(None, "source_missing")
        return _Snapshot(value)

    def _reader_for(self, family: ObserverDiplomacyConflictFamily) -> object | None:
        if family in _BORDERS_FAMILIES:
            return self._borders_reader
        if family is ObserverDiplomacyConflictFamily.ORGANIZED_CONFLICT:
            return self._organized_conflict
        if family is ObserverDiplomacyConflictFamily.MOVEMENT_GROUPS:
            return self._migration_reader
        if family is ObserverDiplomacyConflictFamily.REPRESENTATIVES:
            return self._representation
        return self._diplomacy

    def _source_family(self, family: ObserverDiplomacyConflictFamily) -> str:
        if family in _BORDERS_FAMILIES:
            return "borders"
        if family is ObserverDiplomacyConflictFamily.ORGANIZED_CONFLICT:
            return "organized_conflict"
        if family is ObserverDiplomacyConflictFamily.MOVEMENT_GROUPS:
            return "migration"
        return "diplomacy"

    def _any_reader(self) -> bool:
        return any(
            reader is not None
            for reader in (
                self._borders_reader,
                self._diplomacy,
                self._organized_conflict,
                self._migration_reader,
                self._representation,
            )
        )

    def _domain_witnesses(self, snapshot: object) -> dict[str, str]:
        witnesses: dict[str, set[str]] = {}
        for item in getattr(snapshot, "claims", ()) or ():
            witnesses.setdefault(str(item.domain_token), set()).update(
                str(token) for token in getattr(item, "location_tokens", ())
            )
        return {
            domain: next(iter(tokens))
            for domain, tokens in witnesses.items()
            if len(tokens) == 1
        }

    @staticmethod
    def _party_attribution(item: object) -> tuple[str, ...]:
        parties = tuple(getattr(item, "party_tokens", ()) or ())
        owner = getattr(item, "owner_token", None)
        tokens = ([str(owner)] if isinstance(owner, str) and owner else []) + [
            str(party) for party in parties
        ]
        return tuple(dict.fromkeys(tokens))[:8]

    def _coverage_available(
        self, completeness: Literal["complete", "partial"], boundary: _Boundary
    ) -> ObserverDiplomacyConflictCoverageOut:
        partial = completeness == "partial" or boundary.through_sequence is not None
        return ObserverDiplomacyConflictCoverageOut(
            status="partial" if partial else "available",
            completeness="partial" if partial else "complete",
            publication_boundary=(
                boundary.tick if boundary.through_sequence is None else None
            ),
        )

    @staticmethod
    def _coverage_unavailable(
        status: Literal["disabled", "not_captured", "outside_coverage", "unavailable"],
        reason: str,
    ) -> ObserverDiplomacyConflictCoverageOut:
        return ObserverDiplomacyConflictCoverageOut(status=status, reason=reason)

    def _envelope(
        self,
        run_id: str,
        spec: ObserverDiplomacyConflictFamilySpec,
        boundary: _Boundary,
        *,
        coverage: ObserverDiplomacyConflictCoverageOut,
        revision: str | None,
        rows: tuple[ObserverDiplomacyConflictRowOut, ...],
        next_cursor: str | None,
    ) -> ObserverDiplomacyConflictEnvelopeOut:
        return ObserverDiplomacyConflictEnvelopeOut(
            run_id=run_id,
            family=spec.family.value,
            authority=spec.authority.value,
            tick=boundary.tick,
            through_sequence=boundary.through_sequence,
            publication_boundary=(
                boundary.tick if boundary.through_sequence is None else None
            ),
            revision=revision,
            coverage=coverage,
            items=rows,
            next_cursor=next_cursor,
        )

    def _encode_cursor(
        self,
        run_id: str,
        spec: ObserverDiplomacyConflictFamilySpec,
        boundary: _Boundary,
        revision: str,
        purpose: str,
        row_id: str | None,
        after_key: str,
    ) -> str | None:
        if self._cursor is None:
            return None
        return self._cursor.encode(
            purpose=purpose,
            run_id=run_id,
            family=spec.family.value,
            revision=revision,
            boundary_tick=boundary.tick,
            boundary_sequence=boundary.through_sequence,
            row_id=row_id,
            after_key=after_key,
        )

    def _decode_cursor(
        self,
        run_id: str,
        spec: ObserverDiplomacyConflictFamilySpec,
        query: ObserverDiplomacyConflictQuery,
        purpose: str,
        row_id: str | None,
    ) -> tuple[str | None, tuple[int, int | None] | None, str | None]:
        if query.cursor is None:
            return None, None, None
        if self._cursor is None:
            raise service_unavailable(code="observer_diplomacy_cursor_disabled")
        try:
            payload = self._cursor.decode(query.cursor, purpose=purpose)
        except ObserverDiplomacyConflictCursorError as exc:
            raise conflict(code=exc.reason_code, run_id=run_id) from exc
        if (
            payload.get("run_id") != run_id
            or payload.get("family") != spec.family.value
            or payload.get("row_id") != row_id
        ):
            raise conflict(code="observer_diplomacy_cursor_scope", run_id=run_id)
        after_key = payload.get("after_key")
        if type(after_key) is not str or not after_key:
            raise bad_request(code="invalid_observer_diplomacy_query", run_id=run_id)
        tick = payload.get("tick")
        sequence = payload.get("through_sequence")
        revision = payload.get("revision")
        if type(tick) is not int or type(revision) is not str:
            raise bad_request(code="invalid_observer_diplomacy_query", run_id=run_id)
        if sequence is not None and type(sequence) is not int:
            raise bad_request(code="invalid_observer_diplomacy_query", run_id=run_id)
        return after_key, (tick, sequence), revision

    @staticmethod
    def _link_key(link: ObserverDiplomacyConflictLineageLinkOut) -> str:
        material = "|".join(
            (
                link.relation,
                link.from_version_id or "",
                link.to_version_id or "",
                link.episode_id or "",
                "" if link.event is None else str(link.event.tick),
                "" if link.event is None else str(link.event.sequence),
            )
        )
        return hashlib.sha256(material.encode("utf-8")).hexdigest()
