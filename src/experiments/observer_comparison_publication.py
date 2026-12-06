"""Pure comparison fold over finalized, verified observer evidence."""

from __future__ import annotations

import hashlib
import logging
import math
from dataclasses import dataclass
from typing import Final

from analysis.macro_society_contract import MacroSocietyError, MacroSocietyLane
from analysis.macro_society_detection import detect_macro_society_candidates
from analysis.macro_society_evidence import MacroSocietyEdge, MacroSocietyWindowEvidence
from analysis.macro_society_identity import (
    MacroSocietyIdentityAssignment,
    MacroSocietyRecord,
    assign_macro_society_identities,
)
from experiments.observer_comparison_capture import ComparisonCaptureEvidence
from simulation.observer_comparison import (
    COMPARISON_INDICATORS,
    MAX_COMPARISON_SAMPLES,
    MAX_COMPARISON_SERIES,
    ComparisonArtifactError,
    ComparisonCoverage,
    ComparisonCoverageSummary,
    ComparisonEvidenceClass,
    ComparisonFamily,
    ComparisonIndicator,
    ComparisonPublication,
    ComparisonPublicationPort,
    ComparisonReason,
    ComparisonSample,
    ComparisonScope,
    ComparisonScopeKind,
    ComparisonSeries,
    ComparisonShock,
    ComparisonSnapshot,
    ComparisonSnapshotRef,
    ComparisonSourceRef,
    ComparisonStratum,
    ComparisonTemporalBasis,
    ComparisonView,
    comparison_registry_for_view,
    encode_comparison_snapshot,
)
from simulation.observer_comparison_evidence import (
    ComparisonBatchEvents,
    ComparisonBoundaryFrame,
    ComparisonEdge,
    comparison_evidence_digest,
)
from simulation.resilience_evidence import OwnerLaneState

__all__ = [
    "ComparisonBundle",
    "build_observer_comparison_snapshots",
    "publish_observer_comparison",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.observer_comparison_publication"
)

_WINDOW_TICKS: Final[int] = 32
_MAX_SAFE_JSON_INT: Final[int] = 9_007_199_254_740_991


@dataclass(frozen=True, slots=True)
class ComparisonBundle:
    """Both independent projections built from one verified evidence set."""

    objective: ComparisonSnapshot
    researcher: ComparisonSnapshot


@dataclass(frozen=True, slots=True)
class _FixedWindow:
    index: int
    start: int
    end: int
    closing_boundary: int
    roster: tuple[str, ...]
    edges: tuple[MacroSocietyEdge, ...]
    frame: ComparisonBoundaryFrame | None
    verified: bool


def _safe_tick(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    if value > _MAX_SAFE_JSON_INT:
        return None
    return value


def _frame_index(
    evidence: ComparisonCaptureEvidence,
) -> dict[int, ComparisonBoundaryFrame]:
    return {frame.boundary_tick: frame for frame in evidence.frames}


def _batch_index(
    evidence: ComparisonCaptureEvidence,
) -> dict[int, ComparisonBatchEvents]:
    return {batch.tick: batch for batch in evidence.batches}


def _macro_edges(edges: tuple[ComparisonEdge, ...]) -> tuple[MacroSocietyEdge, ...]:
    return tuple(
        MacroSocietyEdge(
            lane=MacroSocietyLane(edge.lane),
            source_person_id=edge.source,
            target_person_id=edge.target,
            tick=edge.tick,
        )
        for edge in edges
    )


def _fixed_windows(evidence: ComparisonCaptureEvidence) -> tuple[_FixedWindow, ...]:
    frames = _frame_index(evidence)
    batches = _batch_index(evidence)
    head = evidence.head_boundary
    windows: list[_FixedWindow] = []
    for index in range(0, math.ceil(head / _WINDOW_TICKS)):
        start = index * _WINDOW_TICKS
        end = min(start + _WINDOW_TICKS, head)
        if end <= start:
            continue
        frame = frames.get(end)
        verified = frame is not None and all(
            tick in batches for tick in range(start, end)
        )
        roster: tuple[str, ...] = ()
        edges: tuple[MacroSocietyEdge, ...] = ()
        if frame is not None:
            roster = tuple(sorted(body.body_id for body in frame.bodies if body.living))
        for tick in range(start, end):
            batch = batches.get(tick)
            if batch is not None:
                edges = (*edges, *_macro_edges(batch.edges))
        windows.append(
            _FixedWindow(
                index=index,
                start=start,
                end=end,
                closing_boundary=end,
                roster=roster,
                edges=edges,
                frame=frame,
                verified=verified,
            )
        )
    return tuple(windows)


def _window_evidence(window: _FixedWindow) -> MacroSocietyWindowEvidence | None:
    if not window.verified or not window.roster:
        return None
    persons = set(window.roster)
    for edge in window.edges:
        persons.add(edge.source_person_id)
        persons.add(edge.target_person_id)
    try:
        return MacroSocietyWindowEvidence(
            window_index=window.index,
            tick_start=window.start,
            tick_end=window.end - 1,
            person_ids=tuple(sorted(persons)),
            edges=window.edges,
        )
    except MacroSocietyError:
        return None


def _candidate_windows(
    windows: tuple[_FixedWindow, ...],
) -> tuple[
    tuple[MacroSocietyRecord, ...],
    dict[str, dict[int, tuple[str, ...]]],
]:
    """Detect and assign identities per contiguous eligible block."""

    records: dict[str, MacroSocietyRecord] = {}
    members: dict[str, dict[int, tuple[str, ...]]] = {}
    block: list[MacroSocietyWindowEvidence] = []
    block_fixed: list[_FixedWindow] = []

    def flush() -> None:
        if not block:
            return
        results = tuple(detect_macro_society_candidates(window) for window in block)
        assignment: MacroSocietyIdentityAssignment = assign_macro_society_identities(
            results
        )
        for record in assignment.records:
            records[record.macro_society_id] = record
        assignments = dict(assignment.window_assignments)
        for result in results:
            pairs = dict(assignments[result.window_index])
            for candidate in result.candidates:
                macro_id = pairs[candidate.candidate_key]
                members.setdefault(macro_id, {})[result.window_index] = (
                    candidate.member_ids
                )

    for window in windows:
        evidence = _window_evidence(window)
        if evidence is None:
            flush()
            block = []
            block_fixed = []
            continue
        block.append(evidence)
        block_fixed.append(window)
    flush()
    return tuple(records.values()), members


def _source_manifest(
    evidence: ComparisonCaptureEvidence, *, researcher: bool
) -> tuple[ComparisonSourceRef, ...]:
    objective_payload = {
        "run_id": evidence.run_id,
        "head_boundary": evidence.head_boundary,
        "predecessor_commit_hash": evidence.predecessor_commit_hash,
        "frames": [
            {
                "boundary": frame.boundary_tick,
                "revision": frame.revision,
                "body_projection_hash": frame.body_projection_hash,
                "history_length": frame.history_length,
                "bodies": [
                    [body.body_id, body.agent_id, body.living, body.location_id]
                    for body in frame.bodies
                ],
                "stocks": [
                    [
                        stock.stock_id,
                        stock.resource_kind,
                        stock.unit,
                        stock.quantity_tenths,
                        stock.effective_capacity_tenths,
                        stock.location_id,
                    ]
                    for stock in frame.stocks
                ],
            }
            for frame in evidence.frames
        ],
        "batches": [
            {
                "tick": batch.tick,
                "revision": batch.resulting_revision,
                "event_count": batch.event_count,
                "edges": [
                    [
                        edge.lane,
                        edge.source,
                        edge.target,
                        edge.tick,
                    ]
                    for edge in batch.edges
                ],
                "exchanges": [
                    [row.event_id, row.tick, row.sequence] for row in batch.exchanges
                ],
                "shocks": [
                    [row.event_id, row.tick, row.sequence, row.outcome]
                    for row in batch.shocks
                ],
            }
            for batch in evidence.batches
        ],
    }
    journal_digest = comparison_evidence_digest(objective_payload)
    sources = [
        ComparisonSourceRef("journal", journal_digest, "complete"),
        ComparisonSourceRef("physical", journal_digest, "complete"),
    ]
    if researcher:
        owner_payload = {
            "owners": [
                {
                    "boundary": frame.boundary_tick,
                    "owners": [
                        [
                            owner.agent_id,
                            owner.body_id,
                            owner.living,
                            owner.institution_state.value,
                            owner.knowledge_state.value,
                            list(owner.recognized_concept_ids),
                            list(owner.active_content_keys),
                        ]
                        for owner in (() if frame.owner is None else frame.owner.owners)
                    ],
                    "cultural_traits": (
                        []
                        if frame.owner is None
                        else [list(row) for row in frame.owner.cultural_traits]
                    ),
                    "culture_channel": (
                        "missing"
                        if frame.owner is None
                        else frame.owner.culture_channel.value
                    ),
                    "forecasts": (
                        []
                        if frame.owner is None
                        else [
                            [
                                row.owner_id,
                                row.case_id,
                                row.issued_tick,
                                row.target_tick,
                                row.observed,
                            ]
                            for row in frame.owner.forecasts
                        ]
                    ),
                    "science_channel": (
                        "missing"
                        if frame.owner is None
                        else frame.owner.science_channel.value
                    ),
                }
                for frame in evidence.frames
            ]
        }
        owner_digest = comparison_evidence_digest(owner_payload)
        sources.extend(
            (
                ComparisonSourceRef("owner_ledgers", owner_digest, "complete"),
                ComparisonSourceRef("science", owner_digest, "complete"),
            )
        )
    return tuple(sources)


def _scope_series_key(
    scope: ComparisonScope,
    indicator: ComparisonIndicator,
    *,
    stratum: ComparisonStratum | None = None,
    shock_id: str | None = None,
) -> str:
    return "|".join(
        (
            scope.key,
            indicator.indicator_id,
            "" if stratum is None else stratum.key,
            shock_id or "",
        )
    )


def _sample(
    indicator: ComparisonIndicator,
    *,
    evidence_class: ComparisonEvidenceClass,
    source_ref: str,
    coverage: ComparisonCoverage = ComparisonCoverage.COMPLETE,
    reason: ComparisonReason = ComparisonReason.OBSERVED,
    value: int | None = None,
    denominator: int | None = None,
    observed: int | None = None,
    boundary: int | None = None,
    interval_start: int | None = None,
    interval_end: int | None = None,
    shock_id: str | None = None,
    shock_offset: int | None = None,
) -> ComparisonSample:
    return ComparisonSample(
        indicator_id=indicator.indicator_id,
        evidence_class=evidence_class,
        coverage=coverage,
        reason=reason,
        value=value,
        denominator=denominator,
        observed=observed,
        boundary=boundary,
        interval_start=interval_start,
        interval_end=interval_end,
        shock_id=shock_id,
        shock_offset=shock_offset,
        source_ref=source_ref,
    )


def _unavailable(
    indicator: ComparisonIndicator,
    *,
    evidence_class: ComparisonEvidenceClass,
    source_ref: str,
    reason: ComparisonReason,
    boundary: int | None = None,
    interval_start: int | None = None,
    interval_end: int | None = None,
    shock_id: str | None = None,
    shock_offset: int | None = None,
) -> ComparisonSample:
    return _sample(
        indicator,
        evidence_class=evidence_class,
        source_ref=source_ref,
        coverage=ComparisonCoverage.UNAVAILABLE,
        reason=reason,
        boundary=boundary,
        interval_start=interval_start,
        interval_end=interval_end,
        shock_id=shock_id,
        shock_offset=shock_offset,
    )


def _stock_strata(
    evidence: ComparisonCaptureEvidence,
) -> tuple[ComparisonStratum, ...]:
    seen: set[tuple[str, str]] = set()
    for frame in evidence.frames:
        for stock in frame.stocks:
            seen.add((stock.resource_kind, stock.unit))
    return tuple(ComparisonStratum(kind=kind, unit=unit) for kind, unit in sorted(seen))


def _shocks(evidence: ComparisonCaptureEvidence) -> tuple[ComparisonShock, ...]:
    shocks: dict[str, ComparisonShock] = {}
    for batch in evidence.batches:
        for row in batch.shocks:
            if row.outcome != "applied":
                continue
            token = hashlib.sha256(row.event_id.encode("utf-8")).hexdigest()
            shock_id = f"shock-{row.tick}-{row.sequence}"
            shocks.setdefault(
                shock_id,
                ComparisonShock(
                    shock_id=shock_id,
                    tick=row.tick,
                    kind=row.kind,
                    origin=row.origin,
                    event_token=token,
                ),
            )
    return tuple(sorted(shocks.values(), key=lambda item: item.tick))


def _owner_cohort(
    frame: ComparisonBoundaryFrame | None,
    candidate_body_ids: set[str] | None,
) -> tuple[str, ...]:
    if frame is None or frame.owner is None:
        return ()
    owners: list[str] = []
    for owner in frame.owner.owners:
        if owner.living and (
            candidate_body_ids is None or owner.body_id in candidate_body_ids
        ):
            owners.append(owner.agent_id)
    return tuple(sorted(set(owners)))


def _candidate_bodies_at_close(
    window_members: dict[int, tuple[str, ...]], window_index: int
) -> set[str] | None:
    members = window_members.get(window_index)
    return None if members is None else set(members)


def _latest_candidate_window(
    window_members: dict[int, tuple[str, ...]],
    close_by_index: dict[int, int],
    tick: int,
) -> set[str]:
    eligible = [
        (close_by_index[index], index)
        for index in window_members
        if close_by_index.get(index, -1) <= tick
    ]
    if not eligible:
        return set()
    _, index = max(eligible)
    return set(window_members[index])


def _candidate_absent(
    indicator: ComparisonIndicator,
    *,
    evidence_class: ComparisonEvidenceClass,
    source_ref: str,
    window: _FixedWindow,
) -> ComparisonSample:
    if indicator.temporal_basis is ComparisonTemporalBasis.FLOW:
        return _unavailable(
            indicator,
            evidence_class=evidence_class,
            source_ref=source_ref,
            reason=ComparisonReason.CANDIDATE_ABSENT,
            interval_start=window.start,
            interval_end=window.end,
        )
    return _unavailable(
        indicator,
        evidence_class=evidence_class,
        source_ref=source_ref,
        reason=ComparisonReason.CANDIDATE_ABSENT,
        boundary=window.closing_boundary,
    )


def _stock_samples(
    indicator: ComparisonIndicator,
    *,
    evidence_class: ComparisonEvidenceClass,
    source_ref: str,
    scope: ComparisonScope,
    windows: tuple[_FixedWindow, ...],
    stratum: ComparisonStratum,
    candidate_members: dict[int, tuple[str, ...]] | None,
) -> tuple[ComparisonSample, ...]:
    samples: list[ComparisonSample] = []
    for window in windows:
        if not window.verified or window.frame is None:
            samples.append(
                _unavailable(
                    indicator,
                    evidence_class=evidence_class,
                    source_ref=source_ref,
                    reason=ComparisonReason.PROJECTION_GAP,
                    boundary=window.closing_boundary,
                )
            )
            continue
        frame = window.frame
        if frame.ecology_channel is OwnerLaneState.OFF:
            samples.append(
                _unavailable(
                    indicator,
                    evidence_class=evidence_class,
                    source_ref=source_ref,
                    reason=ComparisonReason.CHANNEL_OFF,
                    boundary=window.closing_boundary,
                )
            )
            continue
        if frame.ecology_channel is OwnerLaneState.UNSUPPORTED:
            samples.append(
                _unavailable(
                    indicator,
                    evidence_class=evidence_class,
                    source_ref=source_ref,
                    reason=ComparisonReason.OWNER_COVERAGE_MISSING,
                    boundary=window.closing_boundary,
                )
            )
            continue
        locations: set[str] | None = None
        if candidate_members is not None:
            body_ids = _candidate_bodies_at_close(candidate_members, window.index)
            if body_ids is None:
                samples.append(
                    _unavailable(
                        indicator,
                        evidence_class=evidence_class,
                        source_ref=source_ref,
                        reason=ComparisonReason.CANDIDATE_ABSENT,
                        boundary=window.closing_boundary,
                    )
                )
                continue
            locations = {
                body.location_id
                for body in frame.bodies
                if body.living
                and body.body_id in body_ids
                and body.location_id is not None
            }
            if not locations:
                samples.append(
                    _unavailable(
                        indicator,
                        evidence_class=evidence_class,
                        source_ref=source_ref,
                        reason=ComparisonReason.NO_MANAGED_STOCK,
                        boundary=window.closing_boundary,
                    )
                )
                continue
        stocks = {
            stock.stock_id: stock
            for stock in frame.stocks
            if stock.resource_kind == stratum.kind
            and stock.unit == stratum.unit
            and (locations is None or stock.location_id in locations)
        }
        if not stocks:
            samples.append(
                _unavailable(
                    indicator,
                    evidence_class=evidence_class,
                    source_ref=source_ref,
                    reason=ComparisonReason.NO_MANAGED_STOCK,
                    boundary=window.closing_boundary,
                )
            )
            continue
        value = sum(
            stock.quantity_tenths
            if indicator.indicator_id == "managed_stock_quantity"
            else stock.effective_capacity_tenths
            for stock in stocks.values()
        )
        samples.append(
            _sample(
                indicator,
                evidence_class=evidence_class,
                source_ref=source_ref,
                value=value,
                denominator=len(stocks),
                observed=len(stocks),
                boundary=window.closing_boundary,
            )
        )
    return tuple(samples)


def _stock_series(
    evidence: ComparisonCaptureEvidence,
    *,
    scope: ComparisonScope,
    windows: tuple[_FixedWindow, ...],
    candidate_members: dict[int, tuple[str, ...]] | None,
    view: ComparisonView,
    source_ref: str,
) -> list[ComparisonSeries]:
    strata = _stock_strata(evidence)
    series: list[ComparisonSeries] = []
    for indicator in COMPARISON_INDICATORS:
        if indicator.family is not ComparisonFamily.RESOURCE_SUSTAINABILITY:
            continue
        if view is ComparisonView.OBJECTIVE and indicator.indicator_id not in {
            "managed_stock_quantity",
            "managed_stock_effective_capacity",
        }:
            continue
        evidence_class = (
            indicator.evidence_class
            if scope.kind is ComparisonScopeKind.RUN
            else ComparisonEvidenceClass.ANALYTICAL
        )
        for stratum in strata:
            samples = _stock_samples(
                indicator,
                evidence_class=evidence_class,
                source_ref=source_ref,
                scope=scope,
                windows=windows,
                stratum=stratum,
                candidate_members=candidate_members,
            )
            if samples:
                series.append(
                    ComparisonSeries(
                        scope=scope,
                        family=indicator.family,
                        indicator_id=indicator.indicator_id,
                        stratum=stratum,
                        samples=samples,
                    )
                )
    return series


def _pre_shock_frame(
    frames: dict[int, ComparisonBoundaryFrame], shock_tick: int
) -> ComparisonBoundaryFrame | None:
    """Return the latest captured boundary strictly before the shock tick.

    Comparison frames are post-tick.  The cohort label is ``pre_shock``, so the
    baseline must come from the last boundary before the shock receipt, not the
    boundary that already contains the shock's effects.  Boundary ``0`` is the
    pre-tick bootstrap state when the first tick itself applies a shock.
    """

    if shock_tick <= 0:
        return frames.get(0)
    prior = [tick for tick in frames if tick < shock_tick]
    if not prior:
        return frames.get(0)
    return frames[max(prior)]


def _resilience_samples(
    indicator: ComparisonIndicator,
    *,
    evidence: ComparisonCaptureEvidence,
    scope: ComparisonScope,
    shock: ComparisonShock,
    frames: dict[int, ComparisonBoundaryFrame],
    candidate_members: dict[int, tuple[str, ...]] | None,
    close_by_index: dict[int, int],
    source_ref: str,
) -> tuple[ComparisonSample, ...]:
    evidence_class = (
        indicator.evidence_class
        if scope.kind is ComparisonScopeKind.RUN
        else ComparisonEvidenceClass.ANALYTICAL
    )
    baseline_frame = _pre_shock_frame(frames, shock.tick)
    if baseline_frame is not None:
        _LOG.debug(
            "[FIX] observer_comparison_pre_shock_baseline shock_tick=%s "
            "baseline_tick=%s indicator=%s",
            shock.tick,
            baseline_frame.boundary_tick,
            indicator.indicator_id,
        )
    if baseline_frame is None:
        return (
            _unavailable(
                indicator,
                evidence_class=evidence_class,
                source_ref=source_ref,
                reason=ComparisonReason.PROJECTION_GAP,
                shock_id=shock.shock_id,
                shock_offset=0,
            ),
        )
    baseline_ids = {body.body_id for body in baseline_frame.bodies if body.living}
    if candidate_members is not None:
        cohort = _latest_candidate_window(candidate_members, close_by_index, shock.tick)
        if not cohort:
            return (
                _unavailable(
                    indicator,
                    evidence_class=evidence_class,
                    source_ref=source_ref,
                    reason=ComparisonReason.SCOPE_UNPROVEN,
                    shock_id=shock.shock_id,
                    shock_offset=0,
                ),
            )
        baseline_ids &= cohort
    baseline = len(baseline_ids)
    later_shocks = sorted(
        row.tick
        for batch in evidence.batches
        for row in batch.shocks
        if row.outcome == "applied" and row.tick > shock.tick
    )
    offsets = [1]
    offset = 8
    while shock.tick + offset <= evidence.head_boundary:
        offsets.append(offset)
        offset += 8
    samples: list[ComparisonSample] = []
    for shock_offset in offsets:
        boundary = shock.tick + shock_offset
        if boundary > evidence.head_boundary:
            break
        if later_shocks and boundary >= later_shocks[0]:
            samples.append(
                _unavailable(
                    indicator,
                    evidence_class=evidence_class,
                    source_ref=source_ref,
                    reason=ComparisonReason.RIGHT_CENSORED,
                    shock_id=shock.shock_id,
                    shock_offset=shock_offset,
                )
            )
            break
        frame = frames.get(boundary)
        if frame is None:
            samples.append(
                _unavailable(
                    indicator,
                    evidence_class=evidence_class,
                    source_ref=source_ref,
                    reason=ComparisonReason.RIGHT_CENSORED,
                    shock_id=shock.shock_id,
                    shock_offset=shock_offset,
                )
            )
            break
        retained = sum(
            1 for body in frame.bodies if body.living and body.body_id in baseline_ids
        )
        if indicator.indicator_id == "pre_shock_cohort_retained":
            samples.append(
                _sample(
                    indicator,
                    evidence_class=evidence_class,
                    source_ref=source_ref,
                    value=retained,
                    denominator=baseline,
                    observed=retained,
                    shock_id=shock.shock_id,
                    shock_offset=shock_offset,
                )
            )
        elif baseline == 0:
            samples.append(
                _sample(
                    indicator,
                    evidence_class=evidence_class,
                    source_ref=source_ref,
                    coverage=ComparisonCoverage.COMPLETE,
                    reason=ComparisonReason.UNDEFINED_RATIO,
                    denominator=0,
                    observed=0,
                    shock_id=shock.shock_id,
                    shock_offset=shock_offset,
                )
            )
        else:
            samples.append(
                _sample(
                    indicator,
                    evidence_class=evidence_class,
                    source_ref=source_ref,
                    value=(retained * 1000) // baseline,
                    denominator=baseline,
                    observed=retained,
                    shock_id=shock.shock_id,
                    shock_offset=shock_offset,
                )
            )
    return tuple(samples)


def _series_for_scope(
    evidence: ComparisonCaptureEvidence,
    *,
    scope: ComparisonScope,
    windows: tuple[_FixedWindow, ...],
    candidate_members: dict[int, tuple[str, ...]] | None,
    view: ComparisonView,
    source_ref: str,
    shocks: tuple[ComparisonShock, ...],
) -> list[ComparisonSeries]:
    frames = _frame_index(evidence)
    batches = _batch_index(evidence)
    close_by_index = {window.index: window.closing_boundary for window in windows}
    series: list[ComparisonSeries] = []
    for indicator in comparison_registry_for_view(view):
        evidence_class = (
            indicator.evidence_class
            if scope.kind is ComparisonScopeKind.RUN
            else ComparisonEvidenceClass.ANALYTICAL
        )
        if indicator.family is ComparisonFamily.RESOURCE_SUSTAINABILITY:
            continue
        if indicator.family is ComparisonFamily.RESILIENCE:
            for shock in shocks:
                resilience_samples = _resilience_samples(
                    indicator,
                    evidence=evidence,
                    scope=scope,
                    shock=shock,
                    frames=frames,
                    candidate_members=candidate_members,
                    close_by_index=close_by_index,
                    source_ref=source_ref,
                )
                if resilience_samples:
                    series.append(
                        ComparisonSeries(
                            scope=scope,
                            family=indicator.family,
                            indicator_id=indicator.indicator_id,
                            shock_id=shock.shock_id,
                            samples=resilience_samples,
                        )
                    )
            continue
        samples: list[ComparisonSample] = []
        for window in windows:
            if not window.verified or window.frame is None:
                if indicator.temporal_basis is ComparisonTemporalBasis.FLOW:
                    samples.append(
                        _unavailable(
                            indicator,
                            evidence_class=evidence_class,
                            source_ref=source_ref,
                            reason=ComparisonReason.PROJECTION_GAP,
                            interval_start=window.start,
                            interval_end=window.end,
                        )
                    )
                else:
                    samples.append(
                        _unavailable(
                            indicator,
                            evidence_class=evidence_class,
                            source_ref=source_ref,
                            reason=ComparisonReason.PROJECTION_GAP,
                            boundary=window.closing_boundary,
                        )
                    )
                continue
            frame = window.frame
            cohort: set[str] | None = None
            if candidate_members is not None:
                cohort = _candidate_bodies_at_close(
                    candidate_members, window.index
                )
                if cohort is None:
                    _LOG.debug(
                        "[FIX] observer_comparison_candidate_absent scope=%s "
                        "window=%s indicator=%s",
                        scope.key,
                        window.index,
                        indicator.indicator_id,
                    )
                    samples.append(
                        _candidate_absent(
                            indicator,
                            evidence_class=evidence_class,
                            source_ref=source_ref,
                            window=window,
                        )
                    )
                    continue
            if indicator.indicator_id == "living_bodies":
                living = sum(
                    1
                    for body in frame.bodies
                    if body.living and (cohort is None or body.body_id in cohort)
                )
                samples.append(
                    _sample(
                        indicator,
                        evidence_class=evidence_class,
                        source_ref=source_ref,
                        value=living,
                        boundary=window.closing_boundary,
                    )
                )
            elif indicator.indicator_id == "completed_exchanges":
                count = 0
                verified = True
                for tick in range(window.start, window.end):
                    batch = batches.get(tick)
                    if batch is None:
                        verified = False
                        break
                    for row in batch.exchanges:
                        if cohort is None:
                            count += 1
                        elif row.actor_id in cohort and row.counterparty_id in cohort:
                            count += 1
                if verified:
                    samples.append(
                        _sample(
                            indicator,
                            evidence_class=evidence_class,
                            source_ref=source_ref,
                            value=count,
                            interval_start=window.start,
                            interval_end=window.end,
                        )
                    )
                else:
                    samples.append(
                        _unavailable(
                            indicator,
                            evidence_class=evidence_class,
                            source_ref=source_ref,
                            reason=ComparisonReason.PROJECTION_GAP,
                            interval_start=window.start,
                            interval_end=window.end,
                        )
                    )
            elif indicator.family is ComparisonFamily.INSTITUTIONS:
                owner_frame = frame.owner
                if owner_frame is None:
                    samples.append(
                        _unavailable(
                            indicator,
                            evidence_class=evidence_class,
                            source_ref=source_ref,
                            reason=ComparisonReason.NOT_CAPTURED,
                            boundary=window.closing_boundary,
                        )
                    )
                    continue
                owners = [
                    owner
                    for owner in owner_frame.owners
                    if owner.living and (cohort is None or owner.body_id in cohort)
                ]
                complete = [
                    owner
                    for owner in owners
                    if owner.institution_state is OwnerLaneState.COMPLETE
                ]
                if not owners:
                    samples.append(
                        _sample(
                            indicator,
                            evidence_class=evidence_class,
                            source_ref=source_ref,
                            value=0,
                            denominator=0,
                            observed=0,
                            boundary=window.closing_boundary,
                        )
                    )
                elif not complete:
                    reason = (
                        ComparisonReason.CHANNEL_OFF
                        if all(
                            owner.institution_state is OwnerLaneState.OFF
                            for owner in owners
                        )
                        else ComparisonReason.OWNER_COVERAGE_MISSING
                    )
                    samples.append(
                        _unavailable(
                            indicator,
                            evidence_class=evidence_class,
                            source_ref=source_ref,
                            reason=reason,
                            boundary=window.closing_boundary,
                        )
                    )
                else:
                    samples.append(
                        _sample(
                            indicator,
                            evidence_class=evidence_class,
                            source_ref=source_ref,
                            value=sum(
                                len(owner.recognized_concept_ids) for owner in complete
                            ),
                            denominator=len(owners),
                            observed=len(complete),
                            boundary=window.closing_boundary,
                        )
                    )
            elif indicator.family is ComparisonFamily.TECHNOLOGY:
                owner_frame = frame.owner
                if owner_frame is None:
                    samples.append(
                        _unavailable(
                            indicator,
                            evidence_class=evidence_class,
                            source_ref=source_ref,
                            reason=ComparisonReason.NOT_CAPTURED,
                            boundary=window.closing_boundary,
                        )
                    )
                    continue
                owners = [
                    owner
                    for owner in owner_frame.owners
                    if owner.living and (cohort is None or owner.body_id in cohort)
                ]
                complete = [
                    owner
                    for owner in owners
                    if owner.knowledge_state is OwnerLaneState.COMPLETE
                ]
                if not owners:
                    samples.append(
                        _sample(
                            indicator,
                            evidence_class=evidence_class,
                            source_ref=source_ref,
                            value=0,
                            denominator=0,
                            observed=0,
                            boundary=window.closing_boundary,
                        )
                    )
                elif not complete:
                    reason = (
                        ComparisonReason.CHANNEL_OFF
                        if all(
                            owner.knowledge_state is OwnerLaneState.OFF
                            for owner in owners
                        )
                        else ComparisonReason.OWNER_COVERAGE_MISSING
                    )
                    samples.append(
                        _unavailable(
                            indicator,
                            evidence_class=evidence_class,
                            source_ref=source_ref,
                            reason=reason,
                            boundary=window.closing_boundary,
                        )
                    )
                else:
                    pairs = {
                        (owner.agent_id, key)
                        for owner in complete
                        for key in owner.active_content_keys
                    }
                    samples.append(
                        _sample(
                            indicator,
                            evidence_class=evidence_class,
                            source_ref=source_ref,
                            value=len(pairs),
                            denominator=len(owners),
                            observed=len(complete),
                            boundary=window.closing_boundary,
                        )
                    )
            elif indicator.family is ComparisonFamily.CULTURE:
                owner_frame = frame.owner
                if owner_frame is None:
                    samples.append(
                        _unavailable(
                            indicator,
                            evidence_class=evidence_class,
                            source_ref=source_ref,
                            reason=ComparisonReason.NOT_CAPTURED,
                            boundary=window.closing_boundary,
                        )
                    )
                    continue
                owners = [
                    owner
                    for owner in owner_frame.owners
                    if owner.living and (cohort is None or owner.body_id in cohort)
                ]
                observed_owner_ids = {
                    owner.agent_id
                    for owner in owners
                    if owner.agent_id in owner_frame.cultural_observed_owner_ids
                }
                if not owners:
                    samples.append(
                        _sample(
                            indicator,
                            evidence_class=evidence_class,
                            source_ref=source_ref,
                            value=0,
                            denominator=0,
                            observed=0,
                            boundary=window.closing_boundary,
                        )
                    )
                elif owner_frame.culture_channel is OwnerLaneState.OFF:
                    samples.append(
                        _unavailable(
                            indicator,
                            evidence_class=evidence_class,
                            source_ref=source_ref,
                            reason=ComparisonReason.CHANNEL_OFF,
                            boundary=window.closing_boundary,
                        )
                    )
                elif not observed_owner_ids:
                    samples.append(
                        _unavailable(
                            indicator,
                            evidence_class=evidence_class,
                            source_ref=source_ref,
                            reason=ComparisonReason.OWNER_COVERAGE_MISSING,
                            boundary=window.closing_boundary,
                        )
                    )
                else:
                    traits = {
                        (owner, trait)
                        for owner, trait in owner_frame.cultural_traits
                        if owner in observed_owner_ids
                    }
                    samples.append(
                        _sample(
                            indicator,
                            evidence_class=evidence_class,
                            source_ref=source_ref,
                            value=len(traits),
                            denominator=len(owners),
                            observed=len(observed_owner_ids),
                            boundary=window.closing_boundary,
                        )
                    )
            elif indicator.family is ComparisonFamily.SCIENTIFIC_MODELS:
                owner_frame = frame.owner
                if owner_frame is None:
                    samples.append(
                        _unavailable(
                            indicator,
                            evidence_class=evidence_class,
                            source_ref=source_ref,
                            reason=ComparisonReason.NOT_CAPTURED,
                            interval_start=window.start,
                            interval_end=window.end,
                        )
                    )
                    continue
                owner_ids = [
                    owner.agent_id
                    for owner in owner_frame.owners
                    if owner.living and (cohort is None or owner.body_id in cohort)
                ]
                issued = [
                    row
                    for row in owner_frame.forecasts
                    if row.owner_id in owner_ids
                    and window.start <= row.issued_tick < window.end
                ]
                observed_owner_ids = {
                    owner
                    for owner in owner_frame.science_observed_owner_ids
                    if owner in owner_ids
                }
                if owner_frame.science_channel is OwnerLaneState.OFF:
                    samples.append(
                        _unavailable(
                            indicator,
                            evidence_class=evidence_class,
                            source_ref=source_ref,
                            reason=ComparisonReason.CHANNEL_OFF,
                            interval_start=window.start,
                            interval_end=window.end,
                        )
                    )
                elif indicator.indicator_id == "issued_model_forecasts":
                    samples.append(
                        _sample(
                            indicator,
                            evidence_class=evidence_class,
                            source_ref=source_ref,
                            value=len(issued),
                            denominator=len(owner_ids),
                            observed=len(observed_owner_ids),
                            interval_start=window.start,
                            interval_end=window.end,
                        )
                    )
                else:
                    with_outcome = [
                        row
                        for row in issued
                        if row.observed and row.target_tick <= window.closing_boundary
                    ]
                    samples.append(
                        _sample(
                            indicator,
                            evidence_class=evidence_class,
                            source_ref=source_ref,
                            value=len(with_outcome),
                            denominator=len(issued),
                            observed=len(with_outcome),
                            interval_start=window.start,
                            interval_end=window.end,
                        )
                    )
        if samples:
            series.append(
                ComparisonSeries(
                    scope=scope,
                    family=indicator.family,
                    indicator_id=indicator.indicator_id,
                    samples=tuple(samples),
                )
            )
    series.extend(
        _stock_series(
            evidence,
            scope=scope,
            windows=windows,
            candidate_members=candidate_members,
            view=view,
            source_ref=source_ref,
        )
    )
    return series


def _coverage(snapshot_series: list[ComparisonSeries]) -> ComparisonCoverageSummary:
    observed = 0
    expected = 0
    for series in snapshot_series:
        for sample in series.samples:
            expected += 1
            if sample.coverage is ComparisonCoverage.COMPLETE:
                observed += 1
    coverage = (
        ComparisonCoverage.COMPLETE
        if observed == expected
        else ComparisonCoverage.PARTIAL
    )
    return ComparisonCoverageSummary(
        coverage=coverage, observed=observed, expected=expected
    )


def _build_snapshot(
    evidence: ComparisonCaptureEvidence,
    *,
    view: ComparisonView,
    researcher_records: tuple[MacroSocietyRecord, ...],
    researcher_members: dict[str, dict[int, tuple[str, ...]]],
) -> ComparisonSnapshot:
    windows = _fixed_windows(evidence)
    run_scope = ComparisonScope(kind=ComparisonScopeKind.RUN, run_id=evidence.run_id)
    scopes: list[ComparisonScope] = [run_scope]
    selected_records = tuple(
        sorted(
            researcher_records,
            key=lambda record: (
                record.first_tick,
                record.macro_society_id,
            ),
        )
    )[:64]
    if view is ComparisonView.RESEARCHER:
        scopes.extend(
            ComparisonScope(
                kind=ComparisonScopeKind.CANDIDATE,
                run_id=evidence.run_id,
                candidate_id=record.macro_society_id,
            )
            for record in selected_records
        )
    shocks = _shocks(evidence)
    source_manifest = _source_manifest(
        evidence, researcher=view is ComparisonView.RESEARCHER
    )
    if evidence.seal_reason is not None:
        source_manifest = tuple(
            ComparisonSourceRef(source.name, source.digest, "sealed")
            if source.name == "journal"
            else source
            for source in source_manifest
        )
    source_ref = next(
        source.digest for source in source_manifest if source.name == "journal"
    )
    series = _series_for_scope(
        evidence,
        scope=run_scope,
        windows=windows,
        candidate_members=None,
        view=view,
        source_ref=source_ref,
        shocks=shocks,
    )
    if view is ComparisonView.RESEARCHER:
        for record in selected_records:
            scope = ComparisonScope(
                kind=ComparisonScopeKind.CANDIDATE,
                run_id=evidence.run_id,
                candidate_id=record.macro_society_id,
            )
            series.extend(
                _series_for_scope(
                    evidence,
                    scope=scope,
                    windows=windows,
                    candidate_members=researcher_members.get(
                        record.macro_society_id, {}
                    ),
                    view=view,
                    source_ref=source_ref,
                    shocks=shocks,
                )
            )
    series = sorted(
        series,
        key=lambda item: (
            item.scope.key,
            item.family.value,
            item.indicator_id,
            "" if item.stratum is None else item.stratum.key,
            item.shock_id or "",
        ),
    )
    budget_sealed = False
    if (
        len(series) > MAX_COMPARISON_SERIES
        or sum(len(item.samples) for item in series) > MAX_COMPARISON_SAMPLES
    ):
        budget_sealed = True
        kept: list[ComparisonSeries] = []
        samples = 0
        for item in series:
            if len(kept) >= MAX_COMPARISON_SERIES:
                break
            if samples + len(item.samples) > MAX_COMPARISON_SAMPLES:
                break
            kept.append(item)
            samples += len(item.samples)
        series = kept
    if budget_sealed:
        source_manifest = tuple(
            ComparisonSourceRef(source.name, source.digest, "budget_sealed")
            if source.name == "journal"
            else source
            for source in source_manifest
        )
    snapshot = ComparisonSnapshot(
        run_id=evidence.run_id,
        view=view,
        head_boundary=evidence.head_boundary,
        predecessor_commit_hash=evidence.predecessor_commit_hash,
        source_manifest=source_manifest,
        scopes=tuple(scopes),
        indicators=comparison_registry_for_view(view),
        shocks=shocks,
        series=tuple(series),
        coverage=_coverage(series),
        revision="",
    )
    _LOG.info(
        "observer_comparison_projection run=%s view=%s head=%s scopes=%s "
        "series=%s coverage=%s/%s budget_sealed=%s",
        evidence.run_id,
        view.value,
        evidence.head_boundary,
        len(snapshot.scopes),
        len(snapshot.series),
        snapshot.coverage.observed,
        snapshot.coverage.expected,
        budget_sealed,
    )
    return snapshot


def build_observer_comparison_snapshots(
    evidence: ComparisonCaptureEvidence,
) -> ComparisonBundle:
    """Build independent objective and researcher projections."""
    if type(evidence) is not ComparisonCaptureEvidence:
        raise ComparisonArtifactError("observer_comparison_invalid_evidence")
    if evidence.head_boundary > 0 and evidence.predecessor_commit_hash is None:
        raise ComparisonArtifactError("observer_comparison_invalid_commit")
    if not evidence.frames:
        raise ComparisonArtifactError("observer_comparison_empty_evidence")
    windows = _fixed_windows(evidence)
    records, members = _candidate_windows(windows)
    objective = _build_snapshot(
        evidence,
        view=ComparisonView.OBJECTIVE,
        researcher_records=records,
        researcher_members=members,
    )
    researcher = _build_snapshot(
        evidence,
        view=ComparisonView.RESEARCHER,
        researcher_records=records,
        researcher_members=members,
    )
    return ComparisonBundle(objective=objective, researcher=researcher)


def publish_observer_comparison(
    *,
    evidence: ComparisonCaptureEvidence,
    port: ComparisonPublicationPort,
    created_at_utc: str,
) -> tuple[ComparisonSnapshotRef, ComparisonSnapshotRef]:
    """Build both projections and hand them to the injected publication port."""
    bundle = build_observer_comparison_snapshots(evidence)
    refs: list[ComparisonSnapshotRef] = []
    for snapshot in (bundle.objective, bundle.researcher):
        publication = ComparisonPublication(
            snapshot=snapshot,
            payload=encode_comparison_snapshot(snapshot),
            created_at_utc=created_at_utc,
        )
        ref = port.publish(publication)
        refs.append(ref)
        _LOG.info(
            "observer_comparison_published run=%s view=%s revision=%s",
            snapshot.run_id,
            snapshot.view.value,
            ref.revision,
        )
    return refs[0], refs[1]
