"""Finalized-assignment evidence mapping and exclusion tests."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from typing import cast

import pytest

from experiments.commons_governance_scenario import SHARED_POOL_STOCK_ID
from experiments.coordinator import ExperimentAssignment
from experiments.reference_scenario import build_reference_scenario
from experiments.statistical_design import EndpointSpec
from experiments.statistical_execution import (
    StatisticalExecutionIntegrityError,
    StatisticalRunOutcome,
    _count_event_endpoint,
    _stock_scalar,
    execute_statistical_assignment,
)
from simulation.commons_governance_evidence import (
    CommonsGovernanceCaptureStatus,
    CommonsLaneStatus,
)
from simulation.models import RunId
from simulation.runner_models import (
    DetachedObjectiveProjection,
    FinalizedTickReceipt,
    RunnerStopPolicy,
    RunnerStopReasonCode,
    SimulationRunnerConfig,
    SimulationRunnerResult,
)
from simulation.runner_serialization import runner_config_fingerprint
from world.events import ExperimentResolved, WorldEvent
from world.identifiers import EntityId


def _config(seed: int = 23) -> SimulationRunnerConfig:
    bundle = build_reference_scenario(
        seed=seed,
        max_ticks=4,
        death_tick=1,
        stochastic_identity="statistical-execution-test",
    )
    return replace(
        bundle.config,
        stop_policy=RunnerStopPolicy(
            max_ticks=2,
            stop_on_all_agents_terminal=False,
            allow_injected_stop=False,
        ),
    )


def _assignment(seed: int = 23) -> ExperimentAssignment:
    return ExperimentAssignment(
        experiment_id="synthetic-execution@1",
        condition_id="control",
        condition_ordinal=0,
        seed=seed,
        seed_ordinal=0,
        replicate_index=0,
        run_id=RunId("stat-test-execution"),
        runner_config=_config(seed),
    )


def _receipt(tick: int, event_count: int) -> FinalizedTickReceipt:
    return FinalizedTickReceipt(
        tick=tick,
        resulting_tick=tick + 1,
        base_revision=tick,
        resulting_revision=tick + 1,
        resolutions=(),
        objective_state_hash="objective-hash",
        event_count=event_count,
    )


def _experiment_event(tick: int, sequence: int) -> SimpleNamespace:
    details = ExperimentResolved(
        operator="vary_process",
        operand_a_id=EntityId("item-a"),
        process_token="harvest",
        outcome_class="failure",
        delta="none",
        discovery_mode="deliberate",
    )
    return SimpleNamespace(
        run_id="stat-test-execution",
        tick=tick,
        sequence=sequence,
        details=details,
    )


def _endpoint(endpoint_id: str = "resolved_trial_count") -> EndpointSpec:
    return EndpointSpec(
        endpoint_id=endpoint_id,
        unit="events" if endpoint_id != "mean_end_stock_over_baseline" else "ratio",
        revision="1",
        effect_size=(
            "native_only"
            if endpoint_id != "mean_end_stock_over_baseline"
            else "paired_dz"
        ),
    )


def _count(
    assignment: ExperimentAssignment,
    receipts: tuple[FinalizedTickReceipt, ...],
    events: tuple[object, ...],
    *,
    horizon: int = 2,
) -> StatisticalRunOutcome:
    return _count_event_endpoint(
        assignment=assignment,
        endpoint=_endpoint(),
        result=cast(
            SimulationRunnerResult,
            SimpleNamespace(
                stop_reason=RunnerStopReasonCode.MAX_TICKS,
                ticks_committed=horizon,
            ),
        ),
        events=cast(tuple[WorldEvent, ...], events),
        receipts=receipts,
        horizon=horizon,
    )


def test_true_zero_and_real_count_are_distinguished() -> None:
    assignment = _assignment()
    zero = _count(assignment, (_receipt(0, 0), _receipt(1, 0)), ())
    assert zero.exclusion_code is None
    assert zero.scalar == 0
    counted = _count(
        assignment,
        (_receipt(0, 2), _receipt(1, 1)),
        (
            _experiment_event(0, 0),
            _experiment_event(0, 1),
            _experiment_event(1, 0),
        ),
    )
    assert counted.exclusion_code is None
    assert counted.scalar == 3


def test_deleted_duplicate_and_out_of_window_events_are_excluded() -> None:
    assignment = _assignment()
    deleted = _count(assignment, (_receipt(0, 1), _receipt(1, 0)), ())
    assert deleted.exclusion_code == "missing_endpoint_evidence"
    duplicate = _count(
        assignment,
        (_receipt(0, 2), _receipt(1, 0)),
        (_experiment_event(0, 0), _experiment_event(0, 0)),
    )
    assert duplicate.exclusion_code == "invalid_endpoint_evidence"
    out_of_window = _count(
        assignment,
        (_receipt(0, 1), _receipt(1, 0)),
        (_experiment_event(2, 0),),
    )
    assert out_of_window.exclusion_code == "invalid_endpoint_evidence"


def test_stock_complete_and_partial_coverage() -> None:
    assignment = _assignment()
    result = cast(
        SimulationRunnerResult,
        SimpleNamespace(
            stop_reason=RunnerStopReasonCode.MAX_TICKS, ticks_committed=2
        ),
    )
    complete = SimpleNamespace(
        status=CommonsGovernanceCaptureStatus.COMPLETE,
        report=SimpleNamespace(
            lanes=(
                SimpleNamespace(
                    lane="objective_sustainability",
                    status=CommonsLaneStatus.COMPLETE,
                    expected=2,
                    usable=2,
                ),
            ),
            sustainability=(
                SimpleNamespace(
                    stock_id=SHARED_POOL_STOCK_ID,
                    covered_stock_ticks=2,
                    mean_end_stock_over_baseline=0.75,
                ),
            ),
        ),
    )
    outcome = _stock_scalar(
        assignment=assignment,
        endpoint=_endpoint("mean_end_stock_over_baseline"),
        result=result,
        capture_result=complete,
        horizon=2,
    )
    assert outcome.scalar == 0.75
    assert outcome.coverage_count == 2

    partial = SimpleNamespace(
        status=CommonsGovernanceCaptureStatus.PARTIAL,
        report=complete.report,
    )
    missing = _stock_scalar(
        assignment=assignment,
        endpoint=_endpoint("mean_end_stock_over_baseline"),
        result=result,
        capture_result=partial,
        horizon=2,
    )
    assert missing.exclusion_code == "missing_endpoint_evidence"
    assert missing.scalar is None

    invalid = SimpleNamespace(
        status=CommonsGovernanceCaptureStatus.COMPLETE,
        report=SimpleNamespace(
            lanes=complete.report.lanes,
            sustainability=(
                SimpleNamespace(
                    stock_id=SHARED_POOL_STOCK_ID,
                    covered_stock_ticks=2,
                    mean_end_stock_over_baseline=float("nan"),
                ),
            ),
        ),
    )
    bad = _stock_scalar(
        assignment=assignment,
        endpoint=_endpoint("mean_end_stock_over_baseline"),
        result=result,
        capture_result=invalid,
        horizon=2,
    )
    assert bad.exclusion_code == "invalid_endpoint_evidence"


class _FakeEngine:
    def __init__(self, metadata: object, events: object) -> None:
        self._metadata = metadata
        self._events = events

    def export_events(self) -> SimpleNamespace:
        return SimpleNamespace(metadata=self._metadata, events=self._events)


class _FakeRunner:
    def __init__(
        self,
        assignment: ExperimentAssignment,
        result: object,
        events: object,
    ) -> None:
        self._assignment = assignment
        self._result = result
        self._metadata = SimpleNamespace(
            run_id=assignment.run_id,
            seed=assignment.seed,
            stochastic_identity=assignment.runner_config.stochastic_identity,
            derivation_version=assignment.runner_config.derivation_version,
        )
        self.engine = _FakeEngine(self._metadata, events)

    @classmethod
    async def from_config(
        cls, config: SimulationRunnerConfig, run_id: RunId
    ) -> _FakeRunner:
        raise AssertionError("fake runner is configured per test")

    async def __aenter__(self) -> _FakeRunner:
        return self

    async def __aexit__(
        self, exc_type: object, exc: object, tb: object
    ) -> bool:
        return False

    def final_objective_projection(self) -> DetachedObjectiveProjection:
        return DetachedObjectiveProjection(tick=0, revision=0, bodies=())

    async def run(self) -> object:
        return self._result


@pytest.mark.asyncio
async def test_public_executor_true_zero_and_identity_checks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import experiments.statistical_execution as module

    assignment = _assignment()
    result = SimpleNamespace(
        run_id=assignment.run_id,
        stop_reason=RunnerStopReasonCode.MAX_TICKS,
        ticks_committed=2,
        finalized_tick_receipts=(_receipt(0, 0), _receipt(1, 0)),
    )
    fake = _FakeRunner(assignment, result, ())

    async def from_config(
        config: SimulationRunnerConfig, run_id: RunId
    ) -> _FakeRunner:
        return fake

    monkeypatch.setattr(_FakeRunner, "from_config", from_config)
    monkeypatch.setattr(module, "SimulationRunner", _FakeRunner)
    outcome = await execute_statistical_assignment(
        assignment,
        _endpoint(),
        runner_config_fingerprint(assignment.runner_config),
    )
    assert outcome.exclusion_code is None
    assert outcome.scalar == 0
    assert outcome.initial_projection_hash is not None

    with pytest.raises(StatisticalExecutionIntegrityError):
        await execute_statistical_assignment(
            assignment, _endpoint(), "0" * 64
        )

    result.run_id = RunId("stat-other")
    with pytest.raises(StatisticalExecutionIntegrityError):
        await execute_statistical_assignment(
            assignment,
            _endpoint(),
            runner_config_fingerprint(assignment.runner_config),
        )


@pytest.mark.asyncio
async def test_public_executor_incomplete_and_failed_stops(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import experiments.statistical_execution as module

    assignment = _assignment()
    result = SimpleNamespace(
        run_id=assignment.run_id,
        stop_reason=RunnerStopReasonCode.ALL_AGENTS_TERMINAL,
        ticks_committed=1,
        finalized_tick_receipts=(_receipt(0, 0),),
    )
    fake = _FakeRunner(assignment, result, ())

    async def from_config(
        config: SimulationRunnerConfig, run_id: RunId
    ) -> _FakeRunner:
        return fake

    monkeypatch.setattr(_FakeRunner, "from_config", from_config)
    monkeypatch.setattr(module, "SimulationRunner", _FakeRunner)
    incomplete = await execute_statistical_assignment(
        assignment,
        _endpoint(),
        runner_config_fingerprint(assignment.runner_config),
    )
    assert incomplete.exclusion_code == "incomplete_horizon"

    result.stop_reason = RunnerStopReasonCode.AUTHORITY_FAILURE
    failed = await execute_statistical_assignment(
        assignment,
        _endpoint(),
        runner_config_fingerprint(assignment.runner_config),
    )
    assert failed.exclusion_code == "runner_non_success"
