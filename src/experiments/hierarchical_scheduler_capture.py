"""Detached coarse analytics over finalized hierarchical scheduler windows.

The composition owns the runner lifecycle but never feeds workload output back
into decisions, stop selectors, checkpoints, or authority. A workload failure
changes only the process-local analytics report.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final, Literal

from analysis.hierarchical_scheduler import (
    SchedulerAnalyticsSummary,
    SchedulerAnalyticsWindow,
    build_scheduler_window_summary,
)
from simulation.hierarchical_scheduler import (
    MAX_SCHEDULER_DECISION_BYTES,
    SchedulerTickDecision,
    encode_scheduler_tick_decision,
)
from simulation.runner import (
    RunnerConstructionError,
    RunnerConstructionErrorCode,
    SimulationRunner,
)
from simulation.runner_models import (
    RunnerAttemptStatus,
    RunnerStopReasonCode,
    SimulationRunnerResult,
    is_failure_stop_reason,
)
from simulation.runner_serialization import scheduler_schedule_fingerprint

__all__ = [
    "HIERARCHICAL_SCHEDULER_ANALYTICS_REPORT_VERSION",
    "MAX_ANALYTICS_INPUT_BYTES",
    "MAX_ANALYTICS_REPORT_ROWS",
    "HierarchicalSchedulerAnalyticsReport",
    "HierarchicalSchedulerAnalyticsResult",
    "SchedulerAnalyticsReportRow",
    "run_with_hierarchical_scheduler_analytics",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.hierarchical_scheduler_capture"
)

HIERARCHICAL_SCHEDULER_ANALYTICS_REPORT_VERSION: Final[str] = (
    "hierarchical-scheduler-analytics-report-v1"
)
MAX_ANALYTICS_INPUT_BYTES: Final[int] = 8 * 1024 * 1024
MAX_ANALYTICS_REPORT_ROWS: Final[int] = 1024

SchedulerAnalyticsStatus = Literal[
    "computed",
    "unavailable",
    "input_limit",
    "workload_failed",
]


@dataclass(frozen=True, slots=True)
class SchedulerAnalyticsReportRow:
    """One due-window dispatch outcome, separate from decision accuracy."""

    boundary_tick: int
    start_tick: int
    end_tick_exclusive: int
    status: SchedulerAnalyticsStatus
    reason_code: str | None
    summary: SchedulerAnalyticsSummary | None

    def __post_init__(self) -> None:
        if type(self.boundary_tick) is not int or self.boundary_tick < 0:
            raise ValueError("report boundary_tick must be a non-negative int")
        if type(self.start_tick) is not int or self.start_tick < 0:
            raise ValueError("report start_tick must be a non-negative int")
        if (
            type(self.end_tick_exclusive) is not int
            or self.end_tick_exclusive != self.boundary_tick
        ):
            raise ValueError("report end_tick_exclusive must equal boundary_tick")
        if self.status not in {
            "computed",
            "unavailable",
            "input_limit",
            "workload_failed",
        }:
            raise ValueError("unsupported report status")
        if self.status == "computed":
            if type(self.summary) is not SchedulerAnalyticsSummary:
                raise ValueError("computed rows require a summary")
            if (
                self.summary.start_tick != self.start_tick
                or self.summary.end_tick_exclusive != self.end_tick_exclusive
            ):
                raise ValueError("workload summary range must match the due window")
        elif self.summary is not None:
            raise ValueError("non-computed rows must not carry a summary")

    def to_document(self) -> dict[str, object]:
        return {
            "boundary_tick": self.boundary_tick,
            "start_tick": self.start_tick,
            "end_tick_exclusive": self.end_tick_exclusive,
            "status": self.status,
            "reason_code": self.reason_code,
            "summary": None if self.summary is None else self.summary.to_document(),
        }


@dataclass(frozen=True, slots=True)
class HierarchicalSchedulerAnalyticsReport:
    """Bounded process-local report; never serialized into a scientific result."""

    run_id: str
    schedule_sha256: str
    analytics_interval_ticks: int
    rows: tuple[SchedulerAnalyticsReportRow, ...]
    evicted_rows: int
    schema_version: str = HIERARCHICAL_SCHEDULER_ANALYTICS_REPORT_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != HIERARCHICAL_SCHEDULER_ANALYTICS_REPORT_VERSION:
            raise ValueError("unsupported analytics report schema")
        if type(self.run_id) is not str or not self.run_id:
            raise ValueError("report run_id must be a non-empty str")
        if type(self.schedule_sha256) is not str:
            raise TypeError("report schedule_sha256 must be str")
        if (
            type(self.analytics_interval_ticks) is not int
            or self.analytics_interval_ticks < 1
        ):
            raise ValueError("report analytics interval must be positive")
        if type(self.rows) is not tuple:
            raise TypeError("report rows must be a tuple")
        if len(self.rows) > MAX_ANALYTICS_REPORT_ROWS:
            raise ValueError("report rows exceed the retained cap")
        if any(type(row) is not SchedulerAnalyticsReportRow for row in self.rows):
            raise TypeError("report rows must be SchedulerAnalyticsReportRow")
        if type(self.evicted_rows) is not int or self.evicted_rows < 0:
            raise ValueError("report evicted_rows must be non-negative")

    def to_document(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "run_id": self.run_id,
            "schedule_sha256": self.schedule_sha256,
            "analytics_interval_ticks": self.analytics_interval_ticks,
            "rows": [row.to_document() for row in self.rows],
            "evicted_rows": self.evicted_rows,
        }


@dataclass(frozen=True, slots=True)
class HierarchicalSchedulerAnalyticsResult:
    """Native run result plus optional detached coarse analytics."""

    result: SimulationRunnerResult
    report: HierarchicalSchedulerAnalyticsReport


class _WindowBuffer:
    __slots__ = ("_bytes", "_decisions", "_invalid", "_seen")

    def __init__(self) -> None:
        self._decisions: list[SchedulerTickDecision] = []
        self._seen: dict[int, bytes] = {}
        self._bytes = 0
        self._invalid: str | None = None

    @property
    def bytes(self) -> int:
        return self._bytes

    @property
    def invalid(self) -> str | None:
        return self._invalid

    def mark_invalid(self, code: str) -> None:
        self._invalid = code

    def add(self, decision: SchedulerTickDecision) -> None:
        encoded = encode_scheduler_tick_decision(decision)
        if len(encoded) > MAX_SCHEDULER_DECISION_BYTES:
            self._invalid = "decision_too_large"
            return
        if self._bytes + len(encoded) > MAX_ANALYTICS_INPUT_BYTES:
            self._invalid = "input_limit"
            return
        previous = self._seen.get(decision.tick)
        if previous is not None:
            if previous != encoded:
                self._invalid = "conflicting_duplicate"
            return
        self._seen[decision.tick] = encoded
        self._decisions.append(decision)
        self._bytes += len(encoded)

    def take(self) -> tuple[tuple[SchedulerTickDecision, ...], str | None]:
        decisions = tuple(sorted(self._decisions, key=lambda item: item.tick))
        invalid = self._invalid
        over_budget = self._bytes > MAX_ANALYTICS_INPUT_BYTES
        self._decisions.clear()
        self._seen.clear()
        self._bytes = 0
        self._invalid = None
        if over_budget:
            return decisions, "input_limit"
        return decisions, invalid


def _finalized_evidence(receipt: object) -> SchedulerTickDecision | None:
    if getattr(receipt, "status", None) is not RunnerAttemptStatus.FINALIZED:
        return None
    decision = getattr(receipt, "scheduler_decision", None)
    if type(decision) is not SchedulerTickDecision:
        return None
    if decision.tick != getattr(receipt, "tick", None):
        raise ValueError("scheduler_decision_receipt_mismatch")
    return decision


def _append_row(
    rows: list[SchedulerAnalyticsReportRow],
    row: SchedulerAnalyticsReportRow,
) -> int:
    rows.append(row)
    evicted = 0
    while len(rows) > MAX_ANALYTICS_REPORT_ROWS:
        rows.pop(0)
        evicted += 1
    return evicted


def _due_row(
    decision: SchedulerTickDecision,
    *,
    interval: int,
    decisions: tuple[SchedulerTickDecision, ...],
    invalid: str | None,
    expected_schedule_sha256: str,
    workload: Callable[[SchedulerAnalyticsWindow], SchedulerAnalyticsSummary],
) -> tuple[SchedulerAnalyticsReportRow, bool]:
    boundary = decision.tick + 1
    start = boundary - interval
    if invalid == "input_limit":
        return (
            SchedulerAnalyticsReportRow(
                boundary_tick=boundary,
                start_tick=start,
                end_tick_exclusive=boundary,
                status="input_limit",
                reason_code="analytics_input_bytes_exceeded",
                summary=None,
            ),
            False,
        )
    if invalid is not None:
        return (
            SchedulerAnalyticsReportRow(
                boundary_tick=boundary,
                start_tick=start,
                end_tick_exclusive=boundary,
                status="unavailable",
                reason_code=invalid,
                summary=None,
            ),
            False,
        )
    if len(decisions) != interval or decisions[0].tick != start:
        return (
            SchedulerAnalyticsReportRow(
                boundary_tick=boundary,
                start_tick=start,
                end_tick_exclusive=boundary,
                status="unavailable",
                reason_code="incomplete_window",
                summary=None,
            ),
            False,
        )
    if any(
        item.schedule_sha256 != expected_schedule_sha256
        for item in decisions
    ):
        return (
            SchedulerAnalyticsReportRow(
                boundary_tick=boundary,
                start_tick=start,
                end_tick_exclusive=boundary,
                status="unavailable",
                reason_code="schedule_mismatch",
                summary=None,
            ),
            False,
        )
    window = SchedulerAnalyticsWindow(
        start_tick=start,
        end_tick_exclusive=boundary,
        schedule_sha256=expected_schedule_sha256,
        decisions=decisions,
    )
    try:
        summary = workload(window)
    except asyncio.CancelledError:
        raise
    except Exception:
        _LOG.warning(
            "hierarchical_scheduler_workload_failed boundary_tick=%s "
            "reason_code=workload_failed",
            boundary,
        )
        return (
            SchedulerAnalyticsReportRow(
                boundary_tick=boundary,
                start_tick=start,
                end_tick_exclusive=boundary,
                status="workload_failed",
                reason_code="workload_failed",
                summary=None,
            ),
            True,
        )
    if type(summary) is not SchedulerAnalyticsSummary or (
        summary.start_tick != start
        or summary.end_tick_exclusive != boundary
        or summary.schedule_sha256 != expected_schedule_sha256
    ):
        _LOG.warning(
            "hierarchical_scheduler_workload_invalid boundary_tick=%s "
            "reason_code=workload_failed",
            boundary,
        )
        return (
            SchedulerAnalyticsReportRow(
                boundary_tick=boundary,
                start_tick=start,
                end_tick_exclusive=boundary,
                status="workload_failed",
                reason_code="workload_result_invalid",
                summary=None,
            ),
            True,
        )
    return (
        SchedulerAnalyticsReportRow(
            boundary_tick=boundary,
            start_tick=start,
            end_tick_exclusive=boundary,
            status="computed",
            reason_code=None,
            summary=summary,
        ),
        True,
    )


async def run_with_hierarchical_scheduler_analytics(
    runner: SimulationRunner,
    *,
    workload: Callable[
        [SchedulerAnalyticsWindow], SchedulerAnalyticsSummary
    ] = build_scheduler_window_summary,
) -> HierarchicalSchedulerAnalyticsResult:
    """Run one fresh v67 runner and dispatch detached due-window analytics."""

    if type(runner) is not SimulationRunner:
        raise TypeError("runner must be SimulationRunner")
    config = runner.config
    spec = config.hierarchical_scheduler
    if spec is None:
        raise ValueError("scheduler_required")
    if runner.ticks_committed > 0 or getattr(runner, "_started", False):
        raise ValueError("runner_already_started")

    await runner.initialize_finalized_boundary()
    schedule_sha256 = scheduler_schedule_fingerprint(config)
    intervals = spec.analytics_interval_ticks
    buffer = _WindowBuffer()
    rows: list[SchedulerAnalyticsReportRow] = []
    evicted = 0
    seen: dict[int, bytes] = {}
    result: SimulationRunnerResult | None = None
    stop_reason: RunnerStopReasonCode | None = None
    final_receipt: object | None = None

    def _dispatch(receipt: object) -> None:
        nonlocal evicted
        decision = _finalized_evidence(receipt)
        if decision is None:
            return
        encoded = encode_scheduler_tick_decision(decision)
        previous = seen.get(decision.tick)
        if previous is not None:
            if previous != encoded:
                buffer.mark_invalid("conflicting_duplicate")
            return
        seen[decision.tick] = encoded
        buffer.add(decision)
        if not decision.analytics_due:
            return
        decisions, invalid = buffer.take()
        row, _ran = _due_row(
            decision,
            interval=intervals,
            decisions=decisions,
            invalid=invalid,
            expected_schedule_sha256=schedule_sha256,
            workload=workload,
        )
        evicted += _append_row(rows, row)
        _LOG.debug(
            "hierarchical_scheduler_due_window run_id=%s boundary_tick=%s "
            "status=%s decisions=%s",
            runner.run_id.value,
            decision.tick + 1,
            row.status,
            len(decisions),
        )

    while stop_reason is None:
        receipt = await runner.run_tick()
        if getattr(receipt, "status", None) is RunnerAttemptStatus.ABORTED:
            reported = getattr(receipt, "stop_reason", None)
            if reported is RunnerStopReasonCode.FINALIZATION_RECOVERY_REQUIRED:
                raise RunnerConstructionError(
                    RunnerConstructionErrorCode.FINALIZATION_RECOVERY_REQUIRED,
                    stage="hierarchical_scheduler_analytics",
                )
            stop_reason = (
                reported
                if type(reported) is RunnerStopReasonCode
                else RunnerStopReasonCode.AUTHORITY_FAILURE
            )
            break
        stop_reason = getattr(receipt, "stop_reason", None)
        if (
            stop_reason is None
            and runner.ticks_committed >= config.stop_policy.max_ticks
        ):
            stop_reason = RunnerStopReasonCode.MAX_TICKS
        if stop_reason is None:
            _dispatch(receipt)
        else:
            final_receipt = receipt

    if stop_reason is RunnerStopReasonCode.FINALIZATION_RECOVERY_REQUIRED:
        raise RunnerConstructionError(
            RunnerConstructionErrorCode.FINALIZATION_RECOVERY_REQUIRED,
            stage="hierarchical_scheduler_analytics",
        )
    result = await runner.finish_run(stop_reason)
    if (
        final_receipt is not None
        and not is_failure_stop_reason(stop_reason)
        and stop_reason is not RunnerStopReasonCode.CANCELLED
    ):
        _dispatch(final_receipt)

    report = HierarchicalSchedulerAnalyticsReport(
        run_id=result.run_id.value,
        schedule_sha256=schedule_sha256,
        analytics_interval_ticks=intervals,
        rows=tuple(rows),
        evicted_rows=evicted,
    )
    _LOG.debug(
        "hierarchical_scheduler_analytics_complete run_id=%s stop_reason=%s "
        "rows=%s evicted=%s",
        result.run_id.value,
        result.stop_reason.value,
        len(report.rows),
        report.evicted_rows,
    )
    return HierarchicalSchedulerAnalyticsResult(result=result, report=report)
