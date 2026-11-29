"""Detached coarse-window analytics tests (V4-52)."""

from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest

import experiments.hierarchical_scheduler_capture as capture
from agents.cognition.deliberation import CommandPlanner
from agents.cognition.models import ActionPlan, CognitiveLoopInput
from agents.models import AgentId
from analysis.hierarchical_scheduler import (
    SchedulerAnalyticsSummary,
    SchedulerAnalyticsWindow,
    build_scheduler_window_summary,
)
from experiments.hierarchical_scheduler_capture import (
    HierarchicalSchedulerAnalyticsReport,
    SchedulerAnalyticsReportRow,
    run_with_hierarchical_scheduler_analytics,
)
from simulation.hierarchical_scheduler import (
    HierarchicalSchedulerSpec,
    SchedulerDispatchClass,
    SchedulerOwnerDecision,
    SchedulerReason,
    SchedulerTickDecision,
)
from simulation.runner import (
    RunnerConstructionError,
    RunnerConstructionErrorCode,
    SimulationRunner,
)
from simulation.runner_models import (
    RunnerAttemptReceipt,
    RunnerAttemptStatus,
    RunnerStopReasonCode,
)
from tests.unit.test_hierarchical_scheduler_runner import v67_config
from world.actions import Wait


@pytest.fixture
def waiter(monkeypatch: pytest.MonkeyPatch) -> None:
    async def wait(
        _self: CommandPlanner,
        data: CognitiveLoopInput,
        *args: object,
        **kwargs: object,
    ) -> ActionPlan:
        return ActionPlan(data.agent_id, Wait(), 1.0)

    monkeypatch.setattr(CommandPlanner, "plan", wait)


def _decision(
    tick: int,
    *,
    digest: str = "a" * 64,
    invoked: bool = True,
    reflection: bool = False,
) -> SchedulerTickDecision:
    if invoked:
        row = SchedulerOwnerDecision(
            owner_id=AgentId("agent-1"),
            reasons=(
                SchedulerReason.ROUTINE_DUE
                if tick % 2 == 1
                else SchedulerReason.FIRST_OBSERVATION,
            ),
            dispatch=SchedulerDispatchClass.ORDINARY,
            reflection_allowed=reflection,
        )
    else:
        row = SchedulerOwnerDecision(
            owner_id=AgentId("agent-1"),
            reasons=(),
            dispatch=SchedulerDispatchClass.IDLE,
            reflection_allowed=False,
        )
    return SchedulerTickDecision(
        tick=tick,
        schedule_sha256=digest,
        analytics_due=False,
        owners=(row,),
    )


def test_window_summary_counts_dispatch_reason_and_quiet_ticks() -> None:
    decisions = (
        _decision(0),
        _decision(1, reflection=True),
        _decision(2, invoked=False),
        _decision(3),
    )
    window = SchedulerAnalyticsWindow(
        start_tick=0,
        end_tick_exclusive=4,
        schedule_sha256="a" * 64,
        decisions=decisions,
    )
    summary = build_scheduler_window_summary(window)
    assert summary.dispatch_counts == (
        ("idle", 1),
        ("ordinary", 3),
    )
    assert dict(summary.reason_counts) == {
        "first_observation": 1,
        "routine_due": 2,
    }
    assert summary.distinct_owners == 1
    assert summary.quiet_ticks == 1
    assert summary.reflection_allowed_rows == 1
    assert summary.to_document()["schema_version"] == (
        "hierarchical-scheduler-analytics-summary-v1"
    )


def test_window_rejects_gaps_and_mixed_schedules() -> None:
    with pytest.raises(ValueError, match="exact range"):
        SchedulerAnalyticsWindow(
            start_tick=0,
            end_tick_exclusive=3,
            schedule_sha256="a" * 64,
            decisions=(_decision(0), _decision(1)),
        )
    with pytest.raises(ValueError, match="contiguous"):
        SchedulerAnalyticsWindow(
            start_tick=0,
            end_tick_exclusive=2,
            schedule_sha256="a" * 64,
            decisions=(_decision(0), _decision(2)),
        )
    with pytest.raises(ValueError, match="share one schedule"):
        SchedulerAnalyticsWindow(
            start_tick=0,
            end_tick_exclusive=2,
            schedule_sha256="a" * 64,
            decisions=(_decision(0), _decision(1, digest="b" * 64)),
        )


@pytest.mark.asyncio
async def test_due_windows_match_an_uncomposed_twin(waiter: None) -> None:
    config = v67_config(
        owners=2,
        ticks=16,
        idle=64,
        spec=HierarchicalSchedulerSpec(2, 4, 8),
    )
    async with (
        await SimulationRunner.from_config(config) as composed,
        await SimulationRunner.from_config(config) as twin,
    ):
        captured = await run_with_hierarchical_scheduler_analytics(composed)
        expected = await twin.run()

    assert captured.result.objective_state_hash == expected.objective_state_hash
    assert captured.result.ticks_committed == expected.ticks_committed == 16
    assert type(captured.report) is HierarchicalSchedulerAnalyticsReport
    assert [row.boundary_tick for row in captured.report.rows] == [8, 16]
    assert all(row.status == "computed" for row in captured.report.rows)
    assert captured.report.rows[0].summary is not None
    assert captured.report.rows[0].summary.start_tick == 0
    assert captured.report.rows[1].summary is not None
    assert captured.report.rows[1].summary.end_tick_exclusive == 16
    assert captured.report.evicted_rows == 0
    assert [
        receipt.scheduler_decision for receipt in captured.result.attempt_receipts
    ] == [
        receipt.scheduler_decision for receipt in expected.attempt_receipts
    ]


@pytest.mark.asyncio
async def test_interval_16_due_max_tick_boundary_runs_after_finish(
    waiter: None,
) -> None:
    config = v67_config(
        owners=1,
        ticks=16,
        idle=64,
        spec=HierarchicalSchedulerSpec(4, 8, 16),
    )
    async with await SimulationRunner.from_config(config) as runner:
        captured = await run_with_hierarchical_scheduler_analytics(runner)
    assert captured.result.stop_reason is RunnerStopReasonCode.MAX_TICKS
    assert [row.boundary_tick for row in captured.report.rows] == [16]
    assert captured.report.rows[0].status == "computed"
    assert captured.report.rows[0].summary is not None
    assert captured.report.rows[0].summary.start_tick == 0
    assert captured.report.rows[0].summary.end_tick_exclusive == 16


@pytest.mark.asyncio
async def test_workload_failure_and_invalid_output_do_not_block_later_windows(
    waiter: None,
) -> None:
    config = v67_config(
        owners=1,
        ticks=16,
        idle=64,
        spec=HierarchicalSchedulerSpec(2, 4, 8),
    )
    calls = 0

    def workload(
        window: SchedulerAnalyticsWindow,
    ) -> SchedulerAnalyticsSummary:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("boom")
        if calls == 2:
            return SchedulerAnalyticsSummary(
                start_tick=99,
                end_tick_exclusive=100,
                schedule_sha256=window.schedule_sha256,
                dispatch_counts=(),
                reason_counts=(),
                distinct_owners=0,
                quiet_ticks=0,
                reflection_allowed_rows=0,
            )
        return build_scheduler_window_summary(window)

    async with await SimulationRunner.from_config(config) as runner:
        captured = await run_with_hierarchical_scheduler_analytics(
            runner, workload=workload
        )
    assert [row.status for row in captured.report.rows] == [
        "workload_failed",
        "workload_failed",
    ]
    assert all(row.reason_code is not None for row in captured.report.rows)


@pytest.mark.asyncio
async def test_legacy_runner_rejects_the_optional_wrapper(waiter: None) -> None:
    config = v67_config(owners=1, ticks=4)
    legacy = replace(
        config,
        event_driven_cognition=None,
        hierarchical_scheduler=None,
        routine_policy=None,
    )
    async with await SimulationRunner.from_config(legacy) as runner:
        with pytest.raises(ValueError, match="scheduler_required"):
            await run_with_hierarchical_scheduler_analytics(runner)
        result = await runner.run()
    assert result.ticks_committed == 4


@pytest.mark.asyncio
async def test_open_recovery_attempt_is_rejected_before_finish_or_workload(
    waiter: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = v67_config(owners=1, ticks=4)
    async with await SimulationRunner.from_config(config) as runner:
        async def open_attempt(_self: SimulationRunner) -> RunnerAttemptReceipt:
            return RunnerAttemptReceipt(
                tick=0,
                status=RunnerAttemptStatus.ABORTED,
                submission_count=0,
                finalized_count=0,
                stop_reason=RunnerStopReasonCode.FINALIZATION_RECOVERY_REQUIRED,
            )

        monkeypatch.setattr(SimulationRunner, "run_tick", open_attempt)
        with pytest.raises(RunnerConstructionError) as exc:
            await run_with_hierarchical_scheduler_analytics(runner)
        assert (
            exc.value.code
            is RunnerConstructionErrorCode.FINALIZATION_RECOVERY_REQUIRED
        )
        assert runner.ticks_committed == 0


@pytest.mark.asyncio
async def test_cancellation_propagates_and_never_calls_finish(
    waiter: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = v67_config(owners=1, ticks=4)
    async with await SimulationRunner.from_config(config) as runner:
        async def cancelled(_self: SimulationRunner) -> RunnerAttemptReceipt:
            raise asyncio.CancelledError

        finished = False
        original_finish = SimulationRunner.finish_run

        async def finish(
            self: SimulationRunner, stop_reason: RunnerStopReasonCode
        ) -> object:
            nonlocal finished
            finished = True
            return await original_finish(self, stop_reason)

        monkeypatch.setattr(SimulationRunner, "run_tick", cancelled)
        monkeypatch.setattr(SimulationRunner, "finish_run", finish)
        with pytest.raises(asyncio.CancelledError):
            await run_with_hierarchical_scheduler_analytics(runner)
        assert finished is False


@pytest.mark.asyncio
async def test_composition_evicts_old_due_rows(
    waiter: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(capture, "MAX_ANALYTICS_REPORT_ROWS", 2)
    config = v67_config(
        owners=1,
        ticks=12,
        idle=64,
        spec=HierarchicalSchedulerSpec(1, 2, 3),
    )
    async with await SimulationRunner.from_config(config) as runner:
        captured = await run_with_hierarchical_scheduler_analytics(runner)
    assert [row.boundary_tick for row in captured.report.rows] == [9, 12]
    assert captured.report.evicted_rows == 2


@pytest.mark.asyncio
async def test_composition_reports_input_limit_without_running_workload(
    waiter: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(capture, "MAX_ANALYTICS_INPUT_BYTES", 1)
    config = v67_config(
        owners=1,
        ticks=3,
        idle=64,
        spec=HierarchicalSchedulerSpec(1, 2, 3),
    )
    calls = 0

    def workload(window: SchedulerAnalyticsWindow) -> SchedulerAnalyticsSummary:
        nonlocal calls
        calls += 1
        return build_scheduler_window_summary(window)

    async with await SimulationRunner.from_config(config) as runner:
        captured = await run_with_hierarchical_scheduler_analytics(
            runner, workload=workload
        )
    assert calls == 0
    assert [row.status for row in captured.report.rows] == ["input_limit"]
    assert captured.report.rows[0].reason_code == "analytics_input_bytes_exceeded"


def test_report_rejects_altered_workload_range() -> None:
    with pytest.raises(ValueError, match="range must match"):
        SchedulerAnalyticsReportRow(
            boundary_tick=8,
            start_tick=0,
            end_tick_exclusive=8,
            status="computed",
            reason_code=None,
            summary=SchedulerAnalyticsSummary(
                start_tick=0,
                end_tick_exclusive=7,
                schedule_sha256="a" * 64,
                dispatch_counts=(),
                reason_counts=(),
                distinct_owners=0,
                quiet_ticks=0,
                reflection_allowed_rows=0,
            ),
        )


def test_report_caps_retained_rows() -> None:
    rows = tuple(
        SchedulerAnalyticsReportRow(
            boundary_tick=index + 1,
            start_tick=index,
            end_tick_exclusive=index + 1,
            status="unavailable",
            reason_code="incomplete_window",
            summary=None,
        )
        for index in range(1024)
    )
    report = HierarchicalSchedulerAnalyticsReport(
        run_id="run-1",
        schedule_sha256="a" * 64,
        analytics_interval_ticks=1,
        rows=rows,
        evicted_rows=0,
    )
    assert len(report.rows) == 1024
