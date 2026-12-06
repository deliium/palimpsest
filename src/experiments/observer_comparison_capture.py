"""Opt-in finalized-boundary capture for civilization comparison.

Trusted experiment wrapper only. It never installs a stop selector, observer
cursor, world mode, or runner-config sibling.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from typing import Final, Literal

from simulation.observer_comparison import (
    MAX_COMPARISON_WINDOWS,
)
from simulation.observer_comparison_evidence import (
    ComparisonBatchEvents,
    ComparisonBoundaryFrame,
    ComparisonEvidenceError,
    ComparisonForecastRow,
    ComparisonOwnerFrame,
    project_comparison_batch_events,
)
from simulation.resilience_evidence import (
    OwnerLaneState,
    ResilienceBoundaryFacts,
)
from simulation.runner import SimulationRunner
from simulation.runner_models import RunnerAttemptStatus, RunnerStopReasonCode

__all__ = [
    "MAX_COMPARISON_CAPTURE_TICKS",
    "ComparisonCaptureEvidence",
    "ComparisonCaptureResult",
    "run_with_observer_comparison_capture",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.observer_comparison_capture"
)

MAX_COMPARISON_CAPTURE_TICKS: Final[int] = MAX_COMPARISON_WINDOWS * 32

CaptureStatus = Literal["disabled", "unsupported", "captured", "sealed", "aborted"]


@dataclass(frozen=True, slots=True)
class ComparisonCaptureEvidence:
    """In-process sealed evidence handed to the pure publication fold."""

    run_id: str
    head_boundary: int
    predecessor_commit_hash: str | None
    frames: tuple[ComparisonBoundaryFrame, ...]
    batches: tuple[ComparisonBatchEvents, ...]
    seal_reason: str | None


@dataclass(frozen=True, slots=True)
class ComparisonCaptureResult:
    """Original runner result plus comparison evidence and closed status."""

    result: object
    status: CaptureStatus
    evidence: ComparisonCaptureEvidence | None
    reason_code: str | None = None


def _capture_supported(runner: SimulationRunner) -> tuple[bool, str | None]:
    config = runner.config
    max_ticks = config.stop_policy.max_ticks
    if (
        type(max_ticks) is not int
        or isinstance(max_ticks, bool)
        or max_ticks < 0
        or max_ticks > MAX_COMPARISON_CAPTURE_TICKS
    ):
        return False, "horizon_unsupported"
    if runner.ticks_committed != 0 or runner.engine.tick.value != 0:
        return False, "pre_start_required"
    if runner.engine.history_length != 0:
        return False, "history_not_empty"
    return True, None


def _canonical_digest(payload: object) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _predecessor_commit_hash(
    runner: SimulationRunner, boundary_tick: int
) -> str | None:
    if boundary_tick == 0:
        return None
    receipt = next(
        (
            item
            for item in runner.finalized_tick_receipts
            if item.resulting_tick == boundary_tick
        ),
        None,
    )
    if receipt is None:
        raise ComparisonEvidenceError("observer_comparison_receipt_missing")
    return _canonical_digest(
        {
            "run_id": runner.run_id.value,
            "tick": receipt.tick,
            "resulting_revision": receipt.resulting_revision,
            "objective_state_hash": receipt.objective_state_hash,
        }
    )


def _owner_ids(facts: ResilienceBoundaryFacts) -> set[str]:
    return {owner.agent_id for owner in facts.owners}


def _owner_frame(
    runner: SimulationRunner, facts: ResilienceBoundaryFacts
) -> ComparisonOwnerFrame:
    living_owners = _owner_ids(facts)
    cultural_traits: list[tuple[str, str]] = []
    cultural_observed: set[str] = set()
    try:
        cultural_ledgers = runner.export_cultural_feature_ledgers()
    except Exception:
        cultural_ledgers = ()
    for ledger in cultural_ledgers:
        owner = getattr(getattr(ledger, "owner_id", None), "value", None)
        if not isinstance(owner, str) or owner not in living_owners:
            continue
        cultural_observed.add(owner)
        for belief in getattr(ledger, "beliefs", ()):
            kind = getattr(getattr(belief, "feature_kind", None), "value", None)
            fingerprint = getattr(belief, "content_fingerprint", None)
            if isinstance(kind, str) and isinstance(fingerprint, str):
                cultural_traits.append((owner, f"{kind}:{fingerprint}"))

    forecasts: list[ComparisonForecastRow] = []
    science_observed: set[str] = set()
    try:
        scientific_ledgers = runner.export_scientific_model_ledgers()
    except Exception:
        scientific_ledgers = ()
    for ledger in scientific_ledgers:
        owner = getattr(getattr(ledger, "owner_id", None), "value", None)
        if not isinstance(owner, str) or owner not in living_owners:
            continue
        science_observed.add(owner)
        for case in getattr(ledger, "cases", ()):
            issued = getattr(case, "issued_observation_tick", None)
            target = getattr(case, "target_observation_tick", None)
            case_id = getattr(case, "case_id", None)
            if (
                isinstance(issued, int)
                and not isinstance(issued, bool)
                and isinstance(target, int)
                and not isinstance(target, bool)
                and isinstance(case_id, str)
            ):
                forecasts.append(
                    ComparisonForecastRow(
                        owner_id=owner,
                        case_id=case_id,
                        issued_tick=issued,
                        target_tick=target,
                        observed=getattr(case, "observed", None) is not None,
                    )
                )
    return ComparisonOwnerFrame(
        owners=facts.owners,
        cultural_traits=tuple(cultural_traits),
        cultural_observed_owner_ids=tuple(sorted(cultural_observed)),
        culture_channel=(
            OwnerLaneState.COMPLETE if cultural_ledgers else OwnerLaneState.OFF
        ),
        forecasts=tuple(forecasts),
        science_observed_owner_ids=tuple(sorted(science_observed)),
        science_channel=(
            OwnerLaneState.COMPLETE if scientific_ledgers else OwnerLaneState.OFF
        ),
    )


class _Accumulator:
    def __init__(self, *, run_id: str) -> None:
        self.run_id = run_id
        self.frames: list[ComparisonBoundaryFrame] = []
        self.batches: list[ComparisonBatchEvents] = []
        self.seal_reason: str | None = None
        self._event_count = 0
        self._history_length = 0

    @property
    def sealed(self) -> bool:
        return self.seal_reason is not None

    def seal(self, reason: str, *, stage: str) -> None:
        if self.seal_reason is not None:
            return
        self.seal_reason = reason
        _LOG.warning(
            "observer_comparison_capture_sealed reason=%s stage=%s run_id=%s "
            "frames=%s events=%s",
            reason,
            stage,
            self.run_id,
            len(self.frames),
            self._event_count,
        )

    def accept(
        self,
        frame: ComparisonBoundaryFrame,
        *,
        batch: ComparisonBatchEvents | None,
    ) -> bool:
        if self.sealed:
            return False
        if self.frames and frame.boundary_tick != self.frames[-1].boundary_tick + 1:
            self.seal("capture_gap", stage="frame")
            return False
        if frame.boundary_tick == 0:
            if frame.history_length != 0 or batch is not None:
                self.seal("history_mismatch", stage="baseline")
                return False
        else:
            if batch is None:
                self.seal("batch_missing", stage="frame")
                return False
            if batch.tick != frame.boundary_tick - 1:
                self.seal("batch_tick_mismatch", stage="frame")
                return False
            if batch.resulting_revision != frame.revision:
                self.seal("batch_revision_mismatch", stage="frame")
                return False
            expected = self._history_length + batch.event_count
            if frame.history_length != expected:
                self.seal("history_append_mismatch", stage="frame")
                return False
            self.batches.append(batch)
            self._event_count += batch.event_count
        self._history_length = frame.history_length
        self.frames.append(frame)
        _LOG.debug(
            "observer_comparison_frame_accepted run_id=%s boundary=%s events=%s",
            self.run_id,
            frame.boundary_tick,
            self._event_count,
        )
        return True


async def _sample_boundary(
    runner: SimulationRunner,
    *,
    accumulator: _Accumulator,
    expect_batch: bool,
    owner: bool,
) -> bool:
    facts = await runner.export_resilience_boundary()
    if type(facts) is not ResilienceBoundaryFacts:
        raise TypeError(
            "export_resilience_boundary must return ResilienceBoundaryFacts"
        )
    batch: ComparisonBatchEvents | None = None
    if expect_batch:
        tick_result = runner.engine.last_tick_result
        if tick_result is None:
            accumulator.seal("batch_missing", stage="sample")
            return False
        events = tuple(record.event for record in tick_result.events)
        batch = project_comparison_batch_events(
            events,
            tick=tick_result.tick.value,
            resulting_revision=tick_result.resulting_revision.value,
        )
    frame = ComparisonBoundaryFrame(
        boundary_tick=facts.boundary_tick,
        revision=facts.revision,
        body_projection_hash=facts.body_projection_hash,
        history_length=facts.history_length,
        ecology_channel=facts.ecology_channel,
        bodies=facts.bodies,
        stocks=facts.stocks,
        owner=_owner_frame(runner, facts) if owner else None,
    )
    return accumulator.accept(frame, batch=batch)


async def run_with_observer_comparison_capture(
    runner: SimulationRunner,
    *,
    capture: bool = False,
) -> ComparisonCaptureResult:
    """Run once with optional finalized-boundary comparison capture."""

    if not capture:
        result = await runner.run()
        _LOG.info("observer_comparison_capture_disabled run_id=%s", result.run_id.value)
        return ComparisonCaptureResult(
            result=result,
            status="disabled",
            evidence=None,
            reason_code="capture_disabled",
        )

    supported, reason = _capture_supported(runner)
    if not supported:
        result = await runner.run()
        _LOG.info(
            "observer_comparison_capture_unsupported run_id=%s reason=%s",
            result.run_id.value,
            reason,
        )
        return ComparisonCaptureResult(
            result=result,
            status="unsupported",
            evidence=None,
            reason_code=reason,
        )

    await runner.initialize_finalized_boundary()
    accumulator = _Accumulator(run_id=runner.run_id.value)
    status: CaptureStatus = "captured"
    aborted = False
    try:
        await _sample_boundary(
            runner, accumulator=accumulator, expect_batch=False, owner=True
        )
    except Exception:
        accumulator.seal("capture_failed", stage="baseline")
        status = "sealed"

    stop_reason: RunnerStopReasonCode | None = None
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
                runner,
                accumulator=accumulator,
                expect_batch=True,
                owner=(
                    runner.ticks_committed % 32 == 0
                    or runner.ticks_committed >= runner.config.stop_policy.max_ticks
                ),
            )
            if not accepted:
                status = "sealed"
        except Exception:
            accumulator.seal("capture_failed", stage="tick")
            status = "sealed"

    result = await runner.finish_run(stop_reason)
    if aborted:
        _LOG.info(
            "observer_comparison_capture_aborted run_id=%s frames=%s",
            result.run_id.value,
            len(accumulator.frames),
        )
        return ComparisonCaptureResult(
            result=result,
            status="aborted",
            evidence=None,
            reason_code="scientific_abort",
        )

    if not accumulator.sealed:
        try:
            if (
                not accumulator.frames
                or accumulator.frames[-1].boundary_tick != result.ticks_committed
            ):
                accepted = await _sample_boundary(
                    runner,
                    accumulator=accumulator,
                    expect_batch=True,
                    owner=True,
                )
                if not accepted:
                    status = "sealed"
        except Exception:
            accumulator.seal("capture_failed", stage="terminal")
            status = "sealed"

    evidence = ComparisonCaptureEvidence(
        run_id=result.run_id.value,
        head_boundary=result.ticks_committed,
        predecessor_commit_hash=_predecessor_commit_hash(
            runner, result.ticks_committed
        ),
        frames=tuple(accumulator.frames),
        batches=tuple(accumulator.batches),
        seal_reason=accumulator.seal_reason,
    )
    if accumulator.sealed:
        status = "sealed"
    _LOG.info(
        "observer_comparison_capture_complete run_id=%s status=%s frames=%s "
        "events=%s seal_reason=%s",
        evidence.run_id,
        status,
        len(evidence.frames),
        sum(batch.event_count for batch in evidence.batches),
        evidence.seal_reason,
    )
    return ComparisonCaptureResult(
        result=result,
        status=status,
        evidence=evidence,
        reason_code=accumulator.seal_reason,
    )
