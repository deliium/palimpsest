"""Opt-in organization-lineage capture over finalized runs.

Trusted experiments wrapper only. Never installs an arbiter, stop selector,
observer mode, runtime callback, or runner-config sibling. Snapshot composition
runs only after sealed collection succeeds and never feeds cognition.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Final, Literal

from analysis.organization_history import (
    OrganizationLineageHistoryError,
    OrganizationLineageSealedInput,
    build_organization_lineage_snapshot,
)
from simulation.organization_lineage_evidence import (
    OrganizationLineageBoundary,
    OrganizationLineageEvidenceError,
    canonical_organization_lineage_boundary_bytes,
    count_organization_lineage_boundary_rows,
)
from simulation.organization_lineage_models import (
    OrganizationLineageSnapshot,
    OrganizationLineageSnapshotError,
)
from simulation.runner import SimulationRunner
from simulation.runner_models import (
    RunnerAttemptStatus,
    RunnerStopReasonCode,
    is_failure_stop_reason,
)

__all__ = [
    "MAX_ORGANIZATION_LINEAGE_CAPTURE_BYTES",
    "MAX_ORGANIZATION_LINEAGE_CAPTURE_ROWS",
    "MAX_ORGANIZATION_LINEAGE_HORIZON",
    "MIN_ORGANIZATION_LINEAGE_HORIZON",
    "OrganizationLineageCaptureResult",
    "OrganizationLineageCaptureStatus",
    "run_with_organization_lineage_capture",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.organization_lineage_capture"
)

MIN_ORGANIZATION_LINEAGE_HORIZON: Final[int] = 1
MAX_ORGANIZATION_LINEAGE_HORIZON: Final[int] = 512
MAX_ORGANIZATION_LINEAGE_CAPTURE_BYTES: Final[int] = 32 * 1024 * 1024
MAX_ORGANIZATION_LINEAGE_CAPTURE_ROWS: Final[int] = 131_072

OrganizationLineageCaptureStatus = Literal[
    "disabled",
    "complete",
    "partial",
    "unavailable",
]


@dataclass(frozen=True, slots=True)
class OrganizationLineageCaptureResult:
    """Scientific result plus closed capture status and optional snapshot."""

    result: object
    status: OrganizationLineageCaptureStatus
    reason_code: str | None = None
    snapshot: OrganizationLineageSnapshot | None = None


def _capture_supported(runner: SimulationRunner) -> tuple[bool, str | None]:
    config = runner.config
    max_ticks = config.stop_policy.max_ticks
    if (
        type(max_ticks) is not int
        or isinstance(max_ticks, bool)
        or max_ticks < MIN_ORGANIZATION_LINEAGE_HORIZON
        or max_ticks > MAX_ORGANIZATION_LINEAGE_HORIZON
    ):
        return False, "horizon_unsupported"
    flags = getattr(config, "v4_capability_flags", None)
    if flags is None or not bool(getattr(flags, "organizations", False)):
        return False, "organizations_required"
    if runner.ticks_committed != 0 or runner.engine.tick.value != 0:
        return False, "pre_start_required"
    if runner.engine.history_length != 0:
        return False, "history_not_empty"
    return True, None


@dataclass
class _Accumulator:
    run_id: str
    config_fingerprint: str
    boundaries: list[OrganizationLineageBoundary]
    row_count: int = 0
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
            _LOG.warning(
                "organization_lineage_capture_sealed reason=%s stage=%s "
                "run_id=%s boundaries=%s rows=%s",
                reason,
                stage,
                self.run_id,
                len(self.boundaries),
                self.row_count,
            )


def _would_overflow(
    accumulator: _Accumulator, boundary: OrganizationLineageBoundary
) -> str | None:
    next_rows = count_organization_lineage_boundary_rows(boundary)
    next_bytes = len(canonical_organization_lineage_boundary_bytes(boundary))
    if accumulator.row_count + next_rows > MAX_ORGANIZATION_LINEAGE_CAPTURE_ROWS:
        return "capture_cap"
    if accumulator.encoded_bytes + next_bytes > MAX_ORGANIZATION_LINEAGE_CAPTURE_BYTES:
        return "capture_cap"
    return None


async def _sample_boundary(
    runner: SimulationRunner,
    *,
    accumulator: _Accumulator,
    expect_batch: bool,
) -> bool:
    facts = await runner.export_organization_lineage_boundary()
    if type(facts) is not OrganizationLineageBoundary:
        raise TypeError(
            "export_organization_lineage_boundary must return "
            "OrganizationLineageBoundary"
        )
    if expect_batch and facts.batch is None:
        accumulator.seal("batch_missing", stage="sample")
        return False
    if not expect_batch and facts.batch is not None:
        accumulator.seal("batch_unexpected", stage="sample")
        return False
    if expect_batch:
        assert facts.batch is not None
        if facts.batch.occurrence_tick + 1 != facts.boundary_tick:
            accumulator.seal("batch_tick_mismatch", stage="sample")
            return False
        if facts.batch.revision != facts.revision:
            accumulator.seal("batch_revision_mismatch", stage="sample")
            return False
        if runner.ticks_committed != facts.boundary_tick:
            accumulator.seal("batch_tick_mismatch", stage="committed")
            return False
    if accumulator.boundaries:
        previous_tick = accumulator.boundaries[-1].boundary_tick
        if facts.boundary_tick == previous_tick:
            accumulator.seal("duplicate_boundary", stage="sample")
            return False
        if facts.boundary_tick != previous_tick + 1:
            accumulator.seal("sequence_mismatch", stage="sample")
            return False
    elif facts.boundary_tick != 0:
        accumulator.seal("sequence_mismatch", stage="sample")
        return False

    overflow = _would_overflow(accumulator, facts)
    if overflow is not None:
        accumulator.seal(overflow, stage="budget")
        return False

    accumulator.boundaries.append(facts)
    accumulator.row_count += count_organization_lineage_boundary_rows(facts)
    accumulator.encoded_bytes += len(
        canonical_organization_lineage_boundary_bytes(facts)
    )
    _LOG.debug(
        "organization_lineage_boundary_accepted run_id=%s tick=%s "
        "rows=%s encoded_bytes=%s declarations=%s",
        accumulator.run_id,
        facts.boundary_tick,
        accumulator.row_count,
        accumulator.encoded_bytes,
        len(facts.declarations),
    )
    return True


def _seal_inputs(
    accumulator: _Accumulator,
    *,
    ticks_committed: int,
    coverage_reason: str,
) -> OrganizationLineageSealedInput:
    last = (
        accumulator.boundaries[-1].boundary_tick if accumulator.boundaries else 0
    )
    uncovered = max(0, ticks_committed - last)
    return OrganizationLineageSealedInput(
        run_id=accumulator.run_id,
        config_fingerprint=accumulator.config_fingerprint,
        ticks_committed=ticks_committed,
        boundaries=tuple(accumulator.boundaries),
        coverage_reason=coverage_reason,
        uncovered_tail_ticks=uncovered,
    )


async def run_with_organization_lineage_capture(
    runner: SimulationRunner,
    *,
    capture: bool = False,
) -> OrganizationLineageCaptureResult:
    """Run once with optional finalized organization-lineage snapshot capture.

    Statuses: ``disabled``, ``complete``, ``partial``, or ``unavailable``.
    Execution failures and cancellation are never swallowed. Capture and
    publication never retry the scientific run.
    """

    from simulation.runner_serialization import runner_config_fingerprint

    if type(capture) is not bool:
        raise TypeError("capture must be an exact bool")

    if not capture:
        result = await runner.run()
        _LOG.debug(
            "organization_lineage_capture_disabled run_id=%s",
            getattr(getattr(result, "run_id", None), "value", None),
        )
        return OrganizationLineageCaptureResult(
            result=result,
            status="disabled",
            reason_code="capture_disabled",
        )

    supported, reason = _capture_supported(runner)
    if not supported:
        result = await runner.run()
        _LOG.debug(
            "organization_lineage_capture_unsupported run_id=%s reason=%s",
            getattr(getattr(result, "run_id", None), "value", None),
            reason,
        )
        return OrganizationLineageCaptureResult(
            result=result,
            status="unavailable",
            reason_code=reason,
        )

    await runner.initialize_finalized_boundary()
    accumulator = _Accumulator(
        run_id=runner.run_id.value,
        config_fingerprint=runner_config_fingerprint(runner.config),
        boundaries=[],
    )
    status: OrganizationLineageCaptureStatus = "complete"
    baseline_ok = False

    try:
        baseline_ok = await _sample_boundary(
            runner, accumulator=accumulator, expect_batch=False
        )
        if not baseline_ok:
            status = "partial"
    except OrganizationLineageEvidenceError as exc:
        accumulator.seal(exc.reason_code, stage="baseline")
        status = "partial"
    except Exception:
        accumulator.seal("capture_failed", stage="baseline")
        status = "partial"

    stop_reason: RunnerStopReasonCode | None = None
    aborted = False
    last_sampled_tick = (
        accumulator.boundaries[-1].boundary_tick if accumulator.boundaries else -1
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
                runner, accumulator=accumulator, expect_batch=True
            )
            if accepted:
                last_sampled_tick = runner.ticks_committed
            else:
                status = "partial"
        except OrganizationLineageEvidenceError as exc:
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
            "organization_lineage_capture_aborted run_id=%s boundaries=%s",
            result.run_id.value,
            len(accumulator.boundaries),
        )
        return OrganizationLineageCaptureResult(
            result=result,
            status="unavailable",
            reason_code="scientific_abort",
        )

    if not baseline_ok and not accumulator.boundaries:
        _LOG.warning(
            "organization_lineage_capture_unavailable reason=%s stage=%s "
            "run_id=%s boundaries=%s",
            accumulator.seal_reason or "baseline_missing",
            "baseline",
            result.run_id.value,
            0,
        )
        return OrganizationLineageCaptureResult(
            result=result,
            status="unavailable",
            reason_code=accumulator.seal_reason or "baseline_missing",
        )

    if not accumulator.sealed and result.ticks_committed > last_sampled_tick:
        try:
            accepted = await _sample_boundary(
                runner, accumulator=accumulator, expect_batch=True
            )
            if not accepted:
                status = "partial"
        except OrganizationLineageEvidenceError as exc:
            accumulator.seal(exc.reason_code, stage="terminal")
            status = "partial"
        except Exception:
            accumulator.seal("capture_failed", stage="terminal")
            status = "partial"

    if accumulator.sealed and status == "complete":
        status = "partial"

    expected_complete = list(range(0, result.ticks_committed + 1))
    actual = [boundary.boundary_tick for boundary in accumulator.boundaries]
    if actual != expected_complete and status == "complete":
        status = "partial"

    coverage_reason = "complete" if status == "complete" else "partial"
    sealed = _seal_inputs(
        accumulator,
        ticks_committed=result.ticks_committed,
        coverage_reason=coverage_reason,
    )

    try:
        snapshot = build_organization_lineage_snapshot(sealed)
    except (
        OrganizationLineageHistoryError,
        OrganizationLineageSnapshotError,
        OrganizationLineageEvidenceError,
    ) as exc:
        reason_code = getattr(exc, "reason_code", None) or "snapshot_failed"
        _LOG.warning(
            "organization_lineage_capture_unavailable reason=%s stage=%s "
            "run_id=%s boundaries=%s",
            reason_code,
            "snapshot",
            result.run_id.value,
            len(accumulator.boundaries),
        )
        return OrganizationLineageCaptureResult(
            result=result,
            status="unavailable",
            reason_code=reason_code,
        )
    except Exception:
        _LOG.warning(
            "organization_lineage_capture_unavailable reason=%s stage=%s "
            "run_id=%s boundaries=%s",
            "snapshot_failed",
            "snapshot",
            result.run_id.value,
            len(accumulator.boundaries),
        )
        return OrganizationLineageCaptureResult(
            result=result,
            status="unavailable",
            reason_code="snapshot_failed",
        )

    _LOG.debug(
        "organization_lineage_capture_complete run_id=%s status=%s "
        "boundaries=%s nodes=%s transitions=%s reason=%s",
        result.run_id.value,
        status,
        len(sealed.boundaries),
        len(snapshot.nodes),
        len(snapshot.transitions),
        sealed.coverage_reason,
    )
    return OrganizationLineageCaptureResult(
        result=result,
        status=status,
        reason_code=accumulator.seal_reason,
        snapshot=snapshot,
    )
