# mypy: ignore-errors
"""Trusted comparison publication rejects a tampered boundary anchor."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from experiments.observer_comparison_capture import (
    ComparisonCaptureEvidence,
    ComparisonCaptureResult,
)
from research_runner.observer_comparison_composition import (
    publish_observer_comparison_capture,
)
from simulation.clock import Tick
from simulation.models import RunId
from simulation.observer_comparison_evidence import ComparisonBoundaryFrame
from simulation.persistence import ReplayStatus
from simulation.resilience_evidence import OwnerLaneState
from simulation.runner_models import RunnerStopReasonCode, SimulationRunnerResult


class _Publisher:
    def __init__(self) -> None:
        self.published = 0

    def publish(self, snapshot: object) -> None:
        self.published += 1


class _Replay:
    def __init__(self) -> None:
        self.head_calls = 0
        self.replay_calls = 0

    async def head(self, run_id: RunId) -> object:
        del run_id
        self.head_calls += 1
        return SimpleNamespace(next_tick=Tick(0), last_commit_hash=None)

    async def replay(self, request: object) -> object:
        del request
        self.replay_calls += 1
        return SimpleNamespace(
            result=SimpleNamespace(
                status=ReplayStatus.OK,
                target_tick=Tick(0),
            ),
            engine=SimpleNamespace(revision=SimpleNamespace(value=99)),
            predecessor_commit_hash=None,
        )

    async def read_verified_event_prefix(
        self, run_id: RunId, *, head: object, max_events: int
    ):
        del run_id, head, max_events
        return ()


@pytest.mark.asyncio
async def test_terminal_proof_does_not_hide_tampered_boundary_anchor() -> None:
    result = SimulationRunnerResult(
        run_id=RunId("run-comparison-proof"),
        ticks_committed=0,
        stop_reason=RunnerStopReasonCode.MAX_TICKS,
        attempt_receipts=(),
        objective_state_hash=None,
    )
    frame = ComparisonBoundaryFrame(
        boundary_tick=0,
        revision=0,
        body_projection_hash=None,
        history_length=0,
        ecology_channel=OwnerLaneState.OFF,
        bodies=(),
        stocks=(),
        owner=None,
    )
    evidence = ComparisonCaptureEvidence(
        run_id="run-comparison-proof",
        head_boundary=0,
        predecessor_commit_hash=None,
        frames=(frame,),
        batches=(),
        seal_reason=None,
    )
    captured = ComparisonCaptureResult(
        result=result,
        status="captured",
        evidence=evidence,
    )
    publisher = _Publisher()
    replay = _Replay()
    outcome = await publish_observer_comparison_capture(
        captured, replay, publisher
    )
    assert outcome == {
        "status": "unavailable",
        "reason": "observer_comparison_sample_proof",
    }
    assert replay.head_calls == 1
    assert replay.replay_calls == 1
    assert publisher.published == 0
