"""Bounded, revision-pinned reads for observer comparison projections."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Final, NoReturn

from api.errors import bad_request, not_found, service_unavailable
from api.observer_comparison_cursor import (
    ObserverComparisonCursorCodec,
    ObserverComparisonCursorError,
)
from simulation.observer_comparison import (
    COMPARISON_SCHEMA_VERSION,
    MAX_RESPONSE_BYTES,
    ComparisonArtifactError,
    ComparisonCoverage,
    ComparisonFamily,
    ComparisonReader,
    ComparisonReason,
    ComparisonSample,
    ComparisonScope,
    ComparisonSeries,
    ComparisonSnapshot,
    ComparisonStratum,
    ComparisonView,
)

__all__ = [
    "OBSERVER_COMPARISON_PAGE_SCHEMA",
    "ObserverComparisonPage",
    "ObserverComparisonQuery",
    "ObserverComparisonReadService",
]

_LOG: Final[logging.Logger] = logging.getLogger("api.observer_comparison_service")
OBSERVER_COMPARISON_PAGE_SCHEMA: Final[str] = "observer-comparison-page-v1"
_MAX_ROWS: Final[int] = 64
_MAX_BYTES: Final[int] = MAX_RESPONSE_BYTES


@dataclass(frozen=True, slots=True)
class ObserverComparisonQuery:
    view: ComparisonView
    revision: str | None = None
    scope: str | None = None
    family: ComparisonFamily | None = None
    indicator: str | None = None
    start: int | None = None
    end: int | None = None
    stratum: str | None = None
    shock: str | None = None
    cursor: str | None = None

    @property
    def catalogue(self) -> bool:
        return (
            self.scope is None
            and self.family is None
            and self.indicator is None
            and self.start is None
            and self.end is None
            and self.stratum is None
            and self.shock is None
            and self.cursor is None
        )


@dataclass(frozen=True, slots=True)
class ObserverComparisonPage:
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


def _fail_lookup(code: str, run_id: str) -> NoReturn:
    raise not_found(code=code, run_id=run_id)


def _basis_tick(sample: ComparisonSample, shock_tick: int | None) -> int:
    if sample.boundary is not None:
        return sample.boundary
    if sample.interval_end is not None:
        return sample.interval_end
    if shock_tick is not None and sample.shock_offset is not None:
        return shock_tick + sample.shock_offset
    return 0


def _sample_identity(sample: ComparisonSample, basis: int) -> str:
    return json.dumps(
        [
            basis,
            sample.indicator_id,
            sample.boundary,
            sample.interval_start,
            sample.interval_end,
            sample.shock_offset,
        ],
        separators=(",", ":"),
    )


def _sample_payload(
    sample: ComparisonSample, *, basis: int, unit: str
) -> dict[str, object]:
    return {
        "basis_tick": basis,
        "boundary": sample.boundary,
        "interval_start": sample.interval_start,
        "interval_end": sample.interval_end,
        "shock_offset": sample.shock_offset,
        "coverage": sample.coverage.value,
        "reason": sample.reason.value,
        "evidence_class": sample.evidence_class.value,
        "unit": unit,
        "value": sample.value,
        "denominator": sample.denominator,
        "observed": sample.observed,
        "source_ref": sample.source_ref,
    }


def _stratum_payload(stratum: ComparisonStratum | None) -> dict[str, object] | None:
    if stratum is None:
        return None
    return {"kind": stratum.kind, "unit": stratum.unit, "key": stratum.key}


def _scope_payload(scope: ComparisonScope) -> dict[str, object]:
    return {
        "scope": scope.key,
        "kind": scope.kind.value,
        "run_id": scope.run_id,
        "candidate_id": scope.candidate_id,
    }


def _indicator_payload(snapshot: ComparisonSnapshot) -> list[dict[str, object]]:
    return [
        {
            "indicator_id": indicator.indicator_id,
            "family": indicator.family.value,
            "unit": indicator.unit,
            "evidence_class": indicator.evidence_class.value,
            "temporal_basis": indicator.temporal_basis.value,
            "scope_kinds": [scope.value for scope in indicator.scope_kinds],
            "requires_stratum": indicator.requires_stratum,
            "requires_shock": indicator.requires_shock,
        }
        for indicator in snapshot.indicators
    ]


def _strata_payload(snapshot: ComparisonSnapshot) -> list[dict[str, object]]:
    values: dict[str, ComparisonStratum] = {}
    for series in snapshot.series:
        if series.stratum is not None:
            values.setdefault(series.stratum.key, series.stratum)
    return [
        {
            "kind": stratum.kind,
            "unit": stratum.unit,
            "key": stratum.key,
        }
        for _, stratum in sorted(values.items())
    ]


class ObserverComparisonReadService:
    __slots__ = ("_cursor", "_reader")

    def __init__(
        self,
        reader: ComparisonReader,
        cursor: ObserverComparisonCursorCodec,
    ) -> None:
        self._reader = reader
        self._cursor = cursor

    def _select(
        self, run_id: str, query: ObserverComparisonQuery
    ) -> ComparisonSnapshot:
        try:
            if query.revision is None:
                snapshot = self._reader.latest(run_id, query.view)
                if snapshot is None:
                    _fail_lookup("observer_comparison_not_published", run_id)
                return snapshot
            return self._reader.read(run_id, query.view, query.revision)
        except ComparisonArtifactError as exc:
            code = exc.reason_code
            if code in {
                "observer_comparison_store_not_found",
                "observer_comparison_store_run_mismatch",
                "observer_comparison_store_view_mismatch",
            }:
                _fail_lookup("observer_comparison_not_published", run_id)
            raise service_unavailable(
                code="observer_comparison_source_invalid"
            ) from None

    def _catalogue(
        self, run_id: str, query: ObserverComparisonQuery, snapshot: ComparisonSnapshot
    ) -> ObserverComparisonPage:
        return ObserverComparisonPage(
            {
                "schema": OBSERVER_COMPARISON_PAGE_SCHEMA,
                "contract": COMPARISON_SCHEMA_VERSION,
                "run_id": run_id,
                "view": query.view.value,
                "revision": snapshot.revision,
                "head_boundary": snapshot.head_boundary,
                "scopes": [_scope_payload(scope) for scope in snapshot.scopes],
                "indicators": _indicator_payload(snapshot),
                "strata": _strata_payload(snapshot),
                "shocks": [
                    {
                        "shock_id": shock.shock_id,
                        "tick": shock.tick,
                        "kind": shock.kind,
                        "origin": shock.origin,
                    }
                    for shock in snapshot.shocks
                ],
                "coverage": snapshot.coverage.coverage.value,
                "observed": snapshot.coverage.observed,
                "expected": snapshot.coverage.expected,
                "sources": [
                    {
                        "name": source.name,
                        "digest": source.digest,
                        "status": source.status,
                    }
                    for source in snapshot.source_manifest
                ],
            }
        )

    def _series(
        self, snapshot: ComparisonSnapshot, query: ObserverComparisonQuery
    ) -> tuple[ComparisonSeries, str]:
        assert query.scope is not None
        assert query.family is not None
        assert query.indicator is not None
        indicator = next(
            (
                item
                for item in snapshot.indicators
                if item.indicator_id == query.indicator
            ),
            None,
        )
        if indicator is None:
            raise bad_request(code="invalid_observer_comparison_query")
        if indicator.family is not query.family:
            raise bad_request(code="invalid_observer_comparison_query")
        strata = query.stratum
        if indicator.requires_stratum != (strata is not None):
            raise bad_request(code="invalid_observer_comparison_query")
        shock = query.shock
        if indicator.requires_shock != (shock is not None):
            raise bad_request(code="invalid_observer_comparison_query")
        for series in snapshot.series:
            if series.scope.key != query.scope:
                continue
            if series.family is not query.family:
                continue
            if series.indicator_id != query.indicator:
                continue
            if strata is None:
                if series.stratum is not None:
                    continue
            elif series.stratum is None or series.stratum.key != strata:
                continue
            if series.shock_id != shock:
                continue
            return series, indicator.unit
        _fail_lookup("observer_comparison_series_unavailable", snapshot.run_id)
        raise AssertionError("unreachable")

    def read(
        self, run_id: str, query: ObserverComparisonQuery
    ) -> ObserverComparisonPage:
        snapshot = self._select(run_id, query)
        if query.catalogue:
            return self._catalogue(run_id, query, snapshot)
        assert query.start is not None and query.end is not None
        if query.end <= query.start:
            raise bad_request(code="invalid_observer_comparison_query")
        if query.end - query.start > 4_096:
            raise bad_request(code="invalid_observer_comparison_query")
        series, unit = self._series(snapshot, query)
        assert query.family is not None
        scope_payload: dict[str, object] = {
            "run_id": run_id,
            "view": query.view.value,
            "revision": snapshot.revision,
            "scope": query.scope,
            "family": query.family.value,
            "indicator": query.indicator,
            "stratum": query.stratum,
            "shock": query.shock,
            "start": query.start,
            "end": query.end,
        }
        after_key: str | None = None
        if query.cursor is not None:
            try:
                after_key = self._cursor.decode(query.cursor, scope=scope_payload)
            except ObserverComparisonCursorError:
                raise bad_request(code="invalid_observer_comparison_query") from None
        shock_tick = None
        if query.shock is not None:
            shock = snapshot.require_shock(query.shock)
            shock_tick = shock.tick
        annotated = sorted(
            (
                (
                    _basis_tick(sample, shock_tick),
                    _sample_identity(sample, _basis_tick(sample, shock_tick)),
                    sample,
                )
                for sample in series.samples
            ),
            key=lambda item: (item[0], item[1]),
        )
        filtered = [
            item
            for item in annotated
            if query.start <= item[0] < query.end
            and (after_key is None or item[1] > after_key)
        ]
        selected: list[tuple[int, str, ComparisonSample]] = []
        next_cursor = None
        for index, item in enumerate(filtered):
            candidate = [*selected, item]
            payload = self._page_payload(
                run_id,
                query,
                snapshot,
                series,
                unit,
                candidate,
                next_cursor=None,
            )
            if len(json.dumps(payload, separators=(",", ":")).encode()) > _MAX_BYTES:
                if not selected:
                    raise bad_request(code="invalid_observer_comparison_query")
                next_cursor = self._cursor.encode(
                    scope_payload, after_key=selected[-1][1]
                )
                break
            selected = candidate
            if index + 1 >= _MAX_ROWS:
                if index + 1 < len(filtered):
                    next_cursor = self._cursor.encode(scope_payload, after_key=item[1])
                break
        return ObserverComparisonPage(
            self._page_payload(
                run_id,
                query,
                snapshot,
                series,
                unit,
                selected,
                next_cursor=next_cursor,
            )
        )

    def _page_payload(
        self,
        run_id: str,
        query: ObserverComparisonQuery,
        snapshot: ComparisonSnapshot,
        series: ComparisonSeries,
        unit: str,
        rows: list[tuple[int, str, ComparisonSample]],
        *,
        next_cursor: str | None,
    ) -> dict[str, object]:
        complete = all(
            sample.coverage is ComparisonCoverage.COMPLETE for _, _, sample in rows
        )
        coverage = (
            ComparisonCoverage.COMPLETE if complete else ComparisonCoverage.PARTIAL
        )
        if not rows:
            coverage = ComparisonCoverage.UNAVAILABLE
        reason = None
        if not complete:
            reason = next(
                (
                    sample.reason.value
                    for _, _, sample in rows
                    if sample.coverage is not ComparisonCoverage.COMPLETE
                ),
                ComparisonReason.NO_INTERVAL_EVIDENCE.value,
            )
        return {
            "schema": OBSERVER_COMPARISON_PAGE_SCHEMA,
            "contract": COMPARISON_SCHEMA_VERSION,
            "run_id": run_id,
            "view": query.view.value,
            "revision": snapshot.revision,
            "head_boundary": snapshot.head_boundary,
            "scope": query.scope,
            "family": query.family.value if query.family is not None else None,
            "indicator": query.indicator,
            "unit": unit,
            "stratum": _stratum_payload(series.stratum),
            "shock_id": series.shock_id,
            "start": query.start,
            "end": query.end,
            "coverage": coverage.value,
            "reason": reason,
            "rows": [
                _sample_payload(sample, basis=basis, unit=unit)
                for basis, _, sample in rows
            ],
            "next_cursor": next_cursor,
        }
