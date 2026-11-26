"""Opt-in organization-politics capture over finalized runs.

Trusted experiments wrapper only. Never installs an arbiter, stop selector,
observer mode, runtime callback, or runner-config sibling. Public report
composition runs only after sealed collection succeeds.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Final, Literal

from simulation.organization_politics_evidence import (
    OrganizationPoliticsBoundary,
    OrganizationPoliticsEvidenceError,
    PoliticsReceipt,
    quarantine_conflicting_declaration_roots,
)
from simulation.runner import SimulationRunner
from simulation.runner_models import (
    RunnerAttemptStatus,
    RunnerStopReasonCode,
    is_failure_stop_reason,
)

__all__ = [
    "MAX_ORGANIZATION_POLITICS_HORIZON",
    "MAX_ORGANIZATION_POLITICS_INPUT_BYTES",
    "MAX_ORGANIZATION_POLITICS_RECEIPTS",
    "MAX_ORGANIZATION_POLITICS_SCOPE_ROWS",
    "MIN_ORGANIZATION_POLITICS_HORIZON",
    "ORGANIZATION_POLITICS_WINDOW_TICKS",
    "OrganizationPoliticsCaptureResult",
    "OrganizationPoliticsCaptureStatus",
    "OrganizationPoliticsCollectionStatus",
    "OrganizationPoliticsSealedInputs",
    "_run_and_collect",
    "run_with_organization_politics_capture",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.organization_politics_capture"
)

MIN_ORGANIZATION_POLITICS_HORIZON: Final[int] = 32
MAX_ORGANIZATION_POLITICS_HORIZON: Final[int] = 512
ORGANIZATION_POLITICS_WINDOW_TICKS: Final[int] = 32
MAX_ORGANIZATION_POLITICS_RECEIPTS: Final[int] = 32_768
MAX_ORGANIZATION_POLITICS_SCOPE_ROWS: Final[int] = 65_536
MAX_ORGANIZATION_POLITICS_INPUT_BYTES: Final[int] = 16 * 1024 * 1024

OrganizationPoliticsCollectionStatus = Literal[
    "disabled",
    "unsupported",
    "captured",
    "partial",
    "unavailable",
]

OrganizationPoliticsCaptureStatus = Literal[
    "available",
    "disabled",
    "unsupported",
    "unavailable",
    "report_error",
]


@dataclass(frozen=True, slots=True)
class OrganizationPoliticsSealedInputs:
    """In-process sealed capture prefix; never auto-persisted."""

    run_id: str
    config_fingerprint: str
    ticks_committed: int
    boundaries: tuple[OrganizationPoliticsBoundary, ...]
    uncovered_tail_ticks: int
    seal_reason: str | None = None
    quarantined_roots: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class OrganizationPoliticsCaptureResult:
    """Scientific result plus closed capture/report status and optional report."""

    result: object
    status: OrganizationPoliticsCaptureStatus | OrganizationPoliticsCollectionStatus
    report: object | None = None
    reason_code: str | None = None
    sealed: OrganizationPoliticsSealedInputs | None = None


def _capture_supported(runner: SimulationRunner) -> tuple[bool, str | None]:
    config = runner.config
    max_ticks = config.stop_policy.max_ticks
    if (
        type(max_ticks) is not int
        or isinstance(max_ticks, bool)
        or max_ticks < MIN_ORGANIZATION_POLITICS_HORIZON
        or max_ticks > MAX_ORGANIZATION_POLITICS_HORIZON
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


def _estimate_boundary_bytes(boundary: OrganizationPoliticsBoundary) -> int:
    payload = {
        "run_id": boundary.run_id,
        "boundary_tick": boundary.boundary_tick,
        "revision": boundary.revision,
        "registrations": [
            {
                "entity_id": row.entity_id,
                "agent_id": row.agent_id,
                "living": row.living,
            }
            for row in boundary.registrations
        ],
        "scope_rows": [
            {
                "owner_agent_id": row.owner_agent_id,
                "concept_id": row.concept_id,
                "status": row.status,
                "first_tick": row.first_tick,
                "last_tick": row.last_tick,
                "member_ids": list(row.member_ids),
                "label_token_digest": row.label_token_digest,
                "role_office_ids": list(row.role_office_ids),
                "procedure_anchor_refs": list(row.procedure_anchor_refs),
                "physical_target_refs": list(row.physical_target_refs),
                "structural_signature": row.structural_signature,
            }
            for row in boundary.scope_rows
        ],
        "offices": [
            {
                "owner_agent_id": row.owner_agent_id,
                "office_id": row.office_id,
                "function": row.function,
                "context_key": row.context_key,
                "recognized_status": row.recognized_status,
                "role_ref_office_id": row.role_ref_office_id,
                "role_ref_signature": row.role_ref_signature,
                "linked_concept_id": row.linked_concept_id,
            }
            for row in boundary.offices
        ],
        "coverage_reason_codes": list(boundary.coverage_reason_codes),
        "batch": None
        if boundary.batch is None
        else {
            "tick": boundary.batch.tick,
            "revision": boundary.batch.revision,
            "receipt_count": len(boundary.batch.receipts),
            "relay_excluded_count": boundary.batch.relay_excluded_count,
            "missing_root_count": boundary.batch.missing_root_count,
            "ambiguous_actor_count": boundary.batch.ambiguous_actor_count,
            "ignored_unrelated_count": boundary.batch.ignored_unrelated_count,
            "duplicate_frame_excluded_count": (
                boundary.batch.duplicate_frame_excluded_count
            ),
        },
    }
    return len(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )


@dataclass
class _Accumulator:
    run_id: str
    config_fingerprint: str
    boundaries: list[OrganizationPoliticsBoundary]
    receipt_count: int = 0
    scope_count: int = 0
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
                "organization_politics_capture_sealed reason=%s stage=%s "
                "run_id=%s boundaries=%s receipts=%s",
                reason,
                stage,
                self.run_id,
                len(self.boundaries),
                self.receipt_count,
            )


def _would_overflow(
    accumulator: _Accumulator, boundary: OrganizationPoliticsBoundary
) -> str | None:
    next_receipts = (
        0 if boundary.batch is None else len(boundary.batch.receipts)
    )
    next_scope = len(boundary.scope_rows)
    next_bytes = _estimate_boundary_bytes(boundary)
    if accumulator.receipt_count + next_receipts > MAX_ORGANIZATION_POLITICS_RECEIPTS:
        return "capture_cap"
    if accumulator.scope_count + next_scope > MAX_ORGANIZATION_POLITICS_SCOPE_ROWS:
        return "capture_cap"
    if accumulator.encoded_bytes + next_bytes > MAX_ORGANIZATION_POLITICS_INPUT_BYTES:
        return "capture_cap"
    return None


async def _sample_boundary(
    runner: SimulationRunner,
    *,
    accumulator: _Accumulator,
    expect_batch: bool,
) -> bool:
    facts = await runner.export_organization_politics_boundary()
    if type(facts) is not OrganizationPoliticsBoundary:
        raise TypeError(
            "export_organization_politics_boundary must return "
            "OrganizationPoliticsBoundary"
        )
    if expect_batch and facts.batch is None:
        accumulator.seal("batch_missing", stage="sample")
        return False
    if not expect_batch and facts.batch is not None:
        accumulator.seal("batch_unexpected", stage="sample")
        return False
    if expect_batch:
        assert facts.batch is not None
        if facts.batch.tick + 1 != facts.boundary_tick:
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
            previous = accumulator.boundaries[-1]
            previous_receipts = (
                0 if previous.batch is None else len(previous.batch.receipts)
            )
            previous_scope = len(previous.scope_rows)
            previous_bytes = _estimate_boundary_bytes(previous)
            accumulator.receipt_count -= previous_receipts
            accumulator.scope_count -= previous_scope
            accumulator.encoded_bytes -= previous_bytes
            overflow = _would_overflow(accumulator, facts)
            if overflow is not None:
                accumulator.seal(overflow, stage="budget")
                return False
            accumulator.boundaries[-1] = facts
        elif facts.boundary_tick != previous_tick + 1:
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
    accumulator.receipt_count += (
        0 if facts.batch is None else len(facts.batch.receipts)
    )
    accumulator.scope_count += len(facts.scope_rows)
    accumulator.encoded_bytes += _estimate_boundary_bytes(facts)
    _LOG.debug(
        "organization_politics_boundary_accepted run_id=%s tick=%s "
        "scope_count=%s receipt_count=%s encoded_bytes=%s",
        accumulator.run_id,
        facts.boundary_tick,
        accumulator.scope_count,
        accumulator.receipt_count,
        accumulator.encoded_bytes,
    )
    return True


def _seal_inputs(
    accumulator: _Accumulator, *, ticks_committed: int
) -> OrganizationPoliticsSealedInputs:
    from dataclasses import replace

    from simulation.organization_politics_evidence import (
        OrganizationPoliticsReceiptBatch,
    )

    receipts: list[PoliticsReceipt] = []
    for boundary in accumulator.boundaries:
        if boundary.batch is None:
            continue
        receipts.extend(boundary.batch.receipts)
    kept, quarantined = quarantine_conflicting_declaration_roots(receipts)
    kept_ids = {(row.event_id, row.family) for row in kept}
    rewritten: list[OrganizationPoliticsBoundary] = []
    for boundary in accumulator.boundaries:
        if boundary.batch is None:
            rewritten.append(boundary)
            continue
        filtered = tuple(
            row
            for row in boundary.batch.receipts
            if (row.event_id, row.family) in kept_ids
        )
        batch = boundary.batch
        if filtered == batch.receipts:
            rewritten.append(boundary)
            continue
        new_batch = OrganizationPoliticsReceiptBatch(
            run_id=batch.run_id,
            tick=batch.tick,
            revision=batch.revision,
            receipts=filtered,
            relay_excluded_count=batch.relay_excluded_count,
            missing_root_count=batch.missing_root_count,
            ambiguous_actor_count=batch.ambiguous_actor_count,
            ignored_unrelated_count=batch.ignored_unrelated_count,
            duplicate_frame_excluded_count=batch.duplicate_frame_excluded_count,
        )
        rewritten.append(replace(boundary, batch=new_batch))
    complete = (
        ticks_committed // ORGANIZATION_POLITICS_WINDOW_TICKS
    ) * ORGANIZATION_POLITICS_WINDOW_TICKS
    uncovered = ticks_committed - complete
    return OrganizationPoliticsSealedInputs(
        run_id=accumulator.run_id,
        config_fingerprint=accumulator.config_fingerprint,
        ticks_committed=ticks_committed,
        boundaries=tuple(rewritten),
        uncovered_tail_ticks=uncovered,
        seal_reason=accumulator.seal_reason,
        quarantined_roots=tuple(sorted(quarantined)),
    )


async def _run_and_collect(
    runner: SimulationRunner,
    *,
    capture: bool,
) -> OrganizationPoliticsCaptureResult:
    """Run once and optionally seal organization-politics boundary inputs."""

    from simulation.runner_serialization import runner_config_fingerprint

    if type(capture) is not bool:
        raise TypeError("capture must be an exact bool")

    if not capture:
        result = await runner.run()
        _LOG.debug(
            "organization_politics_capture_disabled run_id=%s",
            getattr(getattr(result, "run_id", None), "value", None),
        )
        return OrganizationPoliticsCaptureResult(
            result=result,
            status="disabled",
            reason_code="capture_disabled",
        )

    supported, reason = _capture_supported(runner)
    if not supported:
        result = await runner.run()
        _LOG.debug(
            "organization_politics_capture_unsupported run_id=%s reason=%s",
            getattr(getattr(result, "run_id", None), "value", None),
            reason,
        )
        return OrganizationPoliticsCaptureResult(
            result=result,
            status="unsupported",
            reason_code=reason,
        )

    await runner.initialize_finalized_boundary()
    accumulator = _Accumulator(
        run_id=runner.run_id.value,
        config_fingerprint=runner_config_fingerprint(runner.config),
        boundaries=[],
    )
    status: OrganizationPoliticsCollectionStatus = "captured"

    try:
        await _sample_boundary(runner, accumulator=accumulator, expect_batch=False)
    except OrganizationPoliticsEvidenceError as exc:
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
                runner, accumulator=accumulator, expect_batch=True
            )
            if accepted:
                last_sampled_tick = runner.ticks_committed
            else:
                status = "partial"
        except OrganizationPoliticsEvidenceError as exc:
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
            "organization_politics_capture_aborted run_id=%s boundaries=%s",
            result.run_id.value,
            len(accumulator.boundaries),
        )
        return OrganizationPoliticsCaptureResult(
            result=result,
            status="unavailable",
            reason_code="scientific_abort",
        )

    if not accumulator.sealed and result.ticks_committed > last_sampled_tick:
        try:
            accepted = await _sample_boundary(
                runner, accumulator=accumulator, expect_batch=True
            )
            if not accepted:
                status = "partial"
        except OrganizationPoliticsEvidenceError as exc:
            accumulator.seal(exc.reason_code, stage="terminal")
            status = "partial"
        except Exception:
            accumulator.seal("capture_failed", stage="terminal")
            status = "partial"

    if result.ticks_committed < ORGANIZATION_POLITICS_WINDOW_TICKS:
        _LOG.debug(
            "organization_politics_capture_short_run run_id=%s ticks=%s",
            result.run_id.value,
            result.ticks_committed,
        )
        return OrganizationPoliticsCaptureResult(
            result=result,
            status="unavailable",
            reason_code="short_run",
        )

    if accumulator.sealed and status == "captured":
        status = "partial"

    sealed = _seal_inputs(accumulator, ticks_committed=result.ticks_committed)
    _LOG.debug(
        "organization_politics_capture_complete run_id=%s status=%s "
        "boundaries=%s receipts=%s uncovered_tail=%s reason=%s",
        result.run_id.value,
        status,
        len(sealed.boundaries),
        accumulator.receipt_count,
        sealed.uncovered_tail_ticks,
        sealed.seal_reason,
    )
    return OrganizationPoliticsCaptureResult(
        result=result,
        status=status,
        reason_code=sealed.seal_reason,
        sealed=sealed,
    )


async def run_with_organization_politics_capture(
    runner: SimulationRunner,
    *,
    capture: bool = False,
) -> OrganizationPoliticsCaptureResult:
    """Run once with optional organization-politics report composition.

    Report construction runs only after ``_run_and_collect`` seals inputs.
    Statuses: ``available`` (including supported-empty), ``disabled``,
    ``unsupported``, ``unavailable``, or ``report_error``. Execution failures
    and cancellation are never swallowed.
    """

    collected = await _run_and_collect(runner, capture=capture)
    if collected.status == "disabled":
        return OrganizationPoliticsCaptureResult(
            result=collected.result,
            status="disabled",
            reason_code=collected.reason_code or "capture_disabled",
        )
    if collected.status == "unsupported":
        return OrganizationPoliticsCaptureResult(
            result=collected.result,
            status="unsupported",
            reason_code=collected.reason_code,
        )
    if collected.status == "unavailable":
        _LOG.debug(
            "organization_politics_capture_unavailable run_id=%s reason=%s",
            getattr(getattr(collected.result, "run_id", None), "value", None),
            collected.reason_code,
        )
        return OrganizationPoliticsCaptureResult(
            result=collected.result,
            status="unavailable",
            reason_code=collected.reason_code,
            sealed=collected.sealed,
        )
    if collected.sealed is None:
        _LOG.warning(
            "organization_politics_capture_report_error run_id=%s reason=%s",
            getattr(getattr(collected.result, "run_id", None), "value", None),
            "sealed_missing",
        )
        return OrganizationPoliticsCaptureResult(
            result=collected.result,
            status="report_error",
            reason_code="sealed_missing",
        )

    from analysis.organization_politics_issues import adapt_politics_boundaries
    from analysis.organization_politics_report import (
        OrganizationPoliticsReportCodecError,
        build_organization_politics_report,
        encode_organization_politics_report,
    )

    sealed = collected.sealed
    try:
        inputs = adapt_politics_boundaries(
            run_id=sealed.run_id,
            boundaries=sealed.boundaries,
            ticks_committed=sealed.ticks_committed,
            uncovered_tail_ticks=sealed.uncovered_tail_ticks,
        )
        report = build_organization_politics_report(inputs)
        encoded = encode_organization_politics_report(report)
    except OrganizationPoliticsReportCodecError as exc:
        _LOG.warning(
            "organization_politics_capture_report_error run_id=%s reason=%s",
            sealed.run_id,
            exc.reason_code,
        )
        return OrganizationPoliticsCaptureResult(
            result=collected.result,
            status="report_error",
            reason_code=exc.reason_code,
            sealed=sealed,
        )
    except Exception:
        _LOG.warning(
            "organization_politics_capture_report_error run_id=%s reason=%s",
            sealed.run_id,
            "report_failed",
        )
        return OrganizationPoliticsCaptureResult(
            result=collected.result,
            status="report_error",
            reason_code="report_failed",
            sealed=sealed,
        )

    issue_count = sum(len(window.issues) for window in report.windows)
    pattern_count = sum(len(window.patterns) for window in report.windows)
    witness_count = sum(len(window.witnesses) for window in report.windows)
    _LOG.debug(
        "organization_politics_capture_available run_id=%s windows=%s "
        "issues=%s patterns=%s witnesses=%s encoded_bytes=%s collection=%s "
        "seal_reason=%s",
        sealed.run_id,
        len(report.windows),
        issue_count,
        pattern_count,
        witness_count,
        len(encoded),
        collected.status,
        sealed.seal_reason,
    )
    return OrganizationPoliticsCaptureResult(
        result=collected.result,
        status="available",
        report=report,
        reason_code=None,
        sealed=sealed,
    )
