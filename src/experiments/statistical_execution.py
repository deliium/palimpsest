"""Execute one frozen statistical assignment and map finalized evidence.

The executor uses the ordinary runner lifecycle and native mechanisms. It never
installs an arbiter, injects commands, changes provider settings, or doubles a
run for capture. A true zero endpoint is distinguished from missing or
unqualified evidence only after complete receipt, export and coverage checks.
"""

from __future__ import annotations

import asyncio
import logging
import math
from dataclasses import dataclass
from typing import Final, cast

from experiments.commons_governance_capture import (
    run_with_commons_governance_capture,
)
from experiments.commons_governance_scenario import SHARED_POOL_STOCK_ID
from experiments.coordinator import ExperimentAssignment
from experiments.statistical_design import EndpointSpec
from simulation.commons_governance_evidence import (
    CommonsGovernanceCaptureStatus,
    CommonsLaneStatus,
)
from simulation.runner import SimulationRunner
from simulation.runner_models import (
    FinalizedTickReceipt,
    RunnerStopReasonCode,
    SimulationRunnerResult,
    is_failure_stop_reason,
)
from simulation.runner_serialization import (
    objective_projection_hash,
    runner_config_fingerprint,
)
from world.events import ExchangeCompleted, ExperimentResolved, WorldEvent

__all__ = [
    "StatisticalExecutionError",
    "StatisticalExecutionIntegrityError",
    "StatisticalExecutionInterrupted",
    "StatisticalRunOutcome",
    "execute_statistical_assignment",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.statistical_execution"
)

_EVENT_ENDPOINTS: Final[frozenset[str]] = frozenset(
    {"resolved_trial_count", "completed_exchange_count"}
)
_STOCK_ENDPOINT: Final[str] = "mean_end_stock_over_baseline"


class StatisticalExecutionError(RuntimeError):
    """Base execution failure with a closed safe code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class StatisticalExecutionInterrupted(StatisticalExecutionError):
    """Run was cancelled; the attempt remains resumable."""


class StatisticalExecutionIntegrityError(StatisticalExecutionError):
    """Assignment identity or retained evidence disagrees with the roster."""


@dataclass(frozen=True, slots=True)
class StatisticalRunOutcome:
    """Detached scalar or reasoned exclusion for one assignment."""

    run_id: str
    config_fingerprint: str
    endpoint_id: str
    stop_code: str | None
    ticks_committed: int | None
    initial_projection_hash: str | None
    scalar: int | float | None
    coverage_count: int
    exclusion_code: str | None

    def __post_init__(self) -> None:
        if self.exclusion_code is None:
            if self.scalar is None:
                raise ValueError("included outcome requires a scalar")
            if isinstance(self.scalar, bool) or not isinstance(
                self.scalar, (int, float)
            ):
                raise TypeError("scalar must be int or float")
            if isinstance(self.scalar, float) and not math.isfinite(self.scalar):
                raise ValueError("scalar must be finite")
        else:
            if self.scalar is not None:
                raise ValueError("excluded outcome cannot carry a scalar")
            if self.exclusion_code not in {
                "runner_non_success",
                "incomplete_horizon",
                "missing_endpoint_evidence",
                "invalid_endpoint_evidence",
            }:
                raise ValueError("unsupported exclusion_code")
        if self.ticks_committed is not None and (
            isinstance(self.ticks_committed, bool)
            or type(self.ticks_committed) is not int
            or self.ticks_committed < 0
        ):
            raise ValueError("ticks_committed must be a non-negative int or None")
        if (
            isinstance(self.coverage_count, bool)
            or type(self.coverage_count) is not int
            or self.coverage_count < 0
        ):
            raise ValueError("coverage_count must be a non-negative int")


def _exclusion(
    *,
    assignment: ExperimentAssignment,
    endpoint: EndpointSpec,
    expected_fingerprint: str,
    stop_code: str | None,
    ticks_committed: int | None,
    initial_hash: str | None,
    code: str,
    coverage: int = 0,
) -> StatisticalRunOutcome:
    return StatisticalRunOutcome(
        run_id=assignment.run_id.value,
        config_fingerprint=expected_fingerprint,
        endpoint_id=endpoint.endpoint_id,
        stop_code=stop_code,
        ticks_committed=ticks_committed,
        initial_projection_hash=initial_hash,
        scalar=None,
        coverage_count=coverage,
        exclusion_code=code,
    )


def _require_identity(
    assignment: ExperimentAssignment, expected_fingerprint: str
) -> None:
    actual = runner_config_fingerprint(assignment.runner_config)
    if actual != expected_fingerprint:
        raise StatisticalExecutionIntegrityError("config_fingerprint_mismatch")


def _validate_terminal_identity(
    assignment: ExperimentAssignment, result: SimulationRunnerResult
) -> None:
    if result.run_id != assignment.run_id:
        raise StatisticalExecutionIntegrityError("run_id_mismatch")


def _validate_horizon_receipts(
    result: SimulationRunnerResult, horizon: int
) -> tuple[FinalizedTickReceipt, ...] | None:
    receipts = tuple(result.finalized_tick_receipts)
    ticks = [receipt.tick for receipt in receipts]
    if ticks != list(range(horizon)):
        return None
    return receipts


def _validate_export_identity(
    assignment: ExperimentAssignment, metadata: object
) -> None:
    run_id = getattr(metadata, "run_id", None)
    if getattr(run_id, "value", None) != assignment.run_id.value:
        raise StatisticalExecutionIntegrityError("export_run_id_mismatch")
    if getattr(metadata, "seed", None) != assignment.seed:
        raise StatisticalExecutionIntegrityError("export_seed_mismatch")
    stochastic = getattr(metadata, "stochastic_identity", None)
    expected_identity = assignment.runner_config.stochastic_identity.value
    if getattr(stochastic, "value", None) != expected_identity:
        raise StatisticalExecutionIntegrityError(
            "export_stochastic_identity_mismatch"
        )
    if getattr(metadata, "derivation_version", None) != (
        assignment.runner_config.derivation_version
    ):
        raise StatisticalExecutionIntegrityError(
            "export_derivation_version_mismatch"
        )


def _count_event_endpoint(
    *,
    assignment: ExperimentAssignment,
    endpoint: EndpointSpec,
    result: SimulationRunnerResult,
    events: tuple[WorldEvent, ...],
    receipts: tuple[FinalizedTickReceipt, ...],
    horizon: int,
) -> StatisticalRunOutcome:
    occurrence_keys: set[tuple[int, int]] = set()
    counts_by_tick: dict[int, int] = {}
    matching = 0
    for event in events:
        if event.run_id != assignment.run_id.value:
            raise StatisticalExecutionIntegrityError("event_run_id_mismatch")
        if event.tick < 0 or event.tick >= horizon:
            return _exclusion(
                assignment=assignment,
                endpoint=endpoint,
                expected_fingerprint=runner_config_fingerprint(
                    assignment.runner_config
                ),
                stop_code=result.stop_reason.value,
                ticks_committed=result.ticks_committed,
                initial_hash=None,
                code="invalid_endpoint_evidence",
            )
        key = (event.tick, event.sequence)
        if key in occurrence_keys:
            return _exclusion(
                assignment=assignment,
                endpoint=endpoint,
                expected_fingerprint=runner_config_fingerprint(
                    assignment.runner_config
                ),
                stop_code=result.stop_reason.value,
                ticks_committed=result.ticks_committed,
                initial_hash=None,
                code="invalid_endpoint_evidence",
            )
        occurrence_keys.add(key)
        counts_by_tick[event.tick] = counts_by_tick.get(event.tick, 0) + 1
        details = event.details
        if endpoint.endpoint_id == "resolved_trial_count" and isinstance(
            details, ExperimentResolved
        ):
            matching += 1
        elif endpoint.endpoint_id == "completed_exchange_count" and isinstance(
            details, ExchangeCompleted
        ):
            matching += 1
    for receipt in receipts:
        if counts_by_tick.get(receipt.tick, 0) != receipt.event_count:
            return _exclusion(
                assignment=assignment,
                endpoint=endpoint,
                expected_fingerprint=runner_config_fingerprint(
                    assignment.runner_config
                ),
                stop_code=result.stop_reason.value,
                ticks_committed=result.ticks_committed,
                initial_hash=None,
                code="missing_endpoint_evidence",
                coverage=receipt.tick,
            )
    if matching < 0:
        return _exclusion(
            assignment=assignment,
            endpoint=endpoint,
            expected_fingerprint=runner_config_fingerprint(
                assignment.runner_config
            ),
            stop_code=result.stop_reason.value,
            ticks_committed=result.ticks_committed,
            initial_hash=None,
            code="invalid_endpoint_evidence",
        )
    return StatisticalRunOutcome(
        run_id=assignment.run_id.value,
        config_fingerprint=runner_config_fingerprint(assignment.runner_config),
        endpoint_id=endpoint.endpoint_id,
        stop_code=result.stop_reason.value,
        ticks_committed=result.ticks_committed,
        initial_projection_hash=None,
        scalar=matching,
        coverage_count=horizon,
        exclusion_code=None,
    )


def _stock_scalar(
    *,
    assignment: ExperimentAssignment,
    endpoint: EndpointSpec,
    result: SimulationRunnerResult,
    capture_result: object,
    horizon: int,
) -> StatisticalRunOutcome:
    status = getattr(capture_result, "status", None)
    report = getattr(capture_result, "report", None)
    fingerprint = runner_config_fingerprint(assignment.runner_config)
    lane = None
    if report is not None:
        for candidate in report.lanes:
            if candidate.lane == "objective_sustainability":
                lane = candidate
                break
    if (
        status is not CommonsGovernanceCaptureStatus.COMPLETE
        or report is None
        or lane is None
        or lane.status is not CommonsLaneStatus.COMPLETE
        or lane.expected != horizon
        or lane.usable != horizon
    ):
        return _exclusion(
            assignment=assignment,
            endpoint=endpoint,
            expected_fingerprint=fingerprint,
            stop_code=result.stop_reason.value,
            ticks_committed=result.ticks_committed,
            initial_hash=None,
            code="missing_endpoint_evidence",
        )
    row = None
    for candidate in report.sustainability:
        if candidate.stock_id == SHARED_POOL_STOCK_ID:
            row = candidate
            break
    if (
        row is None
        or row.covered_stock_ticks != horizon
        or row.mean_end_stock_over_baseline is None
    ):
        return _exclusion(
            assignment=assignment,
            endpoint=endpoint,
            expected_fingerprint=fingerprint,
            stop_code=result.stop_reason.value,
            ticks_committed=result.ticks_committed,
            initial_hash=None,
            code="missing_endpoint_evidence",
        )
    value = float(row.mean_end_stock_over_baseline)
    if not math.isfinite(value) or value < 0.0:
        return _exclusion(
            assignment=assignment,
            endpoint=endpoint,
            expected_fingerprint=fingerprint,
            stop_code=result.stop_reason.value,
            ticks_committed=result.ticks_committed,
            initial_hash=None,
            code="invalid_endpoint_evidence",
        )
    return StatisticalRunOutcome(
        run_id=assignment.run_id.value,
        config_fingerprint=fingerprint,
        endpoint_id=endpoint.endpoint_id,
        stop_code=result.stop_reason.value,
        ticks_committed=result.ticks_committed,
        initial_projection_hash=None,
        scalar=value,
        coverage_count=horizon,
        exclusion_code=None,
    )


async def execute_statistical_assignment(
    assignment: ExperimentAssignment,
    endpoint: EndpointSpec,
    expected_config_fingerprint: str,
) -> StatisticalRunOutcome:
    """Execute one assignment under the ordinary runner lifecycle."""

    if type(assignment) is not ExperimentAssignment:
        raise TypeError("assignment must be ExperimentAssignment")
    if type(endpoint) is not EndpointSpec:
        raise TypeError("endpoint must be EndpointSpec")
    if type(expected_config_fingerprint) is not str:
        raise TypeError("expected_config_fingerprint must be str")
    _require_identity(assignment, expected_config_fingerprint)
    horizon = assignment.runner_config.stop_policy.max_ticks
    _LOG.info(
        "statistical_assignment_start run_id=%s endpoint_id=%s seed=%s",
        assignment.run_id.value,
        endpoint.endpoint_id,
        assignment.seed,
    )
    initial_hash: str | None = None
    try:
        async with await SimulationRunner.from_config(
            assignment.runner_config,
            run_id=assignment.run_id,
        ) as runner:
            projection = runner.final_objective_projection()
            if projection.tick != 0:
                raise StatisticalExecutionIntegrityError("initial_tick_not_zero")
            initial_hash = objective_projection_hash(projection)
            if endpoint.endpoint_id in _EVENT_ENDPOINTS:
                result = await runner.run()
                _validate_terminal_identity(assignment, result)
                if result.stop_reason is RunnerStopReasonCode.CANCELLED:
                    raise StatisticalExecutionInterrupted("cancelled")
                if is_failure_stop_reason(result.stop_reason):
                    return _exclusion(
                        assignment=assignment,
                        endpoint=endpoint,
                        expected_fingerprint=expected_config_fingerprint,
                        stop_code=result.stop_reason.value,
                        ticks_committed=result.ticks_committed,
                        initial_hash=initial_hash,
                        code="runner_non_success",
                    )
                if (
                    result.stop_reason is not RunnerStopReasonCode.MAX_TICKS
                    or result.ticks_committed != horizon
                ):
                    return _exclusion(
                        assignment=assignment,
                        endpoint=endpoint,
                        expected_fingerprint=expected_config_fingerprint,
                        stop_code=result.stop_reason.value,
                        ticks_committed=result.ticks_committed,
                        initial_hash=initial_hash,
                        code="incomplete_horizon",
                    )
                receipts = _validate_horizon_receipts(result, horizon)
                if receipts is None:
                    return _exclusion(
                        assignment=assignment,
                        endpoint=endpoint,
                        expected_fingerprint=expected_config_fingerprint,
                        stop_code=result.stop_reason.value,
                        ticks_committed=result.ticks_committed,
                        initial_hash=initial_hash,
                        code="missing_endpoint_evidence",
                    )
                export = runner.engine.export_events()
                _validate_export_identity(assignment, export.metadata)
                outcome = _count_event_endpoint(
                    assignment=assignment,
                    endpoint=endpoint,
                    result=result,
                    events=tuple(export.events),
                    receipts=receipts,
                    horizon=horizon,
                )
                outcome = StatisticalRunOutcome(
                    run_id=outcome.run_id,
                    config_fingerprint=outcome.config_fingerprint,
                    endpoint_id=outcome.endpoint_id,
                    stop_code=outcome.stop_code,
                    ticks_committed=outcome.ticks_committed,
                    initial_projection_hash=initial_hash,
                    scalar=outcome.scalar,
                    coverage_count=outcome.coverage_count,
                    exclusion_code=outcome.exclusion_code,
                )
                return outcome
            if endpoint.endpoint_id != _STOCK_ENDPOINT:
                raise StatisticalExecutionError("unsupported_endpoint")
            capture = await run_with_commons_governance_capture(
                runner, stock_ids=(SHARED_POOL_STOCK_ID,)
            )
            result = cast(SimulationRunnerResult, capture.result)
            _validate_terminal_identity(assignment, result)
            if result.stop_reason is RunnerStopReasonCode.CANCELLED:
                raise StatisticalExecutionInterrupted("cancelled")
            if is_failure_stop_reason(result.stop_reason):
                return _exclusion(
                    assignment=assignment,
                    endpoint=endpoint,
                    expected_fingerprint=expected_config_fingerprint,
                    stop_code=result.stop_reason.value,
                    ticks_committed=result.ticks_committed,
                    initial_hash=initial_hash,
                    code="runner_non_success",
                )
            if (
                result.stop_reason is not RunnerStopReasonCode.MAX_TICKS
                or result.ticks_committed != horizon
            ):
                return _exclusion(
                    assignment=assignment,
                    endpoint=endpoint,
                    expected_fingerprint=expected_config_fingerprint,
                    stop_code=result.stop_reason.value,
                    ticks_committed=result.ticks_committed,
                    initial_hash=initial_hash,
                    code="incomplete_horizon",
                )
            if _validate_horizon_receipts(result, horizon) is None:
                return _exclusion(
                    assignment=assignment,
                    endpoint=endpoint,
                    expected_fingerprint=expected_config_fingerprint,
                    stop_code=result.stop_reason.value,
                    ticks_committed=result.ticks_committed,
                    initial_hash=initial_hash,
                    code="missing_endpoint_evidence",
                )
            outcome = _stock_scalar(
                assignment=assignment,
                endpoint=endpoint,
                result=result,
                capture_result=capture,
                horizon=horizon,
            )
            outcome = StatisticalRunOutcome(
                run_id=outcome.run_id,
                config_fingerprint=outcome.config_fingerprint,
                endpoint_id=outcome.endpoint_id,
                stop_code=outcome.stop_code,
                ticks_committed=outcome.ticks_committed,
                initial_projection_hash=initial_hash,
                scalar=outcome.scalar,
                coverage_count=outcome.coverage_count,
                exclusion_code=outcome.exclusion_code,
            )
            return outcome
    except asyncio.CancelledError as exc:
        raise StatisticalExecutionInterrupted("cancelled") from exc
    except (StatisticalExecutionError, TypeError):
        raise
    except Exception as exc:
        raise StatisticalExecutionError("execution_error") from exc
