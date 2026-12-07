"""Opt-in religion-like systems capture over finalized runs.

Trusted experiments wrapper only. Never installs an arbiter, stop selector,
observer mode, runtime callback, or runner-config sibling. Report composition
runs only after a contiguous evidence prefix is sealed and science completes.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Literal

from simulation.religion_like_evidence import (
    ReligionLikeBoundary,
    ReligionLikeEvidenceError,
    ReligionLikeSeries,
    ReligionLikeStudy,
)
from simulation.runner import SimulationRunner
from simulation.runner_models import (
    RunnerAttemptStatus,
    RunnerStopReasonCode,
    SimulationRunnerResult,
    is_failure_stop_reason,
)

if TYPE_CHECKING:
    from analysis.religion_like_systems import ReligionLikeSystemsReport

__all__ = [
    "MAX_RELIGION_LIKE_ATOMIC_ROWS",
    "MAX_RELIGION_LIKE_HORIZON",
    "MAX_RELIGION_LIKE_INPUT_BYTES",
    "MIN_RELIGION_LIKE_HORIZON",
    "ReligionLikeCaptureResult",
    "ReligionLikeCaptureStatus",
    "ReligionLikeCollectionStatus",
    "ReligionLikeReportCollector",
    "ReligionLikeSealedInputs",
    "run_with_religion_like_systems_capture",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.religion_like_systems_capture"
)

MIN_RELIGION_LIKE_HORIZON: Final[int] = 32
MAX_RELIGION_LIKE_HORIZON: Final[int] = 512
MIN_TRUSTED_BOUNDARIES: Final[int] = 33
MAX_RELIGION_LIKE_ATOMIC_ROWS: Final[int] = 131_072
MAX_RELIGION_LIKE_INPUT_BYTES: Final[int] = 16 * 1024 * 1024

ReligionLikeCollectionStatus = Literal[
    "disabled",
    "unsupported",
    "captured",
    "partial",
    "unavailable",
]
ReligionLikeCaptureStatus = Literal[
    "available",
    "disabled",
    "unsupported",
    "partial",
    "unavailable",
    "report_error",
]


@dataclass(frozen=True, slots=True)
class ReligionLikeSealedInputs:
    """In-process sealed capture prefix; never auto-persisted."""

    run_id: str
    study_digest: str
    ticks_committed: int
    boundaries: tuple[ReligionLikeBoundary, ...]
    seal_reason: str | None = None


@dataclass(frozen=True, slots=True)
class ReligionLikeCaptureResult:
    """Scientific result plus closed capture/report status and optional report."""

    result: SimulationRunnerResult
    status: ReligionLikeCaptureStatus
    reason_code: str | None = None
    report: ReligionLikeSystemsReport | None = None


@dataclass(frozen=True, slots=True)
class _Collection:
    result: SimulationRunnerResult
    status: ReligionLikeCollectionStatus
    reason_code: str | None
    sealed: ReligionLikeSealedInputs | None


def _capture_supported(
    runner: SimulationRunner, study: ReligionLikeStudy
) -> tuple[bool, str | None]:
    max_ticks = runner.config.stop_policy.max_ticks
    if (
        type(max_ticks) is not int
        or isinstance(max_ticks, bool)
        or max_ticks < MIN_RELIGION_LIKE_HORIZON
        or max_ticks > MAX_RELIGION_LIKE_HORIZON
    ):
        return False, "horizon_unsupported"
    if runner.ticks_committed != 0 or runner.engine.tick.value != 0:
        return False, "pre_start_required"
    if runner.engine.history_length != 0:
        return False, "history_not_empty"
    if type(study) is not ReligionLikeStudy:
        return False, "study_invalid"
    return True, None


@dataclass
class _Accumulator:
    run_id: str
    study_digest: str
    boundaries: list[ReligionLikeBoundary]
    atomic_rows: int = 0
    encoded_bytes: int = 0
    seal_reason: str | None = None
    _seal_warned: bool = False

    @property
    def sealed(self) -> bool:
        return self.seal_reason is not None

    def seal(self, reason: str, *, stage: str) -> None:
        if self.seal_reason is not None:
            return
        self.seal_reason = reason
        if not self._seal_warned:
            self._seal_warned = True
            _LOG.debug(
                "religion_like_capture_sealed reason=%s stage=%s run_id=%s "
                "boundaries=%s",
                reason,
                stage,
                self.run_id,
                len(self.boundaries),
            )


def _would_overflow(
    accumulator: _Accumulator, boundary: ReligionLikeBoundary
) -> str | None:
    atomic, encoded = boundary.capture_charge()
    if accumulator.atomic_rows + atomic > MAX_RELIGION_LIKE_ATOMIC_ROWS:
        return "capture_cap"
    if accumulator.encoded_bytes + encoded > MAX_RELIGION_LIKE_INPUT_BYTES:
        return "capture_cap"
    return None


async def _sample_boundary(
    runner: SimulationRunner,
    *,
    accumulator: _Accumulator,
    study: ReligionLikeStudy,
) -> bool:
    facts = await runner.export_religion_like_boundary(study=study)
    if type(facts) is not ReligionLikeBoundary:
        raise TypeError(
            "export_religion_like_boundary must return ReligionLikeBoundary"
        )
    if facts.run_id != accumulator.run_id:
        accumulator.seal("run_mismatch", stage="sample")
        return False
    if facts.study_digest != accumulator.study_digest:
        accumulator.seal("study_mismatch", stage="sample")
        return False
    if runner.ticks_committed != facts.boundary_tick:
        accumulator.seal("tick_mismatch", stage="committed")
        return False
    if accumulator.boundaries:
        previous = accumulator.boundaries[-1]
        if facts.boundary_tick == previous.boundary_tick:
            prev_atomic, prev_bytes = previous.capture_charge()
            accumulator.atomic_rows -= prev_atomic
            accumulator.encoded_bytes -= prev_bytes
            overflow = _would_overflow(accumulator, facts)
            if overflow is not None:
                accumulator.seal(overflow, stage="budget")
                return False
            accumulator.boundaries[-1] = facts
        elif facts.boundary_tick != previous.boundary_tick + 1:
            accumulator.seal("sequence_mismatch", stage="sample")
            return False
        else:
            overflow = _would_overflow(accumulator, facts)
            if overflow is not None:
                accumulator.seal(overflow, stage="budget")
                return False
            accumulator.boundaries.append(facts)
    else:
        if facts.boundary_tick != 0:
            accumulator.seal("sequence_mismatch", stage="sample")
            return False
        overflow = _would_overflow(accumulator, facts)
        if overflow is not None:
            accumulator.seal(overflow, stage="budget")
            return False
        accumulator.boundaries.append(facts)
    atomic, encoded = facts.capture_charge()
    accumulator.atomic_rows += atomic
    accumulator.encoded_bytes += encoded
    _LOG.debug(
        "religion_like_boundary_accepted run_id=%s tick=%s atomic_rows=%s "
        "encoded_bytes=%s",
        accumulator.run_id,
        facts.boundary_tick,
        accumulator.atomic_rows,
        accumulator.encoded_bytes,
    )
    return True


def _seal_inputs(
    accumulator: _Accumulator, *, ticks_committed: int
) -> ReligionLikeSealedInputs:
    return ReligionLikeSealedInputs(
        run_id=accumulator.run_id,
        study_digest=accumulator.study_digest,
        ticks_committed=ticks_committed,
        boundaries=tuple(accumulator.boundaries),
        seal_reason=accumulator.seal_reason,
    )


async def _run_and_collect(
    runner: SimulationRunner,
    *,
    capture: bool,
    study: ReligionLikeStudy | None,
) -> _Collection:
    """Run once and optionally seal religion-like boundary inputs."""

    if type(capture) is not bool:
        raise TypeError("capture must be an exact bool")
    if not capture:
        result = await runner.run()
        _LOG.debug(
            "religion_like_capture_disabled run_id=%s",
            getattr(getattr(result, "run_id", None), "value", None),
        )
        return _Collection(
            result=result,
            status="disabled",
            reason_code="capture_disabled",
            sealed=None,
        )
    if study is None:
        raise ValueError("study is required when capture=True")
    if type(study) is not ReligionLikeStudy:
        raise TypeError("study must be a ReligionLikeStudy")

    supported, reason = _capture_supported(runner, study)
    if not supported:
        result = await runner.run()
        _LOG.debug(
            "religion_like_capture_unsupported run_id=%s reason=%s",
            getattr(getattr(result, "run_id", None), "value", None),
            reason,
        )
        return _Collection(
            result=result,
            status="unsupported",
            reason_code=reason,
            sealed=None,
        )

    await runner.initialize_finalized_boundary()
    accumulator = _Accumulator(
        run_id=runner.run_id.value,
        study_digest=study.digest,
        boundaries=[],
    )
    _LOG.debug(
        "religion_like_capture_start run_id=%s horizon=%s profiles=%s",
        accumulator.run_id,
        runner.config.stop_policy.max_ticks,
        len(study.profiles),
    )
    status: ReligionLikeCollectionStatus = "captured"

    try:
        await _sample_boundary(
            runner, accumulator=accumulator, study=study
        )
    except ReligionLikeEvidenceError as exc:
        accumulator.seal(exc.reason_code, stage="baseline")
        status = "partial"
    except Exception:
        accumulator.seal("capture_failed", stage="baseline")
        status = "partial"

    stop_reason: RunnerStopReasonCode | None = None
    aborted = False
    last_sampled_tick = (
        accumulator.boundaries[-1].boundary_tick if accumulator.boundaries else 0
    )
    while stop_reason is None:
        receipt = await runner.run_tick()
        if receipt.status is RunnerAttemptStatus.ABORTED:
            aborted = True
            stop_reason = (
                receipt.stop_reason
                if receipt.stop_reason is not None
                else RunnerStopReasonCode.AUTHORITY_FAILURE
            )
            break
        stop_reason = receipt.stop_reason
        if (
            stop_reason is None
            and runner.ticks_committed >= runner.config.stop_policy.max_ticks
        ):
            stop_reason = RunnerStopReasonCode.MAX_TICKS
        if accumulator.sealed or stop_reason is not None:
            continue
        try:
            accepted = await _sample_boundary(
                runner, accumulator=accumulator, study=study
            )
            if accepted:
                last_sampled_tick = runner.ticks_committed
            else:
                status = "partial"
        except ReligionLikeEvidenceError as exc:
            accumulator.seal(exc.reason_code, stage="tick")
            status = "partial"
        except Exception:
            accumulator.seal("capture_failed", stage="tick")
            status = "partial"

    result = await runner.finish_run(stop_reason)
    result_stop = getattr(result, "stop_reason", None)
    if aborted or (
        type(result_stop) is RunnerStopReasonCode
        and is_failure_stop_reason(result_stop)
    ):
        _LOG.debug(
            "religion_like_capture_aborted run_id=%s boundaries=%s",
            result.run_id.value,
            len(accumulator.boundaries),
        )
        return _Collection(
            result=result,
            status="unavailable",
            reason_code="scientific_abort",
            sealed=None,
        )
    if (
        type(result_stop) is RunnerStopReasonCode
        and result_stop is RunnerStopReasonCode.CANCELLED
    ):
        return _Collection(
            result=result,
            status="unavailable",
            reason_code="run_cancelled",
            sealed=None,
        )

    if not accumulator.sealed and result.ticks_committed > last_sampled_tick:
        try:
            accepted = await _sample_boundary(
                runner, accumulator=accumulator, study=study
            )
            if accepted:
                last_sampled_tick = runner.ticks_committed
            else:
                status = "partial"
        except ReligionLikeEvidenceError as exc:
            accumulator.seal(exc.reason_code, stage="terminal")
            status = "partial"
        except Exception:
            accumulator.seal("capture_failed", stage="terminal")
            status = "partial"

    if len(accumulator.boundaries) < MIN_TRUSTED_BOUNDARIES:
        _LOG.debug(
            "religion_like_capture_short_run run_id=%s boundaries=%s ticks=%s",
            result.run_id.value,
            len(accumulator.boundaries),
            result.ticks_committed,
        )
        return _Collection(
            result=result,
            status="unavailable",
            reason_code=accumulator.seal_reason or "short_run",
            sealed=None,
        )
    if accumulator.sealed and last_sampled_tick < result.ticks_committed:
        status = "partial"

    sealed = _seal_inputs(accumulator, ticks_committed=result.ticks_committed)
    _LOG.debug(
        "religion_like_capture_complete run_id=%s status=%s boundaries=%s "
        "atomic_rows=%s reason=%s",
        result.run_id.value,
        status,
        len(sealed.boundaries),
        accumulator.atomic_rows,
        sealed.seal_reason,
    )
    return _Collection(
        result=result,
        status=status,
        reason_code=sealed.seal_reason,
        sealed=sealed,
    )


async def run_with_religion_like_systems_capture(
    runner: SimulationRunner,
    *,
    capture: bool = False,
    study: ReligionLikeStudy | None = None,
) -> ReligionLikeCaptureResult:
    """Run once with optional religion-like systems report composition.

    ``capture=False`` delegates once to ``runner.run()`` without validating or
    reading the supplied study. Supported capture finishes with the native stop
    reason and never changes scientific output.
    """

    collected = await _run_and_collect(
        runner, capture=capture, study=study
    )
    if collected.status in {"disabled", "unsupported", "unavailable"}:
        return ReligionLikeCaptureResult(
            result=collected.result,
            status=collected.status,
            reason_code=collected.reason_code,
        )

    sealed = collected.sealed
    if sealed is None:
        _LOG.debug(
            "religion_like_capture_report_error run_id=%s reason=%s",
            collected.result.run_id.value,
            "sealed_missing",
        )
        return ReligionLikeCaptureResult(
            result=collected.result,
            status="report_error",
            reason_code="sealed_missing",
        )
    from analysis.religion_like_systems import (
        ReligionLikeReportError,
        build_religion_like_systems_report,
    )

    if not sealed.boundaries:
        _LOG.debug(
            "religion_like_capture_unavailable run_id=%s reason=%s",
            sealed.run_id,
            sealed.seal_reason or "no_captured_boundary",
        )
        return ReligionLikeCaptureResult(
            result=collected.result,
            status="unavailable",
            reason_code=sealed.seal_reason or "no_captured_boundary",
        )

    assert study is not None
    try:
        series = ReligionLikeSeries(
            run_id=sealed.run_id,
            study_digest=sealed.study_digest,
            boundaries=sealed.boundaries,
            final_committed_tick=sealed.ticks_committed,
            seal_reason=sealed.seal_reason,
        )
        report = build_religion_like_systems_report(series, study=study)
    except ReligionLikeReportError as exc:
        _LOG.debug(
            "religion_like_capture_report_error run_id=%s reason=%s",
            sealed.run_id,
            exc.reason_code,
        )
        return ReligionLikeCaptureResult(
            result=collected.result,
            status="report_error",
            reason_code=exc.reason_code,
        )
    except Exception:
        _LOG.warning(
            "religion_like_capture_report_error run_id=%s reason=%s",
            sealed.run_id,
            "report_failed",
        )
        return ReligionLikeCaptureResult(
            result=collected.result,
            status="report_error",
            reason_code="report_failed",
        )
    statuses = {
        "captured": "available",
        "partial": "partial",
        "unavailable": "unavailable",
    }
    status = statuses[collected.status]
    _LOG.debug(
        "religion_like_capture_available run_id=%s windows=%s panels=%s "
        "coverage=%s",
        sealed.run_id,
        len(report.profile_windows),
        len(report.lineage_panels),
        report.coverage_status,
    )
    reason_code = sealed.seal_reason
    if reason_code is None and report.coverage_reason_codes:
        reason_code = report.coverage_reason_codes[0]
    return ReligionLikeCaptureResult(
        result=collected.result,
        status=status,  # type: ignore[arg-type]
        report=report,
        reason_code=reason_code,
    )


class ReligionLikeReportCollector:
    """Composable collector extracted from the standalone religion loop."""

    def __init__(
        self, runner: SimulationRunner, *, study: ReligionLikeStudy
    ) -> None:
        if type(study) is not ReligionLikeStudy:
            raise TypeError("study must be a ReligionLikeStudy")
        self.runner = runner
        self.study = study
        self.accumulator = _Accumulator(
            run_id=runner.run_id.value,
            study_digest=study.digest,
            boundaries=[],
        )
        self.status: str = "captured"
        self.reason_code: str | None = None
        self.last_sampled_tick = 0

    def supported(self) -> tuple[bool, str | None]:
        return _capture_supported(self.runner, self.study)

    @property
    def sealed(self) -> bool:
        return self.accumulator.sealed

    @property
    def seal_reason(self) -> str | None:
        return self.accumulator.seal_reason

    @property
    def last_anchor(self) -> int | None:
        if not self.accumulator.boundaries:
            return None
        return self.accumulator.boundaries[-1].boundary_tick

    @property
    def anchors(self) -> tuple[int, ...]:
        return tuple(row.boundary_tick for row in self.accumulator.boundaries)

    def seal(self, reason: str, *, stage: str) -> None:
        self.accumulator.seal(reason, stage=stage)
        if self.accumulator.sealed:
            if self.status == "captured":
                self.status = "partial"
            if self.reason_code is None:
                self.reason_code = reason

    async def sample(self, *, expect_batch: bool) -> bool:
        del expect_batch
        accepted = await _sample_boundary(
            self.runner,
            accumulator=self.accumulator,
            study=self.study,
        )
        if accepted:
            self.last_sampled_tick = self.runner.ticks_committed
        else:
            self.status = "partial"
            if self.reason_code is None:
                self.reason_code = self.accumulator.seal_reason
        return accepted

    def needs_terminal(self, result: SimulationRunnerResult) -> bool:
        return (
            not self.sealed
            and result.ticks_committed > self.last_sampled_tick
        )

    def seal_inputs(
        self, *, result: SimulationRunnerResult
    ) -> ReligionLikeSealedInputs | None:
        if len(self.accumulator.boundaries) < MIN_TRUSTED_BOUNDARIES:
            self.status = "unavailable"
            self.reason_code = self.accumulator.seal_reason or "short_run"
            return None
        if self.accumulator.sealed and self.last_sampled_tick < result.ticks_committed:
            self.status = "partial"
        if self.reason_code is None:
            self.reason_code = self.accumulator.seal_reason
        return _seal_inputs(
            self.accumulator, ticks_committed=result.ticks_committed
        )

    def build_report(
        self, sealed: ReligionLikeSealedInputs
    ) -> ReligionLikeSystemsReport | None:
        from analysis.religion_like_systems import (
            ReligionLikeReportError,
            build_religion_like_systems_report,
        )

        if not sealed.boundaries:
            self.status = "unavailable"
            self.reason_code = sealed.seal_reason or "no_captured_boundary"
            return None
        try:
            series = ReligionLikeSeries(
                run_id=sealed.run_id,
                study_digest=sealed.study_digest,
                boundaries=sealed.boundaries,
                final_committed_tick=sealed.ticks_committed,
                seal_reason=sealed.seal_reason,
            )
            report = build_religion_like_systems_report(series, study=self.study)
        except ReligionLikeReportError as exc:
            self.status = "report_error"
            self.reason_code = exc.reason_code
            return None
        except Exception:
            self.status = "report_error"
            self.reason_code = "report_failed"
            return None
        self.status = {
            "captured": "available",
            "partial": "partial",
            "unavailable": "unavailable",
        }[self.status]
        if self.reason_code is None and report.coverage_reason_codes:
            self.reason_code = report.coverage_reason_codes[0]
        return report
