"""Explicit conversion from a sealed harvest to a neutral published snapshot.

Nothing here runs automatically. A caller must hold a verified completed-run
harvest and must explicitly invoke publication through a neutral port.
"""

from __future__ import annotations

import hashlib
import logging
from typing import Final, Literal, NoReturn, cast

from analysis.civilization_candidates import (
    CivilizationRegionalPanel as AnalysisRegionalPanel,
)
from analysis.civilization_candidates import (
    detect_window,
)
from analysis.civilization_history_evidence import CivilizationEvidenceWindow
from analysis.civilization_transitions import (
    CIVILIZATION_TRANSITION_POLICY_VERSION,
    build_civilization_history,
)
from experiments.civilization_analytics_capture import (
    CIVILIZATION_ANALYTICS_POLICY_VERSION,
    CivilizationAnalyticsCaptureResult,
    CivilizationAnalyticsCompletedHarvest,
)
from experiments.civilization_analytics_sources import (
    CivilizationAlignmentError,
    align_civilization_evidence,
)
from simulation.civilization_analytics_models import (
    CIVILIZATION_ANALYTICS_SNAPSHOT_SCHEMA,
    CivilizationAnalyticsSnapshot,
    CivilizationAnalyticsSnapshotRef,
    CivilizationRegionPanel,
    CivilizationSnapshotCandidate,
    CivilizationSnapshotCoverage,
    CivilizationSnapshotTransition,
    CivilizationSnapshotWindow,
    CivilizationSourceEntry,
    CivilizationWitnessRow,
)
from simulation.civilization_analytics_ports import (
    CivilizationAnalyticsPublicationError,
    CivilizationAnalyticsPublisher,
)
from simulation.runner_models import (
    SimulationRunnerResult,
    is_failure_stop_reason,
)

__all__ = [
    "build_civilization_analytics_snapshot",
    "publish_civilization_analytics",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.civilization_analytics_publication"
)


def _fail(code: str) -> NoReturn:
    raise CivilizationAnalyticsPublicationError(code)


def _witness_id(
    *,
    run_id: str,
    study_id: str,
    window_start: int,
    window_end: int,
    lane: str,
    carrier_kind: str,
    native_key: str,
) -> str:
    payload = "|".join(
        (
            "civilization-analytics-witness.v1",
            run_id,
            study_id,
            str(window_start),
            str(window_end),
            lane,
            carrier_kind,
            native_key,
        )
    )
    return "civ-wit:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _lane_manifest(
    harvest: CivilizationAnalyticsCompletedHarvest,
    aligned: tuple[CivilizationEvidenceWindow, ...],
) -> tuple[CivilizationSourceEntry, ...]:
    lanes = ("culture", "demography", "economy", "institutions", "macro_society")
    rows: list[CivilizationSourceEntry] = []
    for lane in lanes:
        statuses = []
        parts: list[str] = []
        for window in aligned:
            coverage = window.coverage_for(lane)
            statuses.append(coverage.status)
            parts.append(
                f"{window.window_index}:{coverage.status}:"
                f"{coverage.expected}:{coverage.observed}:"
                f"{coverage.reason_code or ''}"
            )
        status: Literal["complete", "partial", "unavailable"]
        if statuses and all(item == "complete" for item in statuses):
            status = "complete"
        elif statuses and all(item == "unavailable" for item in statuses):
            status = "unavailable"
        else:
            status = "partial" if statuses else "unavailable"
        digest = (
            hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
            if status != "unavailable"
            else None
        )
        rows.append(
            CivilizationSourceEntry(
                lane=lane,
                source_kind=f"civilization-analytics-{lane}-v1",
                source_version=CIVILIZATION_ANALYTICS_POLICY_VERSION,
                covered_start=0,
                covered_end=harvest.ticks_committed,
                status=status,
                digest=digest,
                reason_code=None if status == "complete" else f"{lane}_{status}",
            )
        )
    return tuple(rows)


def _coverage(
    window: CivilizationEvidenceWindow,
) -> tuple[CivilizationSnapshotCoverage, ...]:
    return tuple(
        CivilizationSnapshotCoverage(
            lane=row.lane,
            status=row.status,
            expected=row.expected,
            observed=row.observed,
            reason_code=row.reason_code,
        )
        for row in window.coverage
    )


def _panel(row: AnalysisRegionalPanel) -> CivilizationRegionPanel:
    return CivilizationRegionPanel(
        region_id=row.region_id,
        occupant_count=row.occupant_count,
        cohort_counts=tuple(row.cohort_counts),
        institution_count=row.institution_count,
        institution_owner_denominator=row.institution_owner_denominator,
        exchange_counts=tuple(row.exchange_counts),
        exchange_receipt_denominator=row.exchange_receipt_denominator,
        cultural_counts=tuple(row.cultural_counts),
        cultural_owner_denominator=row.cultural_owner_denominator,
    )


def _snapshot(
    harvest: CivilizationAnalyticsCompletedHarvest,
) -> CivilizationAnalyticsSnapshot:
    try:
        aligned = align_civilization_evidence(harvest)
    except CivilizationAlignmentError as exc:
        raise CivilizationAnalyticsPublicationError(exc.reason_code) from exc
    detections = tuple(detect_window(window) for window in aligned)
    history = build_civilization_history(
        harvest.run_id,
        harvest.study_id,
        harvest.study_region_ids,
        detections,
        policy_version=CIVILIZATION_TRANSITION_POLICY_VERSION,
    )

    detection_by_index = {row.window_index: row for row in detections}
    windows = tuple(
        CivilizationSnapshotWindow(
            window_index=row.window_index,
            tick_start=row.tick_start,
            tick_end=row.tick_end,
            status=detection_by_index[row.window_index].status,
            coverage=_coverage(row),
        )
        for row in aligned
    )
    candidate_by_key = {
        candidate.candidate_key: candidate
        for detection in detections
        for candidate in detection.candidates
    }

    witness_rows: dict[str, CivilizationWitnessRow] = {}
    root_index: dict[tuple[int, str, str], str] = {}
    member_region = {
        member.agent_id: member.region_id
        for window in aligned
        for member in window.members
    }
    candidates: list[CivilizationSnapshotCandidate] = []
    for node in history.nodes:
        draft = candidate_by_key[node.candidate_key]
        proof_ids: list[str] = []
        proof_contexts = {
            (row.lane, row.context_key) for row in draft.proof_witnesses
        }
        for witness in draft.witnesses:
            witness_id = _witness_id(
                run_id=harvest.run_id,
                study_id=harvest.study_id,
                window_start=node.window_start,
                window_end=node.window_end,
                lane=witness.lane,
                carrier_kind=witness.carrier_kind,
                native_key=witness.context_key,
            )
            regions = tuple(
                sorted(
                    {
                        member_region[witness.owner_a],
                        member_region[witness.owner_b],
                    }
                )
            )
            witness_rows[witness_id] = CivilizationWitnessRow(
                witness_id=witness_id,
                lane=witness.lane,
                carrier_kind=witness.carrier_kind,
                window_start=node.window_start,
                window_end=node.window_end,
                region_ids=regions,
            )
            if (witness.lane, witness.context_key) in proof_contexts:
                proof_ids.append(witness_id)
            root_index.setdefault(
                (node.window_start, witness.lane, witness.root_a), witness_id
            )
            root_index.setdefault(
                (node.window_start, witness.lane, witness.root_b), witness_id
            )
        candidates.append(
            CivilizationSnapshotCandidate(
                civilization_id=node.civilization_id,
                window_index=node.window_index,
                window_start=node.window_start,
                window_end=node.window_end,
                annotation=node.annotation,
                region_ids=node.region_ids,
                panels=tuple(_panel(row) for row in draft.panels),
                proof_witness_ids=tuple(sorted(proof_ids)),
            )
        )

    transitions: list[CivilizationSnapshotTransition] = []
    for transition in history.transitions:
        institution_witness = None
        cultural_witness = None
        if transition.institution_witness is not None:
            institution_witness = root_index.get(
                (
                    transition.target_window_start,
                    "institutions",
                    transition.institution_witness,
                )
            ) or root_index.get(
                (
                    transition.source_window_start,
                    "institutions",
                    transition.institution_witness,
                )
            )
        if transition.cultural_witness is not None:
            cultural_witness = root_index.get(
                (
                    transition.target_window_start,
                    "culture",
                    transition.cultural_witness,
                )
            ) or root_index.get(
                (
                    transition.source_window_start,
                    "culture",
                    transition.cultural_witness,
                )
            )
        if institution_witness is None and cultural_witness is None:
            _fail("civilization_analytics_incompatible_source")
        transitions.append(
            CivilizationSnapshotTransition(
                transition_id=transition.transition_id,
                source_id=transition.source_id,
                target_id=transition.target_id,
                source_window_start=transition.source_window_start,
                target_window_start=transition.target_window_start,
                labels=transition.labels,
                added_region_ids=transition.added_region_ids,
                removed_region_ids=transition.removed_region_ids,
                shared_owner_count=transition.shared_owner_count,
                previous_owner_count=transition.previous_owner_count,
                current_owner_count=transition.current_owner_count,
                institution_witness_id=institution_witness,
                cultural_witness_id=cultural_witness,
            )
        )

    return CivilizationAnalyticsSnapshot(
        schema_version=CIVILIZATION_ANALYTICS_SNAPSHOT_SCHEMA,
        policy_version=CIVILIZATION_ANALYTICS_POLICY_VERSION,
        run_id=harvest.run_id,
        study_id=harvest.study_id,
        ticks_committed=harvest.ticks_committed,
        region_ids=harvest.study_region_ids,
        source_manifest=_lane_manifest(harvest, aligned),
        windows=windows,
        candidates=tuple(candidates),
        transitions=tuple(transitions),
        witnesses=tuple(witness_rows.values()),
    )


def build_civilization_analytics_snapshot(
    harvest: CivilizationAnalyticsCompletedHarvest,
) -> CivilizationAnalyticsSnapshot:
    """Build one canonical snapshot from a verified completed harvest."""

    if type(harvest) is not CivilizationAnalyticsCompletedHarvest:
        raise TypeError("harvest must be CivilizationAnalyticsCompletedHarvest")
    snapshot = _snapshot(harvest)
    _LOG.debug(
        "civilization_analytics_snapshot_built run_id=%s study=%s windows=%s "
        "candidates=%s transitions=%s",
        snapshot.run_id,
        snapshot.study_id,
        len(snapshot.windows),
        len(snapshot.candidates),
        len(snapshot.transitions),
    )
    return snapshot


def publish_civilization_analytics(
    capture_result: CivilizationAnalyticsCaptureResult,
    publisher: CivilizationAnalyticsPublisher,
) -> CivilizationAnalyticsSnapshotRef:
    """Explicitly publish one verified completed harvest, never automatically."""

    if type(capture_result) is not CivilizationAnalyticsCaptureResult:
        _fail("civilization_analytics_invalid_snapshot")
    if capture_result.status not in {"complete", "partial"}:
        _fail("civilization_analytics_incompatible_source")
    result = cast(SimulationRunnerResult, capture_result.result)
    if type(result) is not SimulationRunnerResult:
        _fail("civilization_analytics_invalid_snapshot")
    if is_failure_stop_reason(result.stop_reason):
        _fail("civilization_analytics_incompatible_source")
    harvest = capture_result.harvest
    if harvest is None or type(harvest) is not CivilizationAnalyticsCompletedHarvest:
        _fail("civilization_analytics_incompatible_source")
    if result.run_id.value != harvest.run_id:
        _fail("civilization_analytics_incompatible_source")
    if result.ticks_committed != harvest.ticks_committed:
        _fail("civilization_analytics_incompatible_source")
    snapshot = build_civilization_analytics_snapshot(harvest)
    ref = publisher.publish(snapshot)
    if type(ref) is not CivilizationAnalyticsSnapshotRef:
        _fail("civilization_analytics_invalid_snapshot")
    _LOG.info(
        "civilization_analytics_published run_id=%s study=%s digest=%s "
        "candidates=%s transitions=%s",
        snapshot.run_id,
        snapshot.study_id,
        ref.digest,
        len(snapshot.candidates),
        len(snapshot.transitions),
    )
    return ref
