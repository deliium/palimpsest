"""Opt-in cognitive-fidelity capture over ordinary finalized runner ticks.

The collector is metadata-only. It never observes prompts, memories, beliefs,
commands, or world state, and its failure cannot change scientific execution.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Final, Literal

from simulation.cognitive_lod_evidence import (
    MAX_COGNITIVE_LOD_REPORT_OWNER_ROWS,
    CognitiveLodCaptureQuotaExceeded,
    CognitiveLodCoverage,
    CognitiveLodFinalizedTick,
)
from simulation.runner import SimulationRunner
from simulation.runner_models import SimulationRunnerResult

__all__ = [
    "COGNITIVE_LOD_REPORT_VERSION",
    "MAX_COGNITIVE_LOD_FRAMES",
    "MAX_COGNITIVE_LOD_REPORT_BYTES",
    "CognitiveLodCaptureResult",
    "CognitiveLodReport",
    "encode_cognitive_lod_report",
    "run_with_cognitive_lod_capture",
]

_LOG: Final[logging.Logger] = logging.getLogger("experiments.cognitive_lod_capture")

COGNITIVE_LOD_REPORT_VERSION: Final[str] = "cognitive-lod-report-v1"
MAX_COGNITIVE_LOD_FRAMES: Final[int] = 10_000
MAX_COGNITIVE_LOD_REPORT_BYTES: Final[int] = 32 * 1024 * 1024
_HEADER_ALLOWANCE_BYTES: Final[int] = 1024 * 1024
_FRAME_BYTE_LIMIT: Final[int] = MAX_COGNITIVE_LOD_REPORT_BYTES - _HEADER_ALLOWANCE_BYTES

CognitiveLodCaptureStatus = Literal[
    "disabled",
    "complete",
    "partial",
    "unavailable",
]


@dataclass(frozen=True, slots=True)
class CognitiveLodReport:
    """Immutable bounded fidelity evidence for one ordinary run."""

    status: CognitiveLodCaptureStatus
    reason_code: str | None
    run_id: str
    config_fingerprint: str
    stop_reason: str
    committed_through_boundary: int
    finalized_through_boundary: int
    captured_ranges: tuple[tuple[int, int], ...]
    frame_count: int
    owner_row_count: int
    level_owner_ticks: tuple[tuple[str, int], ...]
    level_due_owner_ticks: tuple[tuple[str, int], ...]
    observed_transitions: tuple[tuple[str, int], ...]

    def to_document(self) -> dict[str, object]:
        return {
            "schema_version": COGNITIVE_LOD_REPORT_VERSION,
            "status": self.status,
            "reason_code": self.reason_code,
            "run_id": self.run_id,
            "config_fingerprint": self.config_fingerprint,
            "stop_reason": self.stop_reason,
            "committed_through_boundary": self.committed_through_boundary,
            "finalized_through_boundary": self.finalized_through_boundary,
            "captured_ranges": [list(item) for item in self.captured_ranges],
            "frame_count": self.frame_count,
            "owner_row_count": self.owner_row_count,
            "level_owner_ticks": dict(self.level_owner_ticks),
            "level_due_owner_ticks": dict(self.level_due_owner_ticks),
            "observed_transitions": dict(self.observed_transitions),
        }


@dataclass(frozen=True, slots=True)
class CognitiveLodCaptureResult:
    """Native result plus optional detached fidelity evidence."""

    result: SimulationRunnerResult
    report: CognitiveLodReport


def _encode_frame(frame: CognitiveLodFinalizedTick) -> bytes:
    document = {
        "observation_tick": frame.observation_tick,
        "resulting_tick": frame.resulting_tick,
        "owners": [
            {
                "agent_id": row.agent_id.value,
                "level": row.level.value,
                "expanded_pass_due": row.expanded_pass_due,
            }
            for row in frame.owners
        ],
    }
    return json.dumps(
        document,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


class _CognitiveLodCollector:
    __slots__ = ("_bytes", "_frame_bytes", "_frames", "_owner_rows")

    def __init__(self) -> None:
        self._frames: list[CognitiveLodFinalizedTick] = []
        self._owner_rows = 0
        self._bytes = 0
        self._frame_bytes: list[bytes] = []

    def publish(self, frame: CognitiveLodFinalizedTick) -> None:
        if type(frame) is not CognitiveLodFinalizedTick:
            raise ValueError("invalid_frame")
        if self._frames and frame.observation_tick <= self._frames[-1].observation_tick:
            raise ValueError("frame_order")
        if len(self._frames) >= MAX_COGNITIVE_LOD_FRAMES:
            raise CognitiveLodCaptureQuotaExceeded("frames")
        if self._owner_rows + len(frame.owners) > MAX_COGNITIVE_LOD_REPORT_OWNER_ROWS:
            raise CognitiveLodCaptureQuotaExceeded("owner_rows")
        encoded = _encode_frame(frame)
        if self._bytes + len(encoded) > _FRAME_BYTE_LIMIT:
            raise CognitiveLodCaptureQuotaExceeded("bytes")
        self._frames.append(frame)
        self._frame_bytes.append(encoded)
        self._owner_rows += len(frame.owners)
        self._bytes += len(encoded)

    @property
    def frames(self) -> tuple[CognitiveLodFinalizedTick, ...]:
        return tuple(self._frames)

    def build_report(
        self,
        *,
        runner: SimulationRunner,
        result: SimulationRunnerResult,
        coverage: CognitiveLodCoverage,
        fault: tuple[str, int] | None,
    ) -> CognitiveLodReport:
        level_counts: dict[str, int] = {}
        due_counts: dict[str, int] = {}
        transitions: dict[str, int] = {}
        ranges: list[tuple[int, int]] = []
        previous_rows: dict[str, str] | None = None
        previous_tick: int | None = None
        gap_boundaries = 0
        for frame in self._frames:
            adjacent = (
                previous_tick is not None
                and frame.observation_tick == previous_tick + 1
            )
            if previous_tick is None or not adjacent:
                if previous_tick is not None:
                    gap_boundaries += 1
                ranges.append((frame.observation_tick, frame.observation_tick + 1))
            else:
                ranges[-1] = (ranges[-1][0], frame.observation_tick + 1)
            previous_tick = frame.observation_tick
            current_rows = {row.agent_id.value: row.level.value for row in frame.owners}
            # Observed transitions require the same owner in adjacent captured
            # ticks; a captured evidence gap is never bridged.
            if adjacent and previous_rows is not None:
                for owner, level in current_rows.items():
                    before = previous_rows.get(owner)
                    if before is not None and before != level:
                        key = f"{before}->{level}"
                        transitions[key] = transitions.get(key, 0) + 1
            for row in frame.owners:
                level = row.level.value
                level_counts[level] = level_counts.get(level, 0) + 1
                if row.expanded_pass_due:
                    due_counts[level] = due_counts.get(level, 0) + 1
            previous_rows = current_rows
        if gap_boundaries:
            _LOG.debug(
                "cognitive_lod_captured_gap_boundaries run_id=%s count=%s",
                result.run_id.value,
                gap_boundaries,
            )
        covered = tuple(ranges) == ((0, coverage.committed_through_boundary),)
        complete = (
            bool(self._frames)
            and coverage.committed_through_boundary > 0
            and coverage.finalized_through_boundary
            == coverage.committed_through_boundary
            and fault is None
            and covered
        )
        if complete:
            status: CognitiveLodCaptureStatus = "complete"
            reason: str | None = None
        elif self._frames:
            status = "partial"
            if fault is not None:
                reason = fault[0]
            elif (
                coverage.finalized_through_boundary
                < coverage.committed_through_boundary
            ):
                reason = "unfinalized_commit"
            elif coverage.committed_through_boundary == 0:
                reason = "no_finalized_frames"
            else:
                reason = "missing_finalized_frames"
        else:
            status = "unavailable"
            if fault is not None:
                reason = fault[0]
            elif (
                coverage.finalized_through_boundary
                < coverage.committed_through_boundary
            ):
                reason = "unfinalized_commit"
            elif coverage.committed_through_boundary == 0:
                reason = "no_finalized_frames"
            else:
                reason = "missing_finalized_frames"
        return CognitiveLodReport(
            status=status,
            reason_code=reason,
            run_id=result.run_id.value,
            config_fingerprint=runner.config_fingerprint,
            stop_reason=result.stop_reason.value,
            committed_through_boundary=coverage.committed_through_boundary,
            finalized_through_boundary=coverage.finalized_through_boundary,
            captured_ranges=tuple(ranges),
            frame_count=len(self._frames),
            owner_row_count=self._owner_rows,
            level_owner_ticks=tuple(sorted(level_counts.items())),
            level_due_owner_ticks=tuple(sorted(due_counts.items())),
            observed_transitions=tuple(sorted(transitions.items())),
        )


def encode_cognitive_lod_report(report: CognitiveLodReport) -> bytes:
    """Encode the report as strict sorted-key compact UTF-8 JSON."""
    if type(report) is not CognitiveLodReport:
        raise TypeError("encode_cognitive_lod_report requires CognitiveLodReport")
    payload = json.dumps(
        report.to_document(),
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    if len(payload) > MAX_COGNITIVE_LOD_REPORT_BYTES:
        raise ValueError("cognitive_lod_report_too_large")
    return payload


async def run_with_cognitive_lod_capture(
    runner: SimulationRunner, *, capture: bool = False
) -> CognitiveLodCaptureResult:
    """Run once and optionally return bounded finalized fidelity evidence."""
    if type(runner) is not SimulationRunner:
        raise TypeError("runner must be SimulationRunner")
    if type(capture) is not bool:
        raise TypeError("capture must be bool")
    if not capture:
        result = await runner.run()
        return CognitiveLodCaptureResult(
            result=result,
            report=CognitiveLodReport(
                status="disabled",
                reason_code=None,
                run_id=result.run_id.value,
                config_fingerprint=runner.config_fingerprint,
                stop_reason=result.stop_reason.value,
                committed_through_boundary=runner.cognitive_lod_coverage().committed_through_boundary,
                finalized_through_boundary=runner.cognitive_lod_coverage().finalized_through_boundary,
                captured_ranges=(),
                frame_count=0,
                owner_row_count=0,
                level_owner_ticks=(),
                level_due_owner_ticks=(),
                observed_transitions=(),
            ),
        )
    if runner.config.cognitive_lod is None:
        result = await runner.run()
        return CognitiveLodCaptureResult(
            result=result,
            report=CognitiveLodReport(
                status="unavailable",
                reason_code="not_configured",
                run_id=result.run_id.value,
                config_fingerprint=runner.config_fingerprint,
                stop_reason=result.stop_reason.value,
                committed_through_boundary=runner.cognitive_lod_coverage().committed_through_boundary,
                finalized_through_boundary=runner.cognitive_lod_coverage().finalized_through_boundary,
                captured_ranges=(),
                frame_count=0,
                owner_row_count=0,
                level_owner_ticks=(),
                level_due_owner_ticks=(),
                observed_transitions=(),
            ),
        )
    if runner.ticks_committed > 0 or getattr(runner, "_started", False):
        result = await runner.run()
        return CognitiveLodCaptureResult(
            result=result,
            report=CognitiveLodReport(
                status="unavailable",
                reason_code="runner_already_started",
                run_id=result.run_id.value,
                config_fingerprint=runner.config_fingerprint,
                stop_reason=result.stop_reason.value,
                committed_through_boundary=runner.cognitive_lod_coverage().committed_through_boundary,
                finalized_through_boundary=runner.cognitive_lod_coverage().finalized_through_boundary,
                captured_ranges=(),
                frame_count=0,
                owner_row_count=0,
                level_owner_ticks=(),
                level_due_owner_ticks=(),
                observed_transitions=(),
            ),
        )
    collector = _CognitiveLodCollector()
    try:
        runner.set_cognitive_lod_sink(collector)
    except Exception:
        result = await runner.run()
        return CognitiveLodCaptureResult(
            result=result,
            report=CognitiveLodReport(
                status="unavailable",
                reason_code="sink_registration_failed",
                run_id=result.run_id.value,
                config_fingerprint=runner.config_fingerprint,
                stop_reason=result.stop_reason.value,
                committed_through_boundary=runner.cognitive_lod_coverage().committed_through_boundary,
                finalized_through_boundary=runner.cognitive_lod_coverage().finalized_through_boundary,
                captured_ranges=(),
                frame_count=0,
                owner_row_count=0,
                level_owner_ticks=(),
                level_due_owner_ticks=(),
                observed_transitions=(),
            ),
        )
    result = await runner.run()
    report = collector.build_report(
        runner=runner,
        result=result,
        coverage=runner.cognitive_lod_coverage(),
        fault=runner.cognitive_lod_capture_fault,
    )
    encoded = encode_cognitive_lod_report(report)
    _LOG.debug(
        "cognitive_lod_report_built run_id=%s status=%s frames=%s rows=%s bytes=%s",
        report.run_id,
        report.status,
        report.frame_count,
        report.owner_row_count,
        len(encoded),
    )
    return CognitiveLodCaptureResult(result=result, report=report)
