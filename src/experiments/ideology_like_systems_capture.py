"""Opt-in ideology-like systems capture over finalized runs.

Trusted experiments wrapper only. Never installs an arbiter, stop selector,
observer mode, runtime callback, or runner-config sibling. Report composition
runs only after a contiguous evidence prefix is sealed and science completes.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Literal

if TYPE_CHECKING:
    from analysis.ideology_like_systems import IdeologyLikeSystemsReport

from simulation.ideology_belief_evidence import (
    ActivationWitness,
    BeliefThemeCodebook,
    DeliveryRow,
    IdeologyBeliefBoundary,
    IdeologyBeliefEvidenceError,
    IdeologyBeliefSeries,
    OwnerBeliefPortfolio,
)
from simulation.runner import SimulationRunner
from simulation.runner_models import (
    RunnerAttemptStatus,
    RunnerStopReasonCode,
    SimulationRunnerResult,
    is_failure_stop_reason,
)

__all__ = [
    "MAX_IDEOLOGY_LIKE_ATOMIC_ROWS",
    "MAX_IDEOLOGY_LIKE_DELIVERIES",
    "MAX_IDEOLOGY_LIKE_HORIZON",
    "MAX_IDEOLOGY_LIKE_INPUT_BYTES",
    "MIN_IDEOLOGY_LIKE_HORIZON",
    "IdeologyLikeReportCollector",
    "IdeologyLikeSystemsCaptureResult",
    "IdeologyLikeSystemsCaptureStatus",
    "IdeologyLikeSystemsCollectionStatus",
    "IdeologyLikeSystemsSealedInputs",
    "_run_and_collect",
    "run_with_ideology_like_systems_capture",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.ideology_like_systems_capture"
)

MIN_IDEOLOGY_LIKE_HORIZON: Final[int] = 32
MAX_IDEOLOGY_LIKE_HORIZON: Final[int] = 512
MAX_IDEOLOGY_LIKE_DELIVERIES: Final[int] = 32_768
MAX_IDEOLOGY_LIKE_ATOMIC_ROWS: Final[int] = 131_072
MAX_IDEOLOGY_LIKE_INPUT_BYTES: Final[int] = 16 * 1024 * 1024

IdeologyLikeSystemsCollectionStatus = Literal[
    "disabled",
    "unsupported",
    "captured",
    "partial",
    "unavailable",
]
IdeologyLikeSystemsCaptureStatus = Literal[
    "available",
    "disabled",
    "unsupported",
    "partial",
    "unavailable",
    "report_error",
]


@dataclass(frozen=True, slots=True)
class IdeologyLikeSystemsSealedInputs:
    """In-process sealed capture prefix; never auto-persisted."""

    run_id: str
    codebook_digest: str
    ticks_committed: int
    boundaries: tuple[IdeologyBeliefBoundary, ...]
    seal_reason: str | None = None


@dataclass(frozen=True, slots=True)
class IdeologyLikeSystemsCaptureResult:
    """Scientific result plus closed capture/report status and optional report."""

    result: SimulationRunnerResult
    status: IdeologyLikeSystemsCaptureStatus
    report: IdeologyLikeSystemsReport | None = None
    reason_code: str | None = None


@dataclass(frozen=True, slots=True)
class _Collection:
    result: SimulationRunnerResult
    status: IdeologyLikeSystemsCollectionStatus
    reason_code: str | None
    sealed: IdeologyLikeSystemsSealedInputs | None


def _capture_supported(
    runner: SimulationRunner, codebook: BeliefThemeCodebook
) -> tuple[bool, str | None]:
    max_ticks = runner.config.stop_policy.max_ticks
    if (
        type(max_ticks) is not int
        or isinstance(max_ticks, bool)
        or max_ticks < MIN_IDEOLOGY_LIKE_HORIZON
        or max_ticks > MAX_IDEOLOGY_LIKE_HORIZON
    ):
        return False, "horizon_unsupported"
    if runner.ticks_committed != 0 or runner.engine.tick.value != 0:
        return False, "pre_start_required"
    if runner.engine.history_length != 0:
        return False, "history_not_empty"
    if type(codebook) is not BeliefThemeCodebook:
        return False, "codebook_invalid"
    return True, None


def _boundary_atomic_rows(boundary: IdeologyBeliefBoundary) -> int:
    atomic = len(boundary.living_owners) + len(boundary.portfolios)
    for delivery in boundary.deliveries:
        atomic += 1 + len(delivery.atoms)
    for witness in boundary.activation_witnesses:
        atomic += 1 + len(witness.supports)
    return atomic


def _delivery_payload(delivery: DeliveryRow) -> dict[str, object]:
    return {
        "event_id": delivery.event_id,
        "tick": delivery.tick,
        "sequence": delivery.sequence,
        "sender_id": delivery.sender_id,
        "recipient_id": delivery.recipient_id,
        "communication_id": delivery.communication_id,
        "declared_root": delivery.declared_root,
        "hop_count": delivery.hop_count,
        "atoms": [atom.canonical_payload() for atom in delivery.atoms],
    }


def _witness_payload(witness: ActivationWitness) -> dict[str, object]:
    return {
        "owner_id": witness.owner_id,
        "belief_id": witness.belief_id,
        "revision_id": witness.revision_id,
        "atom": witness.atom.canonical_payload(),
        "logical_tick": witness.logical_tick,
        "unresolved_support_count": witness.unresolved_support_count,
        "supports": [
            {
                "event_id": support.event_id,
                "speaker_id": support.speaker_id,
                "communication_id": support.communication_id,
                "transmission_root_id": support.transmission_root_id,
                "declared_root": support.declared_root,
                "source_tick": support.source_tick,
                "memory_id": support.memory_id,
            }
            for support in witness.supports
        ],
    }


def _portfolio_payload(portfolio: OwnerBeliefPortfolio) -> dict[str, object]:
    return {
        "owner_id": portfolio.owner_id,
        "rows": [
            {
                "atom": row.atom.canonical_payload(),
                "source_kind": row.source_kind,
                "belief_id": row.belief_id,
                "revision_id": row.revision_id,
            }
            for row in portfolio.rows
        ],
        "native_heads": portfolio.counts.native_heads,
        "coded_rows": portfolio.counts.coded_rows,
    }


def _estimate_boundary_bytes(boundary: IdeologyBeliefBoundary) -> int:
    payload = {
        "run_id": boundary.run_id,
        "boundary_tick": boundary.boundary_tick,
        "revision": boundary.revision,
        "codebook_digest": boundary.codebook_digest,
        "living_owners": list(boundary.living_owners),
        "portfolios": [
            _portfolio_payload(portfolio) for portfolio in boundary.portfolios
        ],
        "witnesses": [
            _witness_payload(witness)
            for witness in boundary.activation_witnesses
        ],
        "deliveries": [
            _delivery_payload(delivery) for delivery in boundary.deliveries
        ],
        "coverage": {
            "living_owners": boundary.coverage.living_owners,
            "observed_owners": boundary.coverage.observed_owners,
            "native_heads": boundary.coverage.native_heads,
            "coded_rows": boundary.coverage.coded_rows,
            "inactive_heads": boundary.coverage.inactive_heads,
            "opaque_rows": boundary.coverage.opaque_rows,
            "unmatched_rows": boundary.coverage.unmatched_rows,
            "duplicate_projections": boundary.coverage.duplicate_projections,
            "below_threshold": boundary.coverage.below_threshold,
            "missing_owners": boundary.coverage.missing_owners,
            "missing_histories": boundary.coverage.missing_histories,
            "missing_supports": boundary.coverage.missing_supports,
            "ambiguous_activations": boundary.coverage.ambiguous_activations,
        },
        "coverage_codes": list(boundary.coverage_codes),
    }
    return len(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
    )


@dataclass
class _Accumulator:
    run_id: str
    codebook_digest: str
    boundaries: list[IdeologyBeliefBoundary]
    delivery_count: int = 0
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
                "ideology_like_capture_sealed reason=%s stage=%s run_id=%s "
                "boundaries=%s",
                reason,
                stage,
                self.run_id,
                len(self.boundaries),
            )


def _charged(
    boundary: IdeologyBeliefBoundary,
) -> tuple[int, int, int]:
    return (
        len(boundary.deliveries),
        _boundary_atomic_rows(boundary),
        _estimate_boundary_bytes(boundary),
    )


def _would_overflow(
    accumulator: _Accumulator, boundary: IdeologyBeliefBoundary
) -> str | None:
    deliveries, atomic, encoded = _charged(boundary)
    if accumulator.delivery_count + deliveries > MAX_IDEOLOGY_LIKE_DELIVERIES:
        return "capture_cap"
    if accumulator.atomic_rows + atomic > MAX_IDEOLOGY_LIKE_ATOMIC_ROWS:
        return "capture_cap"
    if accumulator.encoded_bytes + encoded > MAX_IDEOLOGY_LIKE_INPUT_BYTES:
        return "capture_cap"
    return None


async def _sample_boundary(
    runner: SimulationRunner,
    *,
    accumulator: _Accumulator,
    codebook: BeliefThemeCodebook,
) -> bool:
    facts = await runner.export_ideology_belief_boundary(codebook=codebook)
    if type(facts) is not IdeologyBeliefBoundary:
        raise TypeError(
            "export_ideology_belief_boundary must return IdeologyBeliefBoundary"
        )
    if facts.run_id != accumulator.run_id:
        accumulator.seal("run_mismatch", stage="sample")
        return False
    if facts.codebook_digest != accumulator.codebook_digest:
        accumulator.seal("codebook_mismatch", stage="sample")
        return False
    if runner.ticks_committed != facts.boundary_tick:
        accumulator.seal("tick_mismatch", stage="committed")
        return False
    if accumulator.boundaries:
        previous = accumulator.boundaries[-1]
        if facts.boundary_tick == previous.boundary_tick:
            prev_deliveries, prev_atomic, prev_bytes = _charged(previous)
            accumulator.delivery_count -= prev_deliveries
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
    deliveries, atomic, encoded = _charged(facts)
    accumulator.delivery_count += deliveries
    accumulator.atomic_rows += atomic
    accumulator.encoded_bytes += encoded
    _LOG.debug(
        "ideology_like_boundary_accepted run_id=%s tick=%s deliveries=%s "
        "atomic_rows=%s encoded_bytes=%s",
        accumulator.run_id,
        facts.boundary_tick,
        accumulator.delivery_count,
        accumulator.atomic_rows,
        accumulator.encoded_bytes,
    )
    return True


def _seal_inputs(
    accumulator: _Accumulator, *, ticks_committed: int
) -> IdeologyLikeSystemsSealedInputs:
    return IdeologyLikeSystemsSealedInputs(
        run_id=accumulator.run_id,
        codebook_digest=accumulator.codebook_digest,
        ticks_committed=ticks_committed,
        boundaries=tuple(accumulator.boundaries),
        seal_reason=accumulator.seal_reason,
    )


async def _run_and_collect(
    runner: SimulationRunner,
    *,
    capture: bool,
    codebook: BeliefThemeCodebook | None,
) -> _Collection:
    """Run once and optionally seal ideology-like belief boundary inputs."""

    if type(capture) is not bool:
        raise TypeError("capture must be an exact bool")
    if not capture:
        result = await runner.run()
        _LOG.debug(
            "ideology_like_capture_disabled run_id=%s",
            getattr(getattr(result, "run_id", None), "value", None),
        )
        return _Collection(
            result=result,
            status="disabled",
            reason_code="capture_disabled",
            sealed=None,
        )
    if codebook is None:
        raise ValueError("codebook is required when capture=True")
    if type(codebook) is not BeliefThemeCodebook:
        raise TypeError("codebook must be a BeliefThemeCodebook")

    supported, reason = _capture_supported(runner, codebook)
    if not supported:
        result = await runner.run()
        _LOG.debug(
            "ideology_like_capture_unsupported run_id=%s reason=%s",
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
        codebook_digest=codebook.digest,
        boundaries=[],
    )
    _LOG.debug(
        "ideology_like_capture_start run_id=%s horizon=%s codebook=%s",
        accumulator.run_id,
        runner.config.stop_policy.max_ticks,
        codebook.digest,
    )
    status: IdeologyLikeSystemsCollectionStatus = "captured"

    try:
        await _sample_boundary(
            runner, accumulator=accumulator, codebook=codebook
        )
    except IdeologyBeliefEvidenceError as exc:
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
                runner, accumulator=accumulator, codebook=codebook
            )
            if accepted:
                last_sampled_tick = runner.ticks_committed
            else:
                status = "partial"
        except IdeologyBeliefEvidenceError as exc:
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
            "ideology_like_capture_aborted run_id=%s boundaries=%s",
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
                runner, accumulator=accumulator, codebook=codebook
            )
            if not accepted:
                status = "partial"
        except IdeologyBeliefEvidenceError as exc:
            accumulator.seal(exc.reason_code, stage="terminal")
            status = "partial"
        except Exception:
            accumulator.seal("capture_failed", stage="terminal")
            status = "partial"

    if result.ticks_committed < MIN_IDEOLOGY_LIKE_HORIZON:
        _LOG.debug(
            "ideology_like_capture_short_run run_id=%s ticks=%s",
            result.run_id.value,
            result.ticks_committed,
        )
        return _Collection(
            result=result,
            status="unavailable",
            reason_code="short_run",
            sealed=None,
        )
    if accumulator.sealed and status == "captured":
        status = "partial"

    sealed = _seal_inputs(accumulator, ticks_committed=result.ticks_committed)
    _LOG.debug(
        "ideology_like_capture_complete run_id=%s status=%s boundaries=%s "
        "deliveries=%s reason=%s",
        result.run_id.value,
        status,
        len(sealed.boundaries),
        accumulator.delivery_count,
        sealed.seal_reason,
    )
    return _Collection(
        result=result,
        status=status,
        reason_code=sealed.seal_reason,
        sealed=sealed,
    )


async def run_with_ideology_like_systems_capture(
    runner: SimulationRunner,
    *,
    capture: bool = False,
    codebook: BeliefThemeCodebook | None = None,
) -> IdeologyLikeSystemsCaptureResult:
    """Run once with optional ideology-like systems report composition.

    ``capture=False`` delegates once to ``runner.run()``. Supported capture
    finishes with the native stop reason and never changes scientific output.
    """

    collected = await _run_and_collect(
        runner, capture=capture, codebook=codebook
    )
    if collected.status in {"disabled", "unsupported", "unavailable"}:
        return IdeologyLikeSystemsCaptureResult(
            result=collected.result,
            status=collected.status,
            reason_code=collected.reason_code,
        )

    sealed = collected.sealed
    if sealed is None:
        _LOG.debug(
            "ideology_like_capture_report_error run_id=%s reason=%s",
            collected.result.run_id.value,
            "sealed_missing",
        )
        return IdeologyLikeSystemsCaptureResult(
            result=collected.result,
            status="report_error",
            reason_code="sealed_missing",
        )
    from analysis.ideology_like_systems import (
        IdeologyLikeSystemsError,
        build_ideology_like_systems_report,
    )

    if not sealed.boundaries:
        _LOG.debug(
            "ideology_like_capture_unavailable run_id=%s reason=%s",
            sealed.run_id,
            sealed.seal_reason or "no_captured_boundary",
        )
        return IdeologyLikeSystemsCaptureResult(
            result=collected.result,
            status="unavailable",
            reason_code=sealed.seal_reason or "no_captured_boundary",
        )

    try:
        series = IdeologyBeliefSeries(
            run_id=sealed.run_id,
            codebook_digest=sealed.codebook_digest,
            boundaries=sealed.boundaries,
            seal_reason=sealed.seal_reason,
        )
        report = build_ideology_like_systems_report(series)
    except IdeologyLikeSystemsError as exc:
        _LOG.debug(
            "ideology_like_capture_report_error run_id=%s reason=%s",
            sealed.run_id,
            exc.reason_code,
        )
        return IdeologyLikeSystemsCaptureResult(
            result=collected.result,
            status="report_error",
            reason_code=exc.reason_code,
        )
    except Exception:
        _LOG.warning(
            "ideology_like_capture_report_error run_id=%s reason=%s",
            sealed.run_id,
            "report_failed",
        )
        return IdeologyLikeSystemsCaptureResult(
            result=collected.result,
            status="report_error",
            reason_code="report_failed",
        )
    if not report.windows:
        _LOG.debug(
            "ideology_like_capture_unavailable run_id=%s reason=%s",
            sealed.run_id,
            "no_complete_window",
        )
        return IdeologyLikeSystemsCaptureResult(
            result=collected.result,
            status="unavailable",
            reason_code="no_complete_window",
        )
    statuses = {
        "complete": "available",
        "partial": "partial",
        "unavailable": "unavailable",
    }
    status = statuses[report.coverage_status]
    _LOG.debug(
        "ideology_like_capture_available run_id=%s windows=%s transitions=%s "
        "episodes=%s coverage=%s",
        sealed.run_id,
        len(report.windows),
        len(report.transitions),
        len(report.persistence_episodes),
        report.coverage_status,
    )
    reason_code = sealed.seal_reason
    if reason_code is None and report.coverage_reason_codes:
        reason_code = report.coverage_reason_codes[0]
    return IdeologyLikeSystemsCaptureResult(
        result=collected.result,
        status=status,  # type: ignore[arg-type]
        report=report,
        reason_code=reason_code,
    )


class IdeologyLikeReportCollector:
    """Composable collector extracted from the standalone ideology loop."""

    def __init__(
        self, runner: SimulationRunner, *, codebook: BeliefThemeCodebook
    ) -> None:
        if type(codebook) is not BeliefThemeCodebook:
            raise TypeError("codebook must be a BeliefThemeCodebook")
        self.runner = runner
        self.codebook = codebook
        self.accumulator = _Accumulator(
            run_id=runner.run_id.value,
            codebook_digest=codebook.digest,
            boundaries=[],
        )
        self.status: str = "captured"
        self.reason_code: str | None = None
        self.last_sampled_tick = 0

    def supported(self) -> tuple[bool, str | None]:
        return _capture_supported(self.runner, self.codebook)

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
            codebook=self.codebook,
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
    ) -> IdeologyLikeSystemsSealedInputs | None:
        if result.ticks_committed < MIN_IDEOLOGY_LIKE_HORIZON:
            self.status = "unavailable"
            self.reason_code = "short_run"
            return None
        if not self.accumulator.boundaries:
            self.status = "unavailable"
            self.reason_code = (
                self.accumulator.seal_reason or "no_captured_boundary"
            )
            return None
        if self.accumulator.sealed and self.status == "captured":
            self.status = "partial"
        if self.reason_code is None:
            self.reason_code = self.accumulator.seal_reason
        return _seal_inputs(
            self.accumulator, ticks_committed=result.ticks_committed
        )

    def build_report(
        self, sealed: IdeologyLikeSystemsSealedInputs
    ) -> IdeologyLikeSystemsReport | None:
        from analysis.ideology_like_systems import (
            IdeologyLikeSystemsError,
            build_ideology_like_systems_report,
        )

        if not sealed.boundaries:
            self.status = "unavailable"
            self.reason_code = sealed.seal_reason or "no_captured_boundary"
            return None
        try:
            series = IdeologyBeliefSeries(
                run_id=sealed.run_id,
                codebook_digest=sealed.codebook_digest,
                boundaries=sealed.boundaries,
                seal_reason=sealed.seal_reason,
            )
            report = build_ideology_like_systems_report(series)
        except IdeologyLikeSystemsError as exc:
            self.status = "report_error"
            self.reason_code = exc.reason_code
            return None
        except Exception:
            self.status = "report_error"
            self.reason_code = "report_failed"
            return None
        if not report.windows:
            self.status = "unavailable"
            self.reason_code = sealed.seal_reason or "no_complete_window"
            return None
        self.status = {
            "complete": "available",
            "partial": "partial",
            "unavailable": "unavailable",
        }[report.coverage_status]
        if self.reason_code is None and report.coverage_reason_codes:
            self.reason_code = report.coverage_reason_codes[0]
        return report
