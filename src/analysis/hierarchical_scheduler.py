"""Detached coarse-window rollup for hierarchical scheduler decisions.

This package consumes frozen decision exports only. It never imports a runner,
journal, repository, or mutable world object, and its output cannot feed
cognition, admission, stop selectors, or another decision.
"""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass
from typing import Final

from simulation.hierarchical_scheduler import (
    SchedulerDispatchClass,
    SchedulerTickDecision,
)

__all__ = [
    "SCHEDULER_ANALYTICS_SUMMARY_VERSION",
    "SchedulerAnalyticsSummary",
    "SchedulerAnalyticsWindow",
    "build_scheduler_window_summary",
]

_LOG: Final[logging.Logger] = logging.getLogger("analysis.hierarchical_scheduler")

SCHEDULER_ANALYTICS_SUMMARY_VERSION: Final[str] = (
    "hierarchical-scheduler-analytics-summary-v1"
)


@dataclass(frozen=True, slots=True)
class SchedulerAnalyticsWindow:
    """One immutable, contiguous finalized decision window."""

    start_tick: int
    end_tick_exclusive: int
    schedule_sha256: str
    decisions: tuple[SchedulerTickDecision, ...]

    def __post_init__(self) -> None:
        if type(self.start_tick) is not int or self.start_tick < 0:
            raise ValueError("window start_tick must be a non-negative int")
        if (
            type(self.end_tick_exclusive) is not int
            or self.end_tick_exclusive <= self.start_tick
        ):
            raise ValueError("window end_tick_exclusive must exceed start_tick")
        if type(self.schedule_sha256) is not str:
            raise TypeError("window schedule_sha256 must be str")
        if type(self.decisions) is not tuple:
            raise TypeError("window decisions must be a tuple")
        expected = self.end_tick_exclusive - self.start_tick
        if len(self.decisions) != expected:
            raise ValueError("window decisions must cover the exact range")
        for offset, decision in enumerate(self.decisions):
            if type(decision) is not SchedulerTickDecision:
                raise TypeError("window decisions must be SchedulerTickDecision")
            if decision.tick != self.start_tick + offset:
                raise ValueError("window decisions must be contiguous")
            if decision.schedule_sha256 != self.schedule_sha256:
                raise ValueError("window decisions must share one schedule digest")
        _LOG.debug(
            "scheduler_analytics_window_built start_tick=%s end_tick_exclusive=%s "
            "decisions=%s",
            self.start_tick,
            self.end_tick_exclusive,
            len(self.decisions),
        )


@dataclass(frozen=True, slots=True)
class SchedulerAnalyticsSummary:
    """Bounded, canonically ordered summary of one due window."""

    start_tick: int
    end_tick_exclusive: int
    schedule_sha256: str
    dispatch_counts: tuple[tuple[str, int], ...]
    reason_counts: tuple[tuple[str, int], ...]
    distinct_owners: int
    quiet_ticks: int
    reflection_allowed_rows: int
    schema_version: str = SCHEDULER_ANALYTICS_SUMMARY_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != SCHEDULER_ANALYTICS_SUMMARY_VERSION:
            raise ValueError("unsupported scheduler analytics summary schema")
        if type(self.start_tick) is not int or self.start_tick < 0:
            raise ValueError("summary start_tick must be a non-negative int")
        if (
            type(self.end_tick_exclusive) is not int
            or self.end_tick_exclusive <= self.start_tick
        ):
            raise ValueError("summary end_tick_exclusive must exceed start_tick")
        if type(self.schedule_sha256) is not str:
            raise TypeError("summary schedule_sha256 must be str")
        for name, counts in (
            ("dispatch_counts", self.dispatch_counts),
            ("reason_counts", self.reason_counts),
        ):
            if type(counts) is not tuple:
                raise TypeError(f"summary {name} must be a tuple")
            if counts != tuple(sorted(counts)):
                raise ValueError(f"summary {name} must be canonically ordered")
            if any(
                type(row) is not tuple
                or len(row) != 2
                or type(row[0]) is not str
                or type(row[1]) is not int
                or row[1] < 0
                for row in counts
            ):
                raise TypeError(f"summary {name} rows are invalid")
        for name, value in (
            ("distinct_owners", self.distinct_owners),
            ("quiet_ticks", self.quiet_ticks),
            ("reflection_allowed_rows", self.reflection_allowed_rows),
        ):
            if type(value) is not int or value < 0:
                raise ValueError(f"summary {name} must be a non-negative int")

    def to_document(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "start_tick": self.start_tick,
            "end_tick_exclusive": self.end_tick_exclusive,
            "schedule_sha256": self.schedule_sha256,
            "dispatch_counts": dict(self.dispatch_counts),
            "reason_counts": dict(self.reason_counts),
            "distinct_owners": self.distinct_owners,
            "quiet_ticks": self.quiet_ticks,
            "reflection_allowed_rows": self.reflection_allowed_rows,
        }


def build_scheduler_window_summary(
    window: SchedulerAnalyticsWindow,
) -> SchedulerAnalyticsSummary:
    """Count closed dispatch/reason facts without re-evaluating any trigger."""

    if type(window) is not SchedulerAnalyticsWindow:
        raise TypeError(
            "build_scheduler_window_summary requires SchedulerAnalyticsWindow"
        )
    dispatch_counts: Counter[str] = Counter()
    reason_counts: Counter[str] = Counter()
    owners: set[str] = set()
    quiet_ticks = 0
    reflection_allowed_rows = 0
    for decision in window.decisions:
        invoked = False
        for row in decision.owners:
            owners.add(row.owner_id.value)
            dispatch_counts[row.dispatch.value] += 1
            for reason in row.reasons:
                reason_counts[reason.value] += 1
            if row.reflection_allowed:
                reflection_allowed_rows += 1
            if row.dispatch is not SchedulerDispatchClass.IDLE:
                invoked = True
        if not invoked:
            quiet_ticks += 1
    return SchedulerAnalyticsSummary(
        start_tick=window.start_tick,
        end_tick_exclusive=window.end_tick_exclusive,
        schedule_sha256=window.schedule_sha256,
        dispatch_counts=tuple(sorted(dispatch_counts.items())),
        reason_counts=tuple(sorted(reason_counts.items())),
        distinct_owners=len(owners),
        quiet_ticks=quiet_ticks,
        reflection_allowed_rows=reflection_allowed_rows,
    )
