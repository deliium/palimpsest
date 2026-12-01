"""Compose verified folds and retained artifacts into V4 representation pages."""

from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Final, Literal, cast

from api.errors import bad_request, conflict, service_unavailable
from api.observer_service import ObserverReadService
from api.observer_v4_retained import (
    RetainedSnapshotReader,
    project_retained,
)
from api.observer_v4_schemas import (
    AnalyticalMacroSocietyResponseOut,
    AnalyticalOrganizationsResponseOut,
    AnalyticalSupplyNetworksResponseOut,
    AnalyticalTradeResponseOut,
    DiseaseResearcherStateRowOut,
    EcologicalStateRowOut,
    InfrastructureRowOut,
    ObjectiveDiseaseResponseOut,
    ObjectiveEcologicalStateResponseOut,
    ObjectiveInfrastructureResponseOut,
    ObjectiveRoutesResponseOut,
    ObserverV4CoverageOut,
    RoutesRowOut,
    SubjectiveAgreementsResponseOut,
    SubjectiveDisputesResponseOut,
    SubjectiveRepresentativesResponseOut,
    SubjectiveScientificModelsResponseOut,
    validate_observer_v4_response,
)
from observer.v4_representations import (
    MAX_OBSERVER_V4_PAGE_BYTES,
    MAX_OBSERVER_V4_ROWS,
    OBSERVER_V4_ENVELOPE_SCHEMA,
    ObserverV4EvidenceBasis,
    ObserverV4Family,
    ObserverV4Pair,
)
from simulation.observer_evidence_anchor import (
    ObserverEvidenceAnchor,
    find_observer_evidence_anchor,
    read_observer_evidence_anchor,
)
from simulation.observer_v4_facts import (
    ObserverV4FactAvailability,
    ObserverV4FactFamily,
    ObserverV4Facts,
)

__all__ = [
    "ObserverV4Query",
    "ObserverV4ReadService",
    "compute_observer_v4_revision",
]

_REVISION_VERSION: Final[str] = "observer-v4-representation-revision-v1"
_OBJECTIVE_FAMILY: Final[dict[ObserverV4Family, ObserverV4FactFamily]] = {
    ObserverV4Family.INFRASTRUCTURE: ObserverV4FactFamily.INFRASTRUCTURE,
    ObserverV4Family.ROUTES: ObserverV4FactFamily.ROUTES,
    ObserverV4Family.ECOLOGICAL_STATE: ObserverV4FactFamily.ECOLOGICAL_STATE,
    ObserverV4Family.DISEASE_RESEARCHER_STATE: (
        ObserverV4FactFamily.DISEASE_RESEARCHER_STATE
    ),
}
_OBJECTIVE_ROW: Final[dict[ObserverV4Family, type[object]]] = {
    ObserverV4Family.INFRASTRUCTURE: InfrastructureRowOut,
    ObserverV4Family.ROUTES: RoutesRowOut,
    ObserverV4Family.ECOLOGICAL_STATE: EcologicalStateRowOut,
    ObserverV4Family.DISEASE_RESEARCHER_STATE: DiseaseResearcherStateRowOut,
}
_RESPONSE: Final[dict[ObserverV4Family, type[object]]] = {
    ObserverV4Family.INFRASTRUCTURE: ObjectiveInfrastructureResponseOut,
    ObserverV4Family.ROUTES: ObjectiveRoutesResponseOut,
    ObserverV4Family.ECOLOGICAL_STATE: ObjectiveEcologicalStateResponseOut,
    ObserverV4Family.DISEASE_RESEARCHER_STATE: ObjectiveDiseaseResponseOut,
    ObserverV4Family.REPRESENTATIVES: SubjectiveRepresentativesResponseOut,
    ObserverV4Family.AGREEMENTS: SubjectiveAgreementsResponseOut,
    ObserverV4Family.DISPUTES: SubjectiveDisputesResponseOut,
    ObserverV4Family.SCIENTIFIC_MODELS: SubjectiveScientificModelsResponseOut,
    ObserverV4Family.ORGANIZATIONS: AnalyticalOrganizationsResponseOut,
    ObserverV4Family.TRADE: AnalyticalTradeResponseOut,
    ObserverV4Family.SUPPLY_NETWORKS: AnalyticalSupplyNetworksResponseOut,
    ObserverV4Family.MACRO_SOCIETY_ANALYTICS: AnalyticalMacroSocietyResponseOut,
}
_MULTI_PUBLICATION: Final[frozenset[ObserverV4Family]] = frozenset(
    {
        ObserverV4Family.TRADE,
        ObserverV4Family.SUPPLY_NETWORKS,
        ObserverV4Family.SCIENTIFIC_MODELS,
        ObserverV4Family.MACRO_SOCIETY_ANALYTICS,
    }
)
_ANCHORED: Final[frozenset[ObserverV4Family]] = frozenset(
    {
        ObserverV4Family.TRADE,
        ObserverV4Family.SUPPLY_NETWORKS,
        ObserverV4Family.SCIENTIFIC_MODELS,
    }
)
_INSPECTION_FAMILIES: Final[frozenset[ObserverV4Family]] = frozenset(
    {
        ObserverV4Family.INFRASTRUCTURE,
        ObserverV4Family.ROUTES,
        ObserverV4Family.ECOLOGICAL_STATE,
    }
)


@dataclass(frozen=True, slots=True)
class ObserverV4Query:
    tick: int | None = None
    through_sequence: int | None = None
    limit: int = 50
    revision: str | None = None
    after_key: str | None = None
    publication_id: str | None = None
    window_index: int | None = None


@dataclass(frozen=True, slots=True)
class _Boundary:
    tick: int
    through_sequence: int | None


def _canonical(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")


def compute_observer_v4_revision(
    *,
    run_id: str,
    family: ObserverV4Family,
    channel: str,
    boundary: _Boundary,
    source_fingerprint: str,
    coverage: ObserverV4CoverageOut,
) -> str:
    payload = {
        "v": _REVISION_VERSION,
        "schema": OBSERVER_V4_ENVELOPE_SCHEMA,
        "run_id": run_id,
        "family": family.value,
        "channel": channel,
        "boundary": {
            "tick": boundary.tick,
            "through_sequence": boundary.through_sequence,
        },
        "source_fingerprint": source_fingerprint,
        "coverage": coverage.model_dump(mode="json"),
    }
    return hashlib.sha256(_canonical(payload)).hexdigest()


def _coverage_unavailable(
    status: Literal["disabled", "not_captured", "outside_coverage"], reason: str
) -> ObserverV4CoverageOut:
    return ObserverV4CoverageOut(status=status, reason=reason)


def _coverage_available(
    *,
    basis: ObserverV4EvidenceBasis,
    completeness: Literal["complete", "partial"],
    boundary: _Boundary,
) -> ObserverV4CoverageOut:
    if (
        completeness == "complete"
        or basis is ObserverV4EvidenceBasis.RETAINED_PUBLICATION
    ):
        anchor = boundary.tick
    else:
        anchor = None
    return ObserverV4CoverageOut(
        status="available",
        basis=basis.value,
        completeness=completeness,
        evidence_from_tick=anchor,
        evidence_through_tick=anchor,
    )


class ObserverV4ReadService:
    """Read-only service for the additive V4 representation GET."""

    __slots__ = (
        "_anchors",
        "_max_page_size",
        "_observer",
        "_readers",
    )

    def __init__(
        self,
        observer: ObserverReadService,
        *,
        readers: dict[ObserverV4Family, object | None],
        anchor_roots: dict[ObserverV4Family, Path | None],
        max_page_size: int,
    ) -> None:
        if not hasattr(observer, "resolve_v4_history"):
            raise TypeError("ObserverV4ReadService requires a V4 history resolver")
        if type(max_page_size) is not int or max_page_size < 1:
            raise ValueError("max_page_size must be positive")
        self._observer = observer
        self._readers = readers
        self._anchors = anchor_roots
        self._max_page_size = max_page_size

    async def read(
        self, run_id: str, pair: ObserverV4Pair, query: ObserverV4Query
    ) -> object:
        if query.through_sequence is not None and query.tick is None:
            raise bad_request(code="invalid_observer_v4_query", run_id=run_id)
        if query.limit < 1 or query.limit > self._max_page_size:
            raise bad_request(code="invalid_observer_v4_query", run_id=run_id)
        if query.window_index is not None:
            if (
                query.window_index < 0
                or pair.family is not ObserverV4Family.TRADE
                or query.tick is None
                or query.through_sequence is not None
                or 32 * (query.window_index + 1) > query.tick
            ):
                raise bad_request(code="invalid_observer_v4_query", run_id=run_id)
        objective_family = _OBJECTIVE_FAMILY.get(pair.family)
        history = await self._observer.resolve_v4_history(
            run_id,
            tick=query.tick,
            through_sequence=query.through_sequence,
            family=objective_family,
            require_visible_event=(
                pair.family in _INSPECTION_FAMILIES
                and query.through_sequence is not None
            ),
        )
        proof = history.v4_proof
        if proof is None:
            raise service_unavailable(code="observer_v4_source_invalid")
        boundary = _Boundary(proof.resolved_tick, proof.resolved_through_sequence)
        if objective_family is not None:
            return self._objective(
                run_id, pair, query, boundary, history.v4_facts
            )
        return await self._retained(run_id, pair, query, boundary)

    def _objective(
        self,
        run_id: str,
        pair: ObserverV4Pair,
        query: ObserverV4Query,
        boundary: _Boundary,
        facts: ObserverV4Facts | None,
    ) -> object:
        if facts is None:
            raise service_unavailable(code="observer_v4_source_invalid")
        if facts.availability is ObserverV4FactAvailability.FEATURE_DISABLED:
            return self._envelope(
                run_id,
                pair,
                query,
                boundary,
                coverage=_coverage_unavailable("disabled", "feature_disabled"),
                rows=(),
                revision=None,
                publication_id=None,
            )
        partial = boundary.through_sequence is not None
        coverage = _coverage_available(
            basis=ObserverV4EvidenceBasis.OBJECTIVE_FOLD,
            completeness="partial" if partial else "complete",
            boundary=boundary,
        )
        row_type = _OBJECTIVE_ROW[pair.family]
        rows = tuple(
            row_type.model_validate(asdict(row))  # type: ignore[attr-defined]
            for row in facts.rows
        )
        fingerprint = hashlib.sha256(
            _canonical([row.model_dump(mode="json") for row in rows])
        ).hexdigest()
        revision = compute_observer_v4_revision(
            run_id=run_id,
            family=pair.family,
            channel=pair.channel.value,
            boundary=boundary,
            source_fingerprint=fingerprint,
            coverage=coverage,
        )
        return self._envelope(
            run_id,
            pair,
            query,
            boundary,
            coverage=coverage,
            rows=rows,
            revision=revision,
            publication_id=None,
        )

    async def _retained(
        self,
        run_id: str,
        pair: ObserverV4Pair,
        query: ObserverV4Query,
        boundary: _Boundary,
    ) -> object:
        if boundary.through_sequence is not None:
            return self._envelope(
                run_id,
                pair,
                query,
                boundary,
                coverage=_coverage_unavailable(
                    "outside_coverage", "boundary_not_retained"
                ),
                rows=(),
                revision=None,
                publication_id=None,
            )
        reader = self._readers.get(pair.family)
        if reader is None:
            return self._envelope(
                run_id,
                pair,
                query,
                boundary,
                coverage=_coverage_unavailable(
                    "disabled", "source_unconfigured"
                ),
                rows=(),
                revision=None,
                publication_id=None,
            )
        snapshot, error = await self._read_snapshot(reader, run_id, pair, query)
        if snapshot is None:
            if query.revision is not None or query.publication_id is not None:
                raise conflict(code="observer_v4_revision_mismatch", run_id=run_id)
            return self._envelope(
                run_id,
                pair,
                query,
                boundary,
                coverage=_coverage_unavailable(
                    "not_captured", error or "source_missing"
                ),
                rows=(),
                revision=None,
                publication_id=None,
            )
        anchor: ObserverEvidenceAnchor | None = None
        if pair.family in _ANCHORED:
            anchor = self._anchor(run_id, pair, snapshot, query)
            if anchor is None:
                return self._envelope(
                    run_id,
                    pair,
                    query,
                    boundary,
                    coverage=_coverage_unavailable(
                        "outside_coverage", "unprovable_as_of"
                    ),
                    rows=(),
                    revision=None,
                    publication_id=None,
                )
        try:
            projection = project_retained(
                pair.family,
                snapshot,
                anchor=anchor,
                expected_anchor_boundary=boundary.tick,
            )
        except ValueError as exc:
            code = str(exc)
            if code == "observer_v4_boundary_not_retained":
                return self._envelope(
                    run_id,
                    pair,
                    query,
                    boundary,
                    coverage=_coverage_unavailable(
                        "outside_coverage", "boundary_not_retained"
                    ),
                    rows=(),
                    revision=None,
                    publication_id=None,
                )
            if code == "observer_v4_source_unprovable":
                return self._envelope(
                    run_id,
                    pair,
                    query,
                    boundary,
                    coverage=_coverage_unavailable(
                        "outside_coverage", "unprovable_as_of"
                    ),
                    rows=(),
                    revision=None,
                    publication_id=None,
                )
            raise service_unavailable(code="observer_v4_source_invalid") from exc
        if projection.boundary_tick != boundary.tick:
            return self._envelope(
                run_id,
                pair,
                query,
                boundary,
                coverage=_coverage_unavailable(
                    "outside_coverage", "boundary_not_retained"
                ),
                rows=(),
                revision=None,
                publication_id=None,
            )
        if query.window_index is not None:
            if 32 * (query.window_index + 1) > boundary.tick:
                raise bad_request(code="invalid_observer_v4_query", run_id=run_id)
            filtered = tuple(
                row
                for row in projection.rows
                if getattr(row, "window_index", None) == query.window_index
            )
            projection = replace(projection, rows=filtered)
        coverage = _coverage_available(
            basis=ObserverV4EvidenceBasis.RETAINED_PUBLICATION,
            completeness=projection.completeness,
            boundary=boundary,
        )
        fingerprint = (
            projection.source_digest
            or projection.publication_id
            or f"retained:{pair.family.value}"
        )
        if query.window_index is not None:
            fingerprint = f"{fingerprint}|window_index={query.window_index}"
        revision = compute_observer_v4_revision(
            run_id=run_id,
            family=pair.family,
            channel=pair.channel.value,
            boundary=boundary,
            source_fingerprint=fingerprint,
            coverage=coverage,
        )
        return self._envelope(
            run_id,
            pair,
            query,
            boundary,
            coverage=coverage,
            rows=projection.rows,
            revision=revision,
            publication_id=(
                projection.publication_id
                if pair.family in _MULTI_PUBLICATION
                else None
            ),
        )

    async def _read_snapshot(
        self,
        reader: object,
        run_id: str,
        pair: ObserverV4Pair,
        query: ObserverV4Query,
    ) -> tuple[object | None, str | None]:
        typed = cast(RetainedSnapshotReader, reader)
        publication_id = query.publication_id
        if pair.family is ObserverV4Family.SCIENTIFIC_MODELS and publication_id is None:
            list_publications = getattr(reader, "list_publications", None)
            if list_publications is None:
                return None, "source_missing"
            try:
                available = tuple(list_publications(run_id))
            except Exception:
                return None, "source_missing"
            if not available:
                return None, "source_missing"
            publication_id = available[-1]
        task = asyncio.create_task(
            asyncio.to_thread(typed.read_snapshot, run_id, publication_id)
        )
        try:
            return await asyncio.shield(task), None
        except asyncio.CancelledError:
            await task
            raise
        except ValueError as exc:
            message = str(exc)
            if any(
                marker in message
                for marker in (
                    "missing",
                    "not_found",
                    "run_missing",
                    "publication_missing",
                )
            ):
                return None, "source_missing"
            raise service_unavailable(code="observer_v4_source_invalid") from exc
        except Exception as exc:
            raise service_unavailable(code="observer_v4_source_invalid") from exc

    def _anchor(
        self,
        run_id: str,
        pair: ObserverV4Pair,
        snapshot: Any,
        query: ObserverV4Query,
    ) -> ObserverEvidenceAnchor | None:
        root = self._anchors.get(pair.family)
        if root is None:
            return None
        try:
            if pair.family is ObserverV4Family.SCIENTIFIC_MODELS:
                publication_id = str(snapshot.publication_id)
                if query.publication_id is not None and (
                    query.publication_id != publication_id
                ):
                    return None
                return find_observer_evidence_anchor(root, run_id, publication_id)
            digest = getattr(snapshot, "digest", None)
            if type(digest) is not str:
                return None
            return read_observer_evidence_anchor(root, run_id, digest)
        except ValueError:
            raise service_unavailable(code="observer_v4_source_invalid") from None

    def _envelope(
        self,
        run_id: str,
        pair: ObserverV4Pair,
        query: ObserverV4Query,
        boundary: _Boundary,
        *,
        coverage: ObserverV4CoverageOut,
        rows: tuple[object, ...],
        revision: str | None,
        publication_id: str | None,
    ) -> object:
        if query.revision is not None:
            if revision is None or revision != query.revision:
                raise conflict(code="observer_v4_revision_mismatch", run_id=run_id)
        ordered = tuple(sorted(rows, key=lambda row: row.key))  # type: ignore[attr-defined]
        keys = {row.key for row in ordered}  # type: ignore[attr-defined]
        if query.after_key is not None:
            if query.after_key not in keys:
                raise bad_request(code="invalid_observer_v4_query", run_id=run_id)
            start = next(
                index
                for index, row in enumerate(ordered)
                if row.key == query.after_key  # type: ignore[attr-defined]
            ) + 1
        else:
            start = 0
        candidates = ordered[start:]
        selected = list(candidates[: min(query.limit, MAX_OBSERVER_V4_ROWS)])
        response_type = cast(object, _RESPONSE[pair.family])
        while True:
            next_key = selected[-1].key if len(selected) < len(candidates) else None  # type: ignore[attr-defined]
            response = response_type.model_validate(  # type: ignore[attr-defined]
                {
                    "run_id": run_id,
                    "channel": pair.channel.value,
                    "family": pair.family.value,
                    "requested_cursor": (
                        None
                        if query.tick is None
                        else {
                            "tick": query.tick,
                            "through_sequence": query.through_sequence,
                        }
                    ),
                    "resolved_cursor": {
                        "tick": boundary.tick,
                        "through_sequence": boundary.through_sequence,
                    },
                    "coverage": coverage.model_dump(mode="json"),
                    "revision": revision,
                    "publication_id": publication_id,
                    "rows": [row.model_dump(mode="json") for row in selected],  # type: ignore[attr-defined]
                    "next_after_key": next_key,
                }
            )
            encoded = response.model_dump_json().encode("utf-8")
            if len(encoded) <= MAX_OBSERVER_V4_PAGE_BYTES:
                break
            if not selected:
                raise service_unavailable(code="observer_v4_read_budget")
            selected.pop()
        validate_observer_v4_response(response)
        return response

